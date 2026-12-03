# DevAssist regression checklist

Audit executed December 1, 2026. Use fixtures and an isolated browser origin for any test that edits, deletes, or clears data.

## Automated checks

- [x] **A1 — Frontend logic, 4 passed.** From `frontend`, run `node --test tests/chat-regression.test.js`. Checks legacy storage, rejection of unreadable archive shapes, stale-tab saves and conflicts, search of previous versions, version navigation, and Markdown/JSON/TXT serialization.
- [x] **A2 — Backend regressions, 11 passed.** From `backend`, run `.\venv\Scripts\python.exe -m unittest -v regression_tests`. Exercises FastAPI with TurboVec, isolated SQLite, 384-dimensional fixed embeddings, and simulated Groq streams; includes exact chunk boundaries, filename-filtered retrieval, duplicate filenames, deletion, clear, rollback, Unicode context cap, legacy frames, validation, cancellation, rate limits, and timeout behavior.
- [x] **A3 — Compilation and serving.** Python `py_compile` and imports passed; `npm.cmd run build` passed; configured ports `7498` and `8085` responded. `npm.cmd run lint --if-present` found no lint script. Vite reports a chunk-size warning.

## Live API and Groq

- [x] **L1 — Start the isolated backend and query `/health` and `/models`.** Verified active `openai/gpt-oss-20b` and unavailable historical model IDs. Uploaded a generated text PDF, a UTF-8 `.txt`, and a `.md`; each produced one chunk with real local embeddings.
- [x] **L2 — Stream over the original WebSocket protocol.** Sent a legacy message without options and received several token frames and `done`. Asked about an exact fact in the generated PDF, then a follow-up that relied on history. Verified three retrieved sources with filenames, live usage, RAG off, a remembered Python variable, a conflicting text instruction ignored in an uploaded Markdown fixture, and exact refusals for three non-programming requests.
- [x] **L3 — Verify both storage modes.** Checked the empty default live library after reload. Opened the isolated persistent store from a fresh process, checked counts and TurboVec retrieval, and verified the previously deleted fixture was absent.

## Browser checks

- [x] **U1 — History and tabs.** Load a legacy-format fixture; reload. Search by title and both message roles, check no-match and clear, and open the matching conversation. Rename in two tabs, including a same-chat conflict; verify both results survive. Cancel and then confirm deletion of a fixture chat.
- [x] **U2 — Chat workflow.** Send a suggestion and verify the automatic title. Check loading and streaming indicators, timestamps, partial save, Stop, edit branch, regeneration and navigation, retry, memory payload, source display and usage. Press Enter to send and Shift+Enter to insert a newline. Browser used deterministic WebSocket fixtures for precise state transitions; L2 covers real Groq.
- [x] **U3 — Documents.** Exercise file selection through the input handler and multi-file drop. Verify the drop overlay, uploading status, per-file error, refresh-in-progress queue, duplicate interaction guard, exact list counts, reload sync, and single/clear dialogs. Check Cancel leaves the file unchanged and confirm affects only the requested fixture(s).
- [x] **U4 — Rendering and downloads.** Verify highlighted fences, math, tables, safe handling of raw HTML, full-screen code, and explicit Mermaid rendering. Browser reported four completed downloads (`.md`, `.json`, `.txt`, `.py`). Verified full response and code copy payloads with controlled Clipboard API responses, plus the selected-text fallback for denied access.
- [x] **U5 — Layout and settings.** Exercise desktop, 360px mobile and 820px tablet layouts, sidebar collapse and mobile focus restoration, theme save/reload, autosizing and scroll-to-bottom. Verify Groq options, response length, temperature, memory and RAG switches persist.
- [ ] **Manual environment checks.** In the installed Windows browser, use the native file chooser and paste into a separate application to verify actual OS clipboard contents. Full screen-reader and sustained concurrency/load tests were not run.
