import asyncio
import json
import logging
from contextlib import aclosing
from time import monotonic
from typing import Literal

from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.concurrency import run_in_threadpool
from groq import APIConnectionError, APIStatusError, APITimeoutError, BadRequestError, RateLimitError
from pydantic import BaseModel, Field, StrictBool, ValidationError

from accounts import current_account
from config import ALLOWED_ORIGINS, MODEL
from document_intent import is_comparison_request
from llm import COMPARISON_CONTEXT_BYTE_LIMIT, ContextBudgetError, budget_references, generate_response, get_models
from rag import MissingSelectedDocuments, is_complex_document_query, retrieve_context
from workspace_store import get_project, record_usage, shared_document_owners

router = APIRouter()
logger = logging.getLogger("uvicorn.error")
generation_slots = asyncio.Semaphore(4)

MAX_HISTORY_CHARACTERS = 2000
MAX_HISTORY_CONTEXT_CHARACTERS = 10000
HISTORY_SUMMARY_CHARACTERS = 1800
RECENT_HISTORY_MESSAGES = 4
MAX_MESSAGE_CHARACTERS = 12000
MAX_FRAME_CHARACTERS = 100000
HIGH_CAPABILITY_MODELS = (
    "openai/gpt-oss-120b",
    "llama-3.3-70b-versatile",
    "llama3-70b-8192",
)
COMPLEX_QUESTION_MARKERS = (
    "root cause", "debug", "architecture", "trade-off", "tradeoff",
    "optimize", "performance", "security review", "comprehensive",
    "in detail", "step by step",
)


class ChatOptions(BaseModel):
    model: str | None = Field(default=None, max_length=100)
    response_length: Literal["short", "standard", "long"] = "standard"
    temperature: float | None = Field(default=None, ge=0, le=1, strict=True)
    memory_turns: int = Field(default=3, ge=0, le=8, strict=True)
    rag: StrictBool = True
    filename_filter: str | None = Field(default=None, min_length=1, max_length=255)
    selected_document_ids: list[str] | None = None
    project_id: str | None = Field(default=None, max_length=64)
    provider_retry_after: StrictBool = False
    metadata: StrictBool = False


def validate_history(history, turns):
    if not isinstance(history, list) or not turns:
        return []

    validated = []
    current_user = None
    for item in history[-32:]:
        if not isinstance(item, dict):
            current_user = None
            continue
        content = item.get("content")
        if not isinstance(content, str) or not content.strip():
            current_user = None
            continue
        role = item.get("role")
        if role == "user":
            current_user = content[:MAX_HISTORY_CHARACTERS]
            continue
        if role == "assistant" and current_user:
            validated.extend((
                {"role": "user", "content": current_user},
                {"role": "assistant", "content": content[:MAX_HISTORY_CHARACTERS]},
            ))
        current_user = None
    history = validated[-2 * turns:]
    if (
        len(history) <= RECENT_HISTORY_MESSAGES
        or sum(len(item["content"]) for item in history) <= MAX_HISTORY_CONTEXT_CHARACTERS
    ):
        return history

    older = history[:-RECENT_HISTORY_MESSAGES]
    recent = history[-RECENT_HISTORY_MESSAGES:]
    summary_entries = []
    for index in range(0, len(older), 2):
        question = older[index]["content"][:220]
        answer = older[index + 1]["content"][:300]
        summary_entries.append(f"User: {question}\nAssistant: {answer}")
        while len("\n".join(summary_entries)) > HISTORY_SUMMARY_CHARACTERS:
            summary_entries.pop(0)

    summary = (
        "Earlier conversation summary (extractive and possibly incomplete):\n"
        + "\n".join(summary_entries)
    )
    recent[0] = {
        **recent[0],
        "content": f"{summary}\n\nCurrent follow-up: {recent[0]['content']}",
    }
    return recent


def is_complex_question(message):
    normalized = " ".join(message.casefold().split())
    return (
        len(normalized) >= 240
        or is_complex_document_query(message)
        or any(marker in normalized for marker in COMPLEX_QUESTION_MARKERS)
    )


@router.get("/models")
async def list_models():
    try:
        return await get_models()
    except Exception as error:
        logger.warning("event=model_list_failed error_type=%s", type(error).__name__)
        raise HTTPException(status_code=503, detail="Unable to verify Groq model availability.") from None


async def send_error(websocket, message):
    await websocket.send_json({"status": "error", "message": message})


async def stream_answer(websocket, data):
    if not isinstance(data, dict):
        return await send_error(websocket, "Invalid request.")
    message = data.get("message")
    if not isinstance(message, str) or not message.strip():
        return await send_error(websocket, "Please enter a valid question.")
    if len(message) > MAX_MESSAGE_CHARACTERS:
        return await send_error(websocket, "The question must be 12,000 characters or fewer.")
    try:
        options = ChatOptions.model_validate(data.get("options", {}))
    except ValidationError:
        return await send_error(websocket, "Invalid chat settings.")
    history = validate_history(data.get("history"), options.memory_turns)
    started = monotonic()
    try:
        async with asyncio.timeout(90), generation_slots:
            account = await run_in_threadpool(current_account, websocket)
            owner = account["id"] if account else None
            expected = data.get("workspace_id")
            if expected is not None and expected != (owner or "guest"):
                return await send_error(websocket, "Your session changed. Reopen the workspace to continue.")
            project_id = data.get("project_id")
            shared_owners = (
                await run_in_threadpool(shared_document_owners, owner)
                if owner else {}
            )
            shared_options = (
                {"shared_document_owners": shared_owners}
                if shared_owners else {}
            )
            if project_id is not None:
                project = get_project(project_id, owner) if isinstance(project_id, str) else None
                if project is None:
                    return await send_error(websocket, "The selected project is not available in this workspace.")
                try:
                    options = ChatOptions.model_validate({
                        **options.model_dump(),
                        **project["preferences"],
                    })
                except ValidationError:
                    return await send_error(websocket, "The selected project's AI settings are invalid.")
                history = validate_history(data.get("history"), options.memory_turns)
            selected = list(dict.fromkeys(options.selected_document_ids or []))
            comparing = len(selected) > 1 and is_comparison_request(message, history)
            if comparing and not options.rag:
                return await send_error(websocket, "Enable document retrieval in the active AI settings to use the selected files.")
            if options.rag:
                if project_id:
                    shared_options["project_id"] = project_id
                if len(selected) > 1:
                    shared_options["report_missing"] = True
                context = await run_in_threadpool(
                    retrieve_context,
                    message,
                    history,
                    owner,
                    options.filename_filter,
                    options.selected_document_ids,
                    **shared_options,
                )
            else:
                context = []
            if options.rag and options.selected_document_ids and not context:
                return await send_error(
                    websocket,
                    "None of the selected documents are available in this workspace.",
                )
            try:
                comparison_budget = {"limit": COMPARISON_CONTEXT_BYTE_LIMIT} if comparing else {}
                context = budget_references(
                    context,
                    fair_by_document=(
                        bool(options.selected_document_ids)
                        or is_complex_document_query(message)
                    ),
                    **comparison_budget,
                )
            except ContextBudgetError:
                return await send_error(
                    websocket,
                    "Select fewer documents to fit the comparison context budget.",
                )
            if selected and options.rag:
                covered = {row["document_id"] for row in context if row["text"].strip(" …\n\t")}
                missing = [doc for doc in selected if doc not in covered]
                if missing:
                    raise MissingSelectedDocuments(missing)
            model = options.model or MODEL
            if options.model:
                available = await get_models()
                if model not in {item["id"] for item in available["models"]}:
                    return await send_error(websocket, "The selected model is not available.")
            elif is_complex_question(message):
                try:
                    available = await get_models()
                except RateLimitError:
                    raise
                except (TimeoutError, APITimeoutError, APIConnectionError, APIStatusError) as error:
                    logger.warning(
                        "event=complex_model_selection_failed error_type=%s",
                        type(error).__name__,
                    )
                    return await send_error(
                        websocket,
                        "Unable to verify an available higher-capability model. "
                        "Choose a model in AI settings or retry.",
                    )
                else:
                    active_models = {item["id"] for item in available["models"]}
                    model = next(
                        (candidate for candidate in HIGH_CAPABILITY_MODELS if candidate in active_models),
                        MODEL,
                    )
            if options.metadata:
                await websocket.send_json({"status": "metadata", "sources": context, "model": model})
            stream = generate_response(
                message, context, history, model=model, response_length=options.response_length,
                temperature=options.temperature, include_usage=options.metadata,
                evidence_status=("partial" if context else "none") if options.rag else None,
                **({"selected_comparison": True} if comparing else {}),
            )
            async with aclosing(stream):
                async for frame in stream:
                    if (
                        owner
                        and frame.get("status") == "metadata"
                        and isinstance(frame.get("usage"), dict)
                    ):
                        try:
                            await run_in_threadpool(record_usage, owner, model, frame["usage"])
                        except Exception:
                            logger.exception("event=usage_record_failed account_id=%s", owner)
                            await websocket.send_json({
                                "status": "usage_warning",
                                "message": "This response's usage could not be saved to your profile.",
                            })
                    await websocket.send_json(frame)
            await websocket.send_json({"status": "done"})
            logger.info("event=chat_completed model=%s duration_ms=%d", model, (monotonic() - started) * 1000)
    except MissingSelectedDocuments as error:
        await websocket.send_json({
            "status": "error",
            "message": "Some selected documents have no accessible text. Reattach those files to continue.",
            "missing_document_ids": error.missing_ids,
        })
    except RateLimitError as error:
        delay = error.response.headers.get("retry-after", "")
        seconds = 10
        if options.provider_retry_after and delay.isascii() and delay.isdecimal() and len(delay) <= 6:
            seconds = max(1, int(delay))
        await send_error(websocket, f"Traffic is high. Please wait {seconds} seconds before asking again.")
    except BadRequestError as error:
        detail = str(error).casefold()
        if any(marker in detail for marker in (
            "context length", "context_length_exceeded", "maximum context",
            "context window", "token limit", "too many tokens",
            "maximum number of tokens", "prompt is too long", "request too large",
        )):
            message = (
                "This request exceeds the model's context limit. Shorten the conversation "
                "or select fewer documents, then try again."
            )
        else:
            message = "The model rejected this request. Try a shorter prompt or choose another available model."
        logger.warning("event=provider_request_rejected status=%s", error.status_code)
        await send_error(websocket, message)
    except (TimeoutError, APITimeoutError):
        await send_error(websocket, "The response timed out. Please retry.")
    except WebSocketDisconnect:
        raise
    except Exception as error:
        logger.warning("event=chat_failed error_type=%s", type(error).__name__)
        await send_error(websocket, "Unable to generate response.")


async def read_requests(websocket, requests):
    while True:
        frame = await websocket.receive()
        if frame["type"] == "websocket.disconnect":
            raise WebSocketDisconnect(frame.get("code", 1000))
        data = None
        text = frame.get("text")
        if text is not None and len(text) <= MAX_FRAME_CHARACTERS:
            try:
                data = json.loads(text)
            except (ValueError, RecursionError):
                pass
        try:
            requests.put_nowait(data)
        except asyncio.QueueFull:
            await websocket.close(code=1008, reason="Too many queued messages.")
            raise WebSocketDisconnect(1008) from None


@router.websocket("/ws/chat")
async def chat(websocket: WebSocket):
    origin = websocket.headers.get("origin")
    if origin and origin not in ALLOWED_ORIGINS:
        await websocket.close(code=1008)
        return

    await websocket.accept()
    requests = asyncio.Queue(maxsize=4)
    try:
        async with asyncio.TaskGroup() as tasks:
            tasks.create_task(read_requests(websocket, requests))
            while True:
                await stream_answer(websocket, await requests.get())
    except* WebSocketDisconnect:
        logger.debug("event=chat_disconnected")
