
from io import BytesIO
from pathlib import Path
from threading import Lock
from datetime import datetime, timezone
from uuid import uuid4

from turbovec import IdMapIndex
import numpy as np
from pypdf import PdfReader
from sentence_transformers import SentenceTransformer
from config import INDEX_PATH
from document_intent import is_comparison_request
from document_store import (
    delete_original,
    load_original,
    load_snapshot,
    save_original,
    save_snapshot,
)


CHUNK_SIZE = 500
CHUNK_OVERLAP = 50
TOP_K = 3
ADAPTIVE_TOP_K = 6
COMPREHENSIVE_TOP_K = 12
COMPLEX_QUERY_MARKERS = (
    "compare", "comparison", "summarize", "summary", "comprehensive",
    "in detail", "all differences", "every difference", "deep dive",
    "thoroughly", "across all", "analyze all",
)
COMPREHENSIVE_QUERY_MARKERS = (
    # A short prompt such as "compare" is still a document-level comparison
    # when attachments are selected. Give every selected file its own
    # retrieval budget and section-facet queries without requiring more wording.
    "compare", "comparison", "differentiate", "differences between",
    "full document", "whole document", "entire document", "full pdf",
    "whole pdf", "entire pdf", "all sections", "section by section",
    "summarize each", "every difference", "all differences", "all content",
    "comprehensive", "thoroughly", "in depth", "deep dive",
)
SECTION_QUERY_FACETS = (
    "purpose objectives and scope",
    "organization sections and key topics",
    "methods approach evidence and implementation",
    "results findings implications and conclusions",
    "limitations assumptions risks and open questions",
)

MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"

embedding_model = None
vector_index, documents, indexed_chunks = load_snapshot(MODEL_NAME)
document_originals = {}

lock = Lock()


class MissingSelectedDocuments(ValueError):
    def __init__(self, missing_ids):
        self.missing_ids = missing_ids
        super().__init__("Some selected documents have no accessible indexed text.")


def is_complex_document_query(question):
    normalized = " ".join(question.casefold().split())
    return (
        len(normalized) >= 180
        or is_comprehensive_document_query(question)
        or any(marker in normalized for marker in COMPLEX_QUERY_MARKERS)
    )


def is_comprehensive_document_query(question):
    normalized = " ".join(question.casefold().split())
    return any(marker in normalized for marker in COMPREHENSIVE_QUERY_MARKERS)


def initialize_model():
    global embedding_model

    if embedding_model is None:
        model = SentenceTransformer(
            MODEL_NAME,
            device="cpu"
        )
        if vector_index is not None and vector_index.dim != model.get_embedding_dimension():
            raise ValueError("The stored embedding dimension differs from the local model.")
        embedding_model = model


def _publish(index, metadata, chunks):
    global vector_index, documents, indexed_chunks

    # Commit persistence before publishing the new in-memory state.
    save_snapshot(MODEL_NAME, index, metadata, chunks)
    vector_index, documents, indexed_chunks = index, metadata, chunks


def extract_pages(filename, content):
    extension = Path(filename).suffix.lower()
    if extension == ".pdf":
        try:
            reader = PdfReader(BytesIO(content))
            pages = [page.extract_text() or "" for page in reader.pages]
        except Exception as error:
            raise ValueError(
                "Unable to read this PDF."
            ) from error
    elif extension in [".txt", ".md"]:
        try:
            pages = [content.decode("utf-8-sig")]
        except UnicodeDecodeError as error:
            raise ValueError(
                "Please upload a UTF-8 text file."
            ) from error
    else:
        raise ValueError("Unsupported file format.")

    text = ""
    page_ranges = []
    for page_number, page_text in enumerate(pages, 1):
        if page_number > 1:
            text += "\n"
        start = len(text)
        text += page_text
        page_ranges.append({
            "page": page_number,
            "start": start,
            "end": len(text),
        })
    return text, page_ranges


def extract_text(filename, content):
    return extract_pages(filename, content)[0]


def chunk_text_with_offsets(text):
    chunks = []
    start = 0
    while start < len(text):
        end = min(start + CHUNK_SIZE, len(text))
        chunks.append((text[start:end], start, end))
        if end == len(text):
            break
        start = end - CHUNK_OVERLAP
    return chunks


def chunk_text(text):
    return [chunk for chunk, _, _ in chunk_text_with_offsets(text)]


def add_document(filename, content, owner=None, project_id=None):
    text, page_ranges = extract_pages(filename, content)

    if not text.strip():
        raise ValueError(
            "No readable text found in the document."
        )

    # Keep every new chunk within one physical page so a citation can open it directly.
    positioned_chunks = []
    chunk_pages = []
    for page in page_ranges:
        offset = page["start"]
        for passage, start, end in chunk_text_with_offsets(text[offset:page["end"]]):
            if passage.strip():
                positioned_chunks.append((passage, offset + start, offset + end))
                chunk_pages.append(page["page"])
    if not positioned_chunks:
        raise ValueError("No readable text found in the document.")
    chunks = [chunk for chunk, _, _ in positioned_chunks]

    with lock:

        initialize_model()

        embeddings = embedding_model.encode(
            chunks,
            normalize_embeddings=True,
            convert_to_numpy=True
        )

        embeddings = np.ascontiguousarray(
            embeddings, dtype=np.float32
        )

        document_id = str(uuid4())
        start_id = max(indexed_chunks, default=-1) + 1
        chunk_locations = {}
        for index, (_, start, end) in enumerate(positioned_chunks):
            chunk_locations[str(start_id + index)] = {
                "page": chunk_pages[index],
                "start": start,
                "end": end,
                "chunk_index": index,
            }
        document = {
            "id": document_id,
            "filename": filename,
            "chunks": len(chunks),
            "page_count": len(page_ranges),
            "page_ranges": page_ranges,
            "chunk_locations": chunk_locations,
            "project_id": project_id,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "trashed_at": None,
        }
        rows = {
            start_id + i: (document_id, chunk)
            for i, chunk in enumerate(chunks)
        }
        if vector_index is None:
            index = IdMapIndex(dim=384, bit_width=4)
        else:
            index = IdMapIndex.from_bytes(vector_index.to_bytes()) if INDEX_PATH is not None else vector_index
        metadata = {**documents, document_id: {**document, "owner": owner}}
        updated_rows = {**indexed_chunks, **rows}
        index.add_with_ids(
            embeddings,
            np.array(list(rows), dtype=np.uint64)
        )
        _publish(index, metadata, updated_rows)
        return {key: value for key, value in document.items() if key not in {"page_ranges", "chunk_locations"}}


def store_original(document_id, owner, filename, content):
    with lock:
        document = documents.get(document_id)
        if document is None or document.get("owner") != owner:
            raise ValueError("Document is no longer available.")
        save_original(document_id, owner, filename, content)
        document_originals[document_id] = {
            "owner": owner,
            "filename": filename,
            "content": bytes(content),
        }


def get_original(document_id, owner):
    with lock:
        document = documents.get(document_id)
        if document is None or document.get("owner") != owner:
            return None
        stored = document_originals.get(document_id)
        if stored and stored["owner"] == owner:
            return {"filename": document["filename"], "content": stored["content"]}
        original = load_original(document_id, owner)
        if original is None:
            return None
        return {"filename": document["filename"], "content": original["content"]}


def _public_document(document):
    return {
        key: value
        for key, value in document.items()
        if key not in {"owner", "page_ranges", "chunk_locations"}
    }


def get_document(document_id, owner, include_trashed=False):
    with lock:
        document = documents.get(document_id)
        if (
            document is None
            or document.get("owner") != owner
            or (document.get("trashed_at") and not include_trashed)
        ):
            return None
        return _public_document(document)


def _document_snapshot(owner, project_id=None, include_trashed=False, trashed_only=False):
    scope = [
        {
            key: value
            for key, value in document.items()
            if key not in {"owner", "page_ranges", "chunk_locations"}
        }
        for document in documents.values()
        if document.get("owner") == owner
        and (project_id is None or document.get("project_id") == project_id)
        and (include_trashed or trashed_only or not document.get("trashed_at"))
        and (not trashed_only or document.get("trashed_at"))
    ]
    return {
        "documents": scope,
        "document_count": len(scope),
        "chunk_count": sum(document["chunks"] for document in scope),
    }


def list_documents(owner=None, project_id=None, include_trashed=False, trashed_only=False):
    with lock:
        return _document_snapshot(owner, project_id, include_trashed, trashed_only)


def trash_document(document_id, owner=None):
    with lock:
        document = documents.get(document_id)
        if document is None or document.get("owner") != owner:
            return None
        if document.get("trashed_at"):
            return _public_document(document)
        updated = {
            **documents,
            document_id: {
                **document,
                "trashed_at": datetime.now(timezone.utc).isoformat(),
            },
        }
        _publish(vector_index, updated, indexed_chunks)
        return _public_document(updated[document_id])


def restore_document(document_id, owner=None):
    with lock:
        document = documents.get(document_id)
        if document is None or document.get("owner") != owner or not document.get("trashed_at"):
            return None
        updated = {**documents, document_id: {**document, "trashed_at": None}}
        _publish(vector_index, updated, indexed_chunks)
        return _public_document(updated[document_id])


def update_document_metadata(document_id, owner, project_id=None, filename=None):
    if filename is not None:
        filename = Path(filename).name.strip()
        if (
            not filename or len(filename) > 255 or not filename.isprintable()
            or Path(filename).suffix.lower() not in {".pdf", ".txt", ".md"}
        ):
            raise ValueError("Document filename must be a PDF, TXT, or Markdown filename.")
    with lock:
        document = documents.get(document_id)
        if document is None or document.get("owner") != owner or document.get("trashed_at"):
            return None
        updated_document = {
            **document,
            "project_id": project_id,
            **({"filename": filename} if filename is not None else {}),
        }
        updated = {**documents, document_id: updated_document}
        _publish(vector_index, updated, indexed_chunks)
        return _public_document(updated[document_id])


def _remove_documents(ids):
    if not ids:
        return

    original_rows = {
        document_id: documents[document_id].get("owner")
        for document_id in ids if document_id in documents
    }
    metadata = {
        key: doc for key, doc in documents.items()
        if key not in ids
    }

    if not metadata:
        _publish(None, {}, {})
    else:
        index = IdMapIndex.from_bytes(
            vector_index.to_bytes()
        )
        remaining = {}
        for chunk_id, row in indexed_chunks.items():
            if row[0] in ids:
                if not index.remove(chunk_id):
                    raise RuntimeError("Missing vector")
            else:
                remaining[chunk_id] = row
        _publish(index, metadata, remaining)
    for document_id, owner in original_rows.items():
        delete_original(document_id, owner)
        document_originals.pop(document_id, None)


def delete_document(document_id, owner=None):
    with lock:
        document = documents.get(document_id)
        if document is None or document.get("owner") != owner:
            return None
        _remove_documents({document_id})
        return _document_snapshot(owner)


def clear_documents(owner=None):
    with lock:
        _remove_documents({key for key, doc in documents.items() if doc.get("owner") == owner})
        return _document_snapshot(owner)


def unassign_project(owner, project_id):
    with lock:
        updated = {
            document_id: (
                {**document, "project_id": None}
                if document.get("owner") == owner and document.get("project_id") == project_id
                else document
            )
            for document_id, document in documents.items()
        }
        if updated != documents:
            _publish(vector_index, updated, indexed_chunks)


def _ranked_chunk_ids(query_embeddings, rows, limit):
    allowed_ids = set(rows)
    allowlist = np.array(rows, dtype=np.uint64)
    scores, indices = vector_index.search(
        query_embeddings,
        k=min(limit, len(rows)),
        allowlist=allowlist
    )

    relevance = {}
    for query_number, hits in enumerate(indices):
        for score, index in zip(scores[query_number], hits):
            chunk_id = int(index)
            if chunk_id in allowed_ids:
                relevance[chunk_id] = max(
                    relevance.get(chunk_id, -2),
                    score - 0.08 * query_number
                )
    return sorted(relevance, key=relevance.get, reverse=True)[:limit]


def _comparison_chunks(ranked, rows, locations, limit):
    # Reserve part of each document's budget for an overview across its length.
    ordered = sorted(rows, key=lambda row: locations.get(str(row), {}).get("chunk_index", row))
    if len(ordered) <= limit:
        return ordered
    # One candidate per page. Older indexes without page locations use chunk order.
    first_on_page = {}
    for row in ordered:
        page = locations.get(str(row), {}).get("page")
        first_on_page.setdefault(page, row)
    count = max(2, limit // 2)
    candidates = list(first_on_page.values()) if len(first_on_page) >= count else ordered
    anchors = [candidates[i * (len(candidates) - 1) // (count - 1)] for i in range(count)]
    chosen = set(list(dict.fromkeys([*anchors, *ranked, *ordered]))[:limit])
    return [row for row in ordered if row in chosen]


def _append_unique_results(chunk_ids, results, seen):
    for chunk_id in chunk_ids:
        document_id, text = indexed_chunks[chunk_id]
        location = documents[document_id].get("chunk_locations", {}).get(str(chunk_id), {})
        key = (document_id, text)
        if key in seen:
            continue
        seen.add(key)
        merged = False
        for result in reversed(results):
            if result["document_id"] != document_id or result["page"] != location.get("page"):
                continue
            maximum_overlap = min(CHUNK_OVERLAP, len(result["text"]), len(text))
            if maximum_overlap < CHUNK_OVERLAP:
                continue
            start, end = location.get("start"), location.get("end")
            if start is None or end is None or result["start"] is None or result["end"] is None:
                continue
            if start == result["end"] - CHUNK_OVERLAP and result["text"].endswith(text[:CHUNK_OVERLAP]):
                result["text"] += text[CHUNK_OVERLAP:]
                merged = True
            elif end == result["start"] + CHUNK_OVERLAP and text.endswith(result["text"][:CHUNK_OVERLAP]):
                result["text"] = text + result["text"][CHUNK_OVERLAP:]
                merged = True
            if merged:
                result["start"] = min(result["start"], start)
                if location.get("chunk_index") is not None and result.get("chunk_index") is not None:
                    result["chunk_index"] = min(result["chunk_index"], location["chunk_index"])
                result["end"] = max(result.get("end", 0), location.get("end", 0))
                if location.get("chunk_index") is not None:
                    result["chunk_index_end"] = max(
                        result.get("chunk_index_end") or 0, location["chunk_index"]
                    )
                break
        if merged:
            continue
        results.append({
            "document_id": document_id,
            "filename": documents[document_id]["filename"],
            "text": text,
            "page": location.get("page"),
            "start": location.get("start"),
            "end": location.get("end"),
            "chunk_index": location.get("chunk_index"),
            "chunk_index_end": location.get("chunk_index"),
        })


def retrieve_context(
    question,
    history=None,
    owner=None,
    filename_filter=None,
    selected_document_ids=None,
    project_id=None,
    shared_document_owners=None,
    report_missing=False,
):

    with lock:

        if vector_index is None or len(vector_index) == 0:
            if report_missing and selected_document_ids:
                raise MissingSelectedDocuments(selected_document_ids)
            return []

        available_documents = {
            document_id: document
            for document_id, document in documents.items()
            if not document.get("trashed_at")
            and (
                document.get("owner") == owner
                or (
                    document_id in (shared_document_owners or {})
                    and shared_document_owners[document_id] == document.get("owner")
                )
            )
            and (
                project_id is None
                or (
                    document.get("owner") == owner
                    and document.get("project_id") == project_id
                )
            )
            and (
                selected_document_ids or filename_filter is None
                or document["filename"] == filename_filter
            )
        }
        rows_by_document = {}
        for chunk_id, (document_id, _) in indexed_chunks.items():
            if document_id in available_documents:
                rows_by_document.setdefault(document_id, []).append(chunk_id)

        selected_ids = list(dict.fromkeys(selected_document_ids or []))
        if selected_ids:
            missing = [document_id for document_id in selected_ids if document_id not in rows_by_document]
            if missing:
                if report_missing:
                    raise MissingSelectedDocuments(missing)
                return []
            selected_rows = [
                (document_id, rows_by_document[document_id])
                for document_id in selected_ids
                if rows_by_document.get(document_id)
            ]
            if not selected_rows:
                return []
            rows = [chunk_id for _, chunk_ids in selected_rows for chunk_id in chunk_ids]
        else:
            rows = [chunk_id for chunk_ids in rows_by_document.values() for chunk_id in chunk_ids]

        if not rows:
            return []

        initialize_model()
        queries = [question[:1200]]
        if history:
            recent_user_questions = [item["content"][:400] for item in history if item["role"] == "user"]
            recent_assistant_answers = [item["content"][:400] for item in history if item["role"] == "assistant"]
            if recent_user_questions or recent_assistant_answers:
                contextual_query = [question[:500], *reversed(recent_user_questions[-2:])]
                if recent_assistant_answers:
                    contextual_query.append(recent_assistant_answers[-1])
                queries.append("\n".join(contextual_query))

        comparing = len(selected_ids) > 1 and is_comparison_request(question, history)
        comprehensive = comparing or is_comprehensive_document_query(question)
        if comprehensive:
            queries.extend(
                f"{question[:300]} {facet}"
                for facet in SECTION_QUERY_FACETS
            )

        query_embeddings = embedding_model.encode(
            queries,
            normalize_embeddings=True,
            convert_to_numpy=True
        )

        query_embeddings = np.ascontiguousarray(
            query_embeddings, dtype=np.float32
        )

        results = []
        seen = set()
        retrieval_limit = (
            COMPREHENSIVE_TOP_K if comprehensive
            else ADAPTIVE_TOP_K if is_complex_document_query(question)
            else TOP_K
        )
        if selected_ids:
            for document_id, chunk_ids in selected_rows:
                document_results = _ranked_chunk_ids(
                    query_embeddings, chunk_ids, retrieval_limit
                )
                # Keep each selected, indexed document in a comparison even
                # when vector search returns no hits for that document.
                if comparing:
                    document_results = _comparison_chunks(
                        document_results, chunk_ids, documents[document_id].get("chunk_locations", {}),
                        retrieval_limit,
                    )
                elif not document_results:
                    first_chunk = min(
                        chunk_ids,
                        key=lambda chunk_id: documents[document_id]
                        .get("chunk_locations", {})
                        .get(str(chunk_id), {})
                        .get("chunk_index", 0),
                    )
                    document_results = [first_chunk]
                _append_unique_results(document_results, results, seen)
        else:
            _append_unique_results(
                _ranked_chunk_ids(query_embeddings, rows, retrieval_limit),
                results,
                seen
            )

        return results
