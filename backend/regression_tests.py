"""Isolated API and TurboVec regression tests; no external model or Groq calls."""

import asyncio
import json
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import patch

from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

import httpx
import numpy as np
from fastapi.testclient import TestClient
from groq import RateLimitError

with patch.dict("os.environ", {"GROQ_API_KEY": "local-regression-tests", "DEVASSIST_INDEX_PATH": ""}):
    import chat
    import document_store
    import llm
    import rag
    from llm import budget_references, group_references
    from main import app


class FixedEmbeddings:
    words = ("decorator", "postgresql", "typescript")

    def get_embedding_dimension(self):
        return 384

    def encode(self, texts, **kwargs):
        embeddings = np.zeros((len(texts), 384), dtype=np.float32)
        for row, text in enumerate(texts):
            for column, word in enumerate(self.words):
                embeddings[row, column] = float(word in text.lower())
        return embeddings


class EmptyCompletionStream:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    def __aiter__(self):
        return self

    async def __anext__(self):
        raise StopAsyncIteration


def make_text_pdf(text):
    """Create a small extractable PDF fixture without adding a test dependency."""
    writer = PdfWriter()
    page = writer.add_blank_page(width=612, height=792)
    font = DictionaryObject({
        NameObject("/Type"): NameObject("/Font"),
        NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica"),
    })
    page[NameObject("/Resources")] = DictionaryObject({
        NameObject("/Font"): DictionaryObject({
            NameObject("/F1"): writer._add_object(font),
        }),
    })
    content = DecodedStreamObject()
    escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    content.set_data(f"BT /F1 12 Tf 72 720 Td ({escaped}) Tj ET".encode("ascii"))
    page[NameObject("/Contents")] = writer._add_object(content)
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


class DocumentTests(unittest.TestCase):
    def setUp(self):
        self.stack = self.enterContext(tempfile.TemporaryDirectory())
        self.store = Path(self.stack) / "documents.sqlite3"
        self.enterContext(patch.object(document_store, "INDEX_PATH", self.store))
        self.enterContext(patch.multiple(
            rag, vector_index=None, documents={}, indexed_chunks={},
            embedding_model=FixedEmbeddings(), INDEX_PATH=self.store,
        ))
        self.client = self.enterContext(TestClient(app))

    def upload(self, name, content):
        response = self.client.post("/upload", files={"file": (name, content)})
        self.assertEqual(response.status_code, 200)
        return response.json()

    def test_upload_validation(self):
        for name, content, status in (
            ("bad.exe", b"text", 400),
            ("empty.txt", b" ", 400),
            ("invalid.md", b"\xff", 400),
            ("limit.txt", b"x" * (5 * 1024 * 1024), 413),
        ):
            with self.subTest(name=name):
                response = self.client.post("/upload", files={"file": (name, content)})
                self.assertEqual(response.status_code, status)
        self.assertEqual(self.client.get("/documents").json()["chunk_count"], 0)

    def test_chunk_boundaries(self):
        text = "".join(str(index % 10) for index in range(954))
        self.assertEqual(rag.chunk_text(text), [text[:500], text[450:950], text[900:]])

    def test_duplicate_filenames_delete_and_reload(self):
        first = self.upload("notes.txt", "Python decorator." * 41)
        second = self.upload("notes.txt", "PostgreSQL index.")
        third = self.upload("notes.md", "# TypeScript")
        self.assertEqual(first["status"], "success")
        self.assertEqual(first["filename"], "notes.txt")
        self.assertEqual(first["chunks_processed"], 2)
        self.assertNotEqual(first["document_id"], second["document_id"])
        with patch.object(rag, "_ranked_chunk_ids", wraps=rag._ranked_chunk_ids) as ranked:
            global_results = rag.retrieve_context("PostgreSQL")
        self.assertEqual(ranked.call_args.args[2], rag.TOP_K)
        self.assertLessEqual(len(global_results), rag.TOP_K)
        self.assertIn(second["document_id"], {row["document_id"] for row in global_results})
        deleted = self.client.delete(f"/documents/{first['document_id']}")
        self.assertEqual(deleted.json()["chunk_count"], 2)
        self.assertEqual(len(rag.vector_index), 2)
        remaining = {chunk["document_id"] for chunk in rag.retrieve_context("decorator")}
        self.assertEqual(remaining, {second["document_id"], third["document_id"]})

        index, metadata, chunks = document_store.load_snapshot(rag.MODEL_NAME)
        self.assertEqual(len(index), len(chunks))
        self.assertEqual(set(metadata), remaining)
        self.assertEqual(self.client.delete(f"/documents/{first['document_id']}").status_code, 404)
        self.assertEqual(self.client.delete("/documents").status_code, 400)
        self.assertEqual(self.client.delete("/documents?confirm=true").json()["document_count"], 0)
        self.assertEqual(document_store.load_snapshot(rag.MODEL_NAME), (None, {}, {}))
        self.assertEqual(self.upload("after-clear.txt", "PostgreSQL index.")["chunks_processed"], 1)

    def test_pdf_retrieval_sources_keep_page_locations(self):
        pages = [
            SimpleNamespace(extract_text=lambda: "Introduction " * 300),
            SimpleNamespace(extract_text=lambda: "Preface " * 120 + "Python decorator " * 80),
        ]
        with patch.object(rag, "PdfReader", return_value=SimpleNamespace(pages=pages)):
            uploaded = self.upload("guide.pdf", b"fixture PDF bytes")

        self.assertEqual(uploaded["page_count"], 2)
        sources = rag.retrieve_context(
            "decorator",
            selected_document_ids=[uploaded["document_id"]],
        )
        self.assertTrue(sources)
        self.assertIn(2, {source["page"] for source in sources})

    def test_retrieval_can_be_filtered_by_filename(self):
        first = self.upload("notes.txt", "Python decorator.")
        second = self.upload("notes.txt", "PostgreSQL index.")
        self.upload("guide.md", "TypeScript types.")

        results = rag.retrieve_context("PostgreSQL", filename_filter="notes.txt")
        self.assertTrue(results)
        self.assertEqual({result["filename"] for result in results}, {"notes.txt"})
        self.assertEqual(
            {result["document_id"] for result in results},
            {first["document_id"], second["document_id"]},
        )
        self.assertEqual(
            rag.retrieve_context("PostgreSQL", filename_filter="missing.txt"),
            [],
        )

    def test_selected_documents_get_independent_top_three_with_duplicate_filenames(self):
        contents = [
            " ".join(
                f"decorator document-{label} excerpt-{index} " + ("supporting detail " * 25)
                for index in range(12)
            )
            for label in ("one", "two", "three")
        ]
        uploaded = [
            self.upload(filename, content)
            for filename, content in zip(
                ("same.txt", "same.txt", "third.txt"),
                contents,
            )
        ]
        documents = [document["document_id"] for document in uploaded]
        with patch.object(rag, "_ranked_chunk_ids", wraps=rag._ranked_chunk_ids) as ranked:
            results = rag.retrieve_context(
                "decorator",
                selected_document_ids=documents,
            )
        self.assertEqual([call.args[2] for call in ranked.call_args_list], [rag.TOP_K] * 3)
        self.assertEqual({row["document_id"] for row in results}, set(documents))
        self.assertLessEqual(len(rag.retrieve_context("decorator")), rag.TOP_K)
        same_filename_results = rag.retrieve_context(
            "decorator",
            selected_document_ids=documents[:1],
        )
        self.assertEqual({row["document_id"] for row in same_filename_results}, {documents[0]})
        self.assertEqual(
            rag.retrieve_context("decorator", selected_document_ids=["missing-document-id"]),
            [],
        )
        self.assertEqual(
            rag.retrieve_context(
                "decorator",
                selected_document_ids=[documents[0], "missing-document-id"],
            ),
            [],
        )
        brief = rag.retrieve_context("decorator", selected_document_ids=documents[:1])
        comprehensive = rag.retrieve_context(
            "Compare these documents comprehensively and identify every difference",
            selected_document_ids=documents[:1],
        )
        self.assertGreater(
            sum(len(row["text"]) for row in comprehensive),
            sum(len(row["text"]) for row in brief),
        )

    def test_three_document_comparison_reaches_model_with_independent_evidence(self):
        names = (
            "devassist-turbovec-upgrade.pdf",
            "DevAssist_Knowledge_Byte.pdf",
            "DevAssist Chatbot.pdf",
        )
        keywords = ("decorator", "postgresql", "typescript")
        uploaded = [
            self.upload(
                filename,
                make_text_pdf(" ".join(
                    f"{keywords[document_number]} source-{document_number} excerpt-{index} "
                    + (f"unique-evidence-{document_number} supporting detail " * 25)
                    for index in range(12)
                )),
            )
            for document_number, filename in enumerate(names)
        ]
        document_ids = [document["document_id"] for document in uploaded]
        old_document = self.upload(
            "unselected.pdf",
            make_text_pdf("decorator material that is outside the selected comparison."),
        )
        self.assertTrue(all(document["status"] == "success" for document in uploaded))
        self.assertTrue(all(document["page_count"] == 1 for document in uploaded))
        self.assertEqual(len(set(document_ids)), 3)
        captured = []

        class FakeCompletions:
            async def create(self, **kwargs):
                captured.append(kwargs)
                return EmptyCompletionStream()

        fake_client = SimpleNamespace(
            chat=SimpleNamespace(
                completions=SimpleNamespace(create=FakeCompletions().create)
            )
        )

        async def available_models():
            return {
                "default": "openai/gpt-oss-20b",
                "models": [{"id": "llama-3.3-70b-versatile", "temperature": True}],
            }

        with patch.object(chat, "get_models", available_models), patch.object(
            llm, "client", fake_client
        ):
            with self.client.websocket_connect("/ws/chat") as socket:
                socket.send_json({
                    "message": "compare",
                    "options": {
                        "metadata": True,
                        "selected_document_ids": document_ids,
                    },
                })
                metadata = socket.receive_json()
                self.assertEqual(socket.receive_json(), {"status": "done"})

        self.assertEqual(metadata["status"], "metadata")
        self.assertEqual(
            {source["document_id"] for source in metadata["sources"]},
            set(document_ids),
        )
        self.assertNotIn(old_document["document_id"], {
            source["document_id"] for source in metadata["sources"]
        })
        self.assertEqual({source["filename"] for source in metadata["sources"]}, set(names))
        self.assertEqual({source["page"] for source in metadata["sources"]}, {1})
        self.assertEqual(metadata["model"], "llama-3.3-70b-versatile")
        request = json.loads(captured[0]["messages"][-1]["content"])
        self.assertEqual(
            {reference["document_id"] for reference in request["references"]},
            set(document_ids),
        )
        self.assertEqual(
            {reference["filename"] for reference in request["references"]}, set(names)
        )
        self.assertNotIn(old_document["document_id"], {
            reference["document_id"] for reference in request["references"]
        })
        self.assertTrue(all(reference["excerpts"] for reference in request["references"]))
        evidence_by_id = {
            reference["document_id"]: " ".join(excerpt["text"] for excerpt in reference["excerpts"])
            for reference in request["references"]
        }
        for document_number, document_id in enumerate(document_ids):
            self.assertIn(keywords[document_number], evidence_by_id[document_id])
            self.assertIn(f"unique-evidence-{document_number}", evidence_by_id[document_id])

    def test_references_are_grouped_by_document_id_and_filename(self):
        references = [
            {"document_id": "first", "filename": "same.txt", "text": "first excerpt"},
            {"document_id": "second", "filename": "same.txt", "text": "second excerpt"},
            {"document_id": "first", "filename": "same.txt", "text": "another excerpt"},
        ]
        self.assertEqual(group_references(references), [
            {
                "document_id": "first",
                "filename": "same.txt",
                "excerpts": [
                    {"page": None, "chunk_index": None, "chunk_index_end": None, "text": "first excerpt"},
                    {"page": None, "chunk_index": None, "chunk_index_end": None, "text": "another excerpt"},
                ],
            },
            {
                "document_id": "second",
                "filename": "same.txt",
                "excerpts": [{
                    "page": None,
                    "chunk_index": None,
                    "chunk_index_end": None,
                    "text": "second excerpt",
                }],
            },
        ])

    def test_follow_up_retrieval_uses_previous_answer_context(self):
        target = self.upload("database.md", "PostgreSQL B-tree indexes support ordered lookups.")
        for index in range(5):
            self.upload(f"guide-{index}.txt", "Python decorator implementation details.")
        results = rag.retrieve_context(
            "What are its limitations?",
            history=[
                {"role": "user", "content": "Explain PostgreSQL B-tree indexes."},
                {"role": "assistant", "content": "PostgreSQL B-tree indexes support ordered lookups."},
            ],
        )
        self.assertIn(target["document_id"], {row["document_id"] for row in results})

    def test_overlapping_chunks_are_merged_without_duplicate_text(self):
        uploaded = self.upload("long.txt", "decorator " + ("0123456789" * 100))
        chunk_ids = [
            chunk_id for chunk_id, (document_id, _) in rag.indexed_chunks.items()
            if document_id == uploaded["document_id"]
        ]
        results = []
        rag._append_unique_results(chunk_ids[:2], results, set())
        self.assertEqual(len(results), 1)
        self.assertEqual(len(results[0]["text"]), 950)

    def test_failed_persistence_leaves_index_intact(self):
        original = self.upload("notes.txt", "PostgreSQL index.")
        with patch.object(rag, "save_snapshot", side_effect=OSError("fixture write error")):
            with self.assertLogs("uvicorn.error", level="ERROR") as logs:
                self.assertEqual(self.client.delete(f"/documents/{original['document_id']}").status_code, 500)
            self.assertIn("event=document_delete_failed", logs.output[0])
        self.assertEqual(len(rag.vector_index), 1)
        self.assertEqual(rag.retrieve_context("PostgreSQL")[0]["document_id"], original["document_id"])

    def test_reference_budget_keeps_three_unicode_chunks(self):
        references = [
            {"document_id": str(index), "filename": f'notes "{index}".md', "text": "🐍" * 2000}
            for index in range(3)
        ]
        result = budget_references(references)
        self.assertEqual(len(result), 3)
        self.assertLessEqual(
            len(json.dumps(result, ensure_ascii=False).encode()),
            llm.REFERENCE_CONTEXT_BYTE_LIMIT,
        )
        for original, excerpt in zip(references, result):
            self.assertEqual(original["filename"], excerpt["filename"])
            self.assertTrue(original["text"].startswith(excerpt["text"].removesuffix("…")))
        self.assertEqual(budget_references(references[:1]), references[:1])

    def test_comparison_reference_budget_is_distributed_per_document(self):
        references = [
            {"document_id": f"document-{document}", "filename": f"file-{document}.txt", "text": "x" * 2000}
            for document in range(3)
            for _ in range(3)
        ]
        result = budget_references(references, fair_by_document=True)
        self.assertLessEqual(
            len(json.dumps(result, ensure_ascii=False).encode()),
            llm.REFERENCE_CONTEXT_BYTE_LIMIT,
        )
        document_sizes = {
            document: sum(
                len(row["text"].encode())
                for row in result
                if row["document_id"] == f"document-{document}"
            )
            for document in range(3)
        }
        self.assertLessEqual(max(document_sizes.values()) - min(document_sizes.values()), 6)

    def test_document_context_includes_page_and_chunk_locations(self):
        document = self.upload("locations.pdf", make_text_pdf("decorator example " * 220))
        source = rag.retrieve_context(
            "Explain this document",
            selected_document_ids=[document["document_id"]],
        )[0]
        self.assertEqual(source["page"], 1)
        self.assertIsInstance(source["chunk_index"], int)
        grouped = group_references([source])[0]["excerpts"][0]
        self.assertEqual(grouped["page"], 1)
        self.assertEqual(grouped["chunk_index"], source["chunk_index"])

    def test_comprehensive_document_queries_expand_sections_and_retrieval_depth(self):
        document = self.upload(
            "long.pdf",
            make_text_pdf("decorator implementation and findings " * 180),
        )
        query = "Summarize the entire document section by section, including limitations."
        with patch.object(rag.embedding_model, "encode", wraps=rag.embedding_model.encode) as encode, \
             patch.object(rag, "_ranked_chunk_ids", wraps=rag._ranked_chunk_ids) as ranked:
            results = rag.retrieve_context(query, selected_document_ids=[document["document_id"]])
        self.assertEqual(len(encode.call_args.args[0]), 1 + len(rag.SECTION_QUERY_FACETS))
        self.assertEqual(ranked.call_args.args[2], rag.COMPREHENSIVE_TOP_K)
        self.assertEqual({row["document_id"] for row in results}, {document["document_id"]})

    def test_short_compare_prompt_uses_comprehensive_retrieval(self):
        documents = [
            self.upload("one.pdf", make_text_pdf("decorator " + "technical design " * 110)),
            self.upload("two.pdf", make_text_pdf("postgresql " + "database operations " * 110)),
        ]
        ids = [document["document_id"] for document in documents]
        with patch.object(rag.embedding_model, "encode", wraps=rag.embedding_model.encode) as encode, \
             patch.object(rag, "_ranked_chunk_ids", wraps=rag._ranked_chunk_ids) as ranked:
            results = rag.retrieve_context("compare", selected_document_ids=ids)
        self.assertEqual(len(encode.call_args.args[0]), 1 + len(rag.SECTION_QUERY_FACETS))
        self.assertEqual(ranked.call_count, 2)
        self.assertTrue(all(call.args[2] == rag.COMPREHENSIVE_TOP_K for call in ranked.call_args_list))
        self.assertEqual({row["document_id"] for row in results}, set(ids))

    def test_selected_document_still_contributes_when_vector_search_has_no_hits(self):
        first = self.upload("first.pdf", make_text_pdf("decorator first unique evidence."))
        second = self.upload("second.pdf", make_text_pdf("postgresql second unique evidence."))
        ids = [first["document_id"], second["document_id"]]
        original_search = rag._ranked_chunk_ids
        calls = 0

        def miss_first_document(query_embeddings, rows, limit):
            nonlocal calls
            calls += 1
            if calls == 1:
                return []
            return original_search(query_embeddings, rows, limit)

        with patch.object(rag, "_ranked_chunk_ids", side_effect=miss_first_document):
            sources = rag.retrieve_context("compare", selected_document_ids=ids)
        self.assertEqual({source["document_id"] for source in sources}, set(ids))
        first_source = next(source for source in sources if source["document_id"] == ids[0])
        self.assertIn("decorator first unique evidence", first_source["text"])


class ChatTests(unittest.TestCase):
    def setUp(self):
        self.client = self.enterContext(TestClient(app))

    def test_legacy_stream_and_bad_payload(self):
        async def answer(*args, **kwargs):
            yield {"token": "Python", "status": "streaming"}

        with patch.object(chat, "generate_response", answer), patch.object(chat, "retrieve_context", return_value=[]):
            with self.client.websocket_connect("/ws/chat") as socket:
                socket.send_text("not json")
                self.assertEqual(socket.receive_json()["status"], "error")
                socket.send_json({"message": "Python"})
                self.assertEqual(socket.receive_json(), {"token": "Python", "status": "streaming"})
                self.assertEqual(socket.receive_json(), {"status": "done"})

    def test_websocket_passes_filename_filter_to_retrieval(self):
        async def answer(*args, **kwargs):
            yield {"token": "Python", "status": "streaming"}

        with patch.object(chat, "generate_response", answer), patch.object(
            chat, "retrieve_context", return_value=[]
        ) as retrieve:
            with self.client.websocket_connect("/ws/chat") as socket:
                socket.send_json({
                    "message": "Python",
                    "options": {"filename_filter": "guide.pdf"},
                })
                self.assertEqual(socket.receive_json()["status"], "streaming")
                self.assertEqual(socket.receive_json()["status"], "done")
            retrieve.assert_called_once_with("Python", [], None, "guide.pdf", None)

    def test_websocket_passes_selected_document_ids_to_retrieval(self):
        document_id = "selected-document-id"
        context = [{
            "document_id": document_id,
            "filename": "guide.pdf",
            "text": "Python reference",
        }]

        async def answer(*args, **kwargs):
            yield {"token": "Python", "status": "streaming"}

        async def available_models():
            return {"default": "openai/gpt-oss-20b", "models": []}

        with patch.object(chat, "generate_response", answer), patch.object(
            chat, "retrieve_context", return_value=context
        ) as retrieve, patch.object(chat, "get_models", available_models):
            with self.client.websocket_connect("/ws/chat") as socket:
                socket.send_json({
                    "message": "Compare these",
                    "options": {
                        "metadata": True,
                        "selected_document_ids": [document_id],
                    },
                })
                self.assertEqual(socket.receive_json()["sources"], context)
                self.assertEqual(socket.receive_json()["status"], "streaming")
                self.assertEqual(socket.receive_json()["status"], "done")
            retrieve.assert_called_once_with(
                "Compare these", [], None, None, [document_id]
            )

    def test_rate_limit_legacy_and_retry_after(self):
        async def limited(*args, **kwargs):
            if False:
                yield
            response = httpx.Response(429, headers={"retry-after": "17"}, request=httpx.Request("POST", "https://example.invalid"))
            raise RateLimitError("Test", response=response, body=None)

        with patch.object(chat, "generate_response", limited), patch.object(chat, "retrieve_context", return_value=[]):
            with self.client.websocket_connect("/ws/chat") as socket:
                socket.send_json({"message": "Python"})
                self.assertEqual(socket.receive_json(), {
                    "status": "error", "message": "Traffic is high. Please wait 10 seconds before asking again.",
                })
                socket.send_json({"message": "Python", "options": {"metadata": True}})
                self.assertEqual(socket.receive_json()["status"], "metadata")
                self.assertIn("10 seconds", socket.receive_json()["message"])
                socket.send_json({
                    "message": "Python",
                    "options": {"metadata": True, "provider_retry_after": True},
                })
                self.assertEqual(socket.receive_json()["status"], "metadata")
                self.assertIn("17 seconds", socket.receive_json()["message"])

    def test_disconnect_cancels_and_closes_the_stream(self):
        closed = Event()

        async def slow(*args, **kwargs):
            try:
                yield {"token": "Partial", "status": "streaming"}
                await asyncio.sleep(60)
            finally:
                closed.set()

        with patch.object(chat, "generate_response", slow), patch.object(chat, "retrieve_context", return_value=[]):
            with self.client.websocket_connect("/ws/chat") as socket:
                socket.send_json({"message": "Python"})
                self.assertEqual(socket.receive_json()["token"], "Partial")
            self.assertTrue(closed.wait(2))

    def test_chat_validation_and_timeout_error(self):
        async def timed_out(*args, **kwargs):
            if False:
                yield
            raise TimeoutError

        with patch.object(chat, "generate_response", timed_out):
            with self.client.websocket_connect("/ws/chat") as socket:
                socket.send_json({"message": "x" * 12001})
                self.assertIn("12,000", socket.receive_json()["message"])
                socket.send_json({"message": "Python", "options": {"memory_turns": 9}})
                self.assertEqual(socket.receive_json()["message"], "Invalid chat settings.")
                socket.send_json({"message": "Python", "options": {"rag": False}})
                self.assertEqual(socket.receive_json()["message"], "The response timed out. Please retry.")

    def test_history_is_budgeted_and_summarizes_older_turns(self):
        history = []
        for index in range(8):
            history.extend((
                {"role": "user", "content": f"Earlier decision {index}. " + ("question " * 250)},
                {"role": "assistant", "content": f"Implementation detail {index}. " + ("answer " * 250)},
            ))
        result = chat.validate_history(history, 8)
        self.assertLessEqual(
            sum(len(item["content"]) for item in result),
            chat.MAX_HISTORY_CONTEXT_CHARACTERS,
        )
        self.assertIn("Earlier conversation summary", result[0]["content"])
        self.assertIn("Implementation detail 7", result[-1]["content"])

    def test_empty_selected_document_evidence_returns_clear_error(self):
        generate_called = []

        async def answer(*args, **kwargs):
            generate_called.append(True)
            if False:
                yield

        with patch.object(chat, "generate_response", answer), patch.object(
            chat, "retrieve_context", return_value=[]
        ):
            with self.client.websocket_connect("/ws/chat") as socket:
                socket.send_json({
                    "message": "Summarize this document",
                    "options": {"selected_document_ids": ["missing-id"]},
                })
                response = socket.receive_json()
            self.assertEqual(response["status"], "error")
            self.assertIn("selected documents", response["message"])
            self.assertEqual(generate_called, [])

    def test_programming_follow_up_and_missing_evidence_reach_model_prompt(self):
        captured = []

        class FakeCompletions:
            async def create(self, **kwargs):
                captured.append(kwargs)
                return EmptyCompletionStream()

        fake_client = SimpleNamespace(
            chat=SimpleNamespace(completions=SimpleNamespace(create=FakeCompletions().create))
        )

        async def consume():
            async for _ in llm.generate_response(
                "This Python code raises NameError. Find the cause and fix it.",
                history=[
                    {"role": "user", "content": "Write a Python helper for parsing integers."},
                    {"role": "assistant", "content": "```python\ndef parse(value):\n    return int(value)\n```"},
                ],
                evidence_status="none",
            ):
                pass
            async for _ in llm.generate_response(
                "Summarize this document.",
                context=[{
                    "document_id": "doc-id",
                    "filename": "guide.md",
                    "text": "Retrieved excerpt",
                }],
                evidence_status="partial",
            ):
                pass

        with patch.object(llm, "client", fake_client):
            asyncio.run(consume())

        messages = captured[0]["messages"]
        self.assertIn("For debugging, identify the likely root cause", messages[0]["content"])
        self.assertIn("complete, runnable code", messages[0]["content"])
        self.assertIn("cannot substantiate an answer", messages[0]["content"])
        self.assertEqual(messages[1]["content"], "Write a Python helper for parsing integers.")
        self.assertIn("def parse(value)", messages[2]["content"])
        request = json.loads(messages[-1]["content"])
        self.assertEqual(request["evidence_status"], "none")
        self.assertEqual(request["references"], [])
        self.assertIn("This Python code raises NameError", request["question"])
        document_request = json.loads(captured[1]["messages"][-1]["content"])
        self.assertEqual(document_request["evidence_status"], "partial")
        self.assertEqual(document_request["references"], [{
            "document_id": "doc-id",
            "filename": "guide.md",
            "excerpts": [{
                "page": None,
                "chunk_index": None,
                "chunk_index_end": None,
                "text": "Retrieved excerpt",
            }],
        }])

    def test_system_prompt_handles_greetings_and_document_comparison_naturally(self):
        self.assertNotIn("I am DevAssist, designed only for programming assistance.", llm.SYSTEM_PROMPT)
        self.assertIn("Respond naturally to greetings and casual", llm.SYSTEM_PROMPT)
        self.assertIn("request is not itself a code-writing task", llm.SYSTEM_PROMPT)
        self.assertIn("do not repeat a fixed refusal sentence", llm.SYSTEM_PROMPT)
        self.assertIn("Never claim to inspect an image", llm.SYSTEM_PROMPT)
        self.assertIn("use a clear numbered", llm.SYSTEM_PROMPT)
        self.assertIn("Make the comparison explanatory", llm.SYSTEM_PROMPT)
        self.assertIn("treat those selected documents as the comparison target", llm.SYSTEM_PROMPT)
        self.assertIn("Do not ask", llm.SYSTEM_PROMPT)
        self.assertIn("explain why", llm.SYSTEM_PROMPT)
        self.assertIn("practical", llm.SYSTEM_PROMPT)
        self.assertIn("consequence", llm.SYSTEM_PROMPT)
        self.assertIn("quantitative", llm.SYSTEM_PROMPT)
        self.assertIn("not specified in the provided material", llm.SYSTEM_PROMPT)
        self.assertIn("Do not dump retrieved passage text", llm.SYSTEM_PROMPT)

    def test_multi_document_comparisons_get_detailed_output_budget(self):
        context = [
            {"document_id": "a", "filename": "a.pdf", "text": "A evidence"},
            {"document_id": "b", "filename": "b.pdf", "text": "B evidence"},
            {"document_id": "c", "filename": "c.pdf", "text": "C evidence"},
        ]
        limits, instruction = llm.response_budget(
            "compare and give proper explanation", context, "standard"
        )
        self.assertEqual(limits, llm.LENGTHS["long"][0])
        self.assertIn("thorough comparison", instruction)
        short_limits, _ = llm.response_budget(
            "compare", context, "short"
        )
        self.assertEqual(short_limits, llm.LENGTHS["short"][0])
        ordinary_limits, _ = llm.response_budget(
            "Explain the first document", context, "standard"
        )
        self.assertEqual(ordinary_limits, llm.LENGTHS["standard"][0])

    def test_answer_quality_cases_cover_core_request_types(self):
        cases_path = Path(__file__).with_name("answer_quality_cases.json")
        cases = json.loads(cases_path.read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(cases), 10)
        self.assertEqual(len({case["id"] for case in cases}), len(cases))
        categories = {case["category"] for case in cases}
        self.assertTrue({
            "correctness", "explanation", "document_comparison",
            "follow_up", "code_generation",
        }.issubset(categories))
        self.assertTrue(all(case.get("question") and case.get("quality_checks") for case in cases))

    def test_complex_question_prefers_an_active_higher_capability_model(self):
        used_models = []

        async def answer(*args, **kwargs):
            used_models.append(kwargs["model"])
            yield {"status": "streaming", "token": "Comparison"}

        async def available_models():
            return {
                "default": "openai/gpt-oss-20b",
                "models": [{"id": "llama-3.3-70b-versatile", "temperature": True}],
            }

        with patch.object(chat, "get_models", available_models), patch.object(
            chat, "generate_response", answer
        ):
            with self.client.websocket_connect("/ws/chat") as socket:
                socket.send_json({
                    "message": "Compare the architectures and explain every trade-off in detail.",
                    "options": {"rag": False, "metadata": True},
                })
                self.assertEqual(socket.receive_json()["model"], "llama-3.3-70b-versatile")
                self.assertEqual(socket.receive_json()["token"], "Comparison")
                self.assertEqual(socket.receive_json()["status"], "done")
        self.assertEqual(used_models, ["llama-3.3-70b-versatile"])

    def test_explicit_model_selection_is_not_overridden_for_complex_questions(self):
        used_models = []

        async def answer(*args, **kwargs):
            used_models.append(kwargs["model"])
            yield {"status": "streaming", "token": "Selected model"}

        async def available_models():
            return {
                "default": "openai/gpt-oss-20b",
                "models": [
                    {"id": "openai/gpt-oss-20b", "temperature": True},
                    {"id": "llama-3.3-70b-versatile", "temperature": True},
                ],
            }

        with patch.object(chat, "get_models", available_models), patch.object(
            chat, "generate_response", answer
        ):
            with self.client.websocket_connect("/ws/chat") as socket:
                socket.send_json({
                    "message": "Compare both architectures comprehensively and explain each trade-off.",
                    "options": {"rag": False, "model": "openai/gpt-oss-20b", "metadata": True},
                })
                self.assertEqual(socket.receive_json()["model"], "openai/gpt-oss-20b")
                self.assertEqual(socket.receive_json()["token"], "Selected model")
                self.assertEqual(socket.receive_json()["status"], "done")
        self.assertEqual(used_models, ["openai/gpt-oss-20b"])

    def test_context_limit_error_is_actionable(self):
        class ContextLimitError(Exception):
            status_code = 400

        async def rejected(*args, **kwargs):
            if False:
                yield
            raise ContextLimitError("maximum context length exceeded")

        with patch.object(chat, "BadRequestError", ContextLimitError), patch.object(
            chat, "generate_response", rejected
        ):
            with self.client.websocket_connect("/ws/chat") as socket:
                socket.send_json({"message": "Explain a large codebase"})
                response = socket.receive_json()
        self.assertEqual(response["status"], "error")
        self.assertIn("context limit", response["message"])
