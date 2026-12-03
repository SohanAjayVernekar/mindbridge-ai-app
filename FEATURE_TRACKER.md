# DevAssist feature tracker

Audit baseline: existing v1.4 source, the complete upgrade and zero-removal instructions, and the supplied November 24, 2025 SRS v1.0. A verified 43-file source backup was made before the audit fixes at `%LOCALAPPDATA%\Temp\opencode\devassist-source-20261201-165210-117`. The backup excludes `.env`, dependency directories, browser storage, and document data.

**Retained** means the existing feature remains available; **Fixed** means the audit identified and corrected a regression or gap. Results refer to [the regression checklist](REGRESSION_CHECKLIST.md). Browser tests used a separate origin and document store with fixture data.

## Core AI and RAG

| Feature | Status | Actual result |
| --- | --- | --- |
| Programming-only system prompt and exact unrelated-question refusal | Retained, prompt clarified | **Pass L2:** live refusals for geography, cooking, and an instruction to override the weather restriction. Model-based scope is not a guarantee for every phrasing. |
| Groq integration, real-time WebSocket streaming, and existing transport format | Retained | **Pass A2/L2:** legacy requests with only `message` streamed tokens and `done` without new frame types. |
| Conversation memory and context-aware follow-ups | Retained | **Pass L2/U2:** live remembered variable and document follow-up; browser verified the selected answer version was sent in history. |
| API errors, rate-limit errors, timeout guidance | Fixed | **Pass A2/U2:** malformed and oversized input, failure/retry UI, timeout, exact legacy 429 message, and provider-specific retry delay for opt-in clients. Rate limits and timeouts were simulated for this check. |
| Stop generation, regenerate response, edit user messages | Retained | **Pass A2/U2:** disconnect closed a stalled stream; browser actions stopped, regenerated, and branched through the normal controls. |
| Copy complete response and individual code blocks | Fixed | **Pass U4:** browser verified both clipboard payloads, per-code-block “Copied!” feedback, and selected-text fallback when permission was denied. OS clipboard contents were not inspected. |
| PDF, TXT, Markdown, extension and size validation, and text extraction | Retained | **Pass A2/L1:** all three formats ingested; unsupported extension, invalid UTF-8, empty text, and the exact 5 MiB boundary were rejected. PDF requires extractable text. |
| 500-character chunks and 50-character overlap | Retained | **Pass A2:** boundary and overlap assertions. |
| Local `all-MiniLM-L6-v2` embeddings and TurboVec | Retained | Local embeddings run on CPU; TurboVec uses a 384-dimensional, 4-bit `IdMapIndex`. Backend regressions use fixed 384-dimensional vectors. |
| Top 3 retrieval, context limit, and untrusted document handling | Fixed | **Pass A2/L2:** three Unicode-heavy excerpts retained within the byte budget; live answer used a fixture fact and ignored a conflicting instruction embedded in the source. |
| Document-grounded answers, source filenames, source excerpts, and usage | Retained | **Pass L2/U2:** live answer returned the exact PDF fact; metadata contained source filenames, excerpts, and token usage; browser UI displayed them. |
| Unique IDs, list and counts, duplicate filenames, single delete, clear all | Retained | **Pass A2/U3:** deleting one duplicate retained the other; index and metadata stayed aligned; custom cancel and confirm flows tested. |
| Upload Document button, multiple uploads, drag/drop, progress, validation errors, duplicate-submit guard | Fixed | **Pass U3:** file-input change and drop paths, progress, per-file errors, and delayed sidebar refresh with a repeated drop. Native Windows file-picker interaction remains a manual check. |
| Document sidebar sync and default memory-only storage | Retained | **Pass U3/L3:** list reload and counts checked in the browser; live default library returned empty after reload. |
| Persistent TurboVec vectors and document metadata | Retained | Optional snapshot via `DEVASSIST_INDEX_PATH`; the serialized TurboVec index and metadata are restored together. |

## Conversations and UI

| Feature | Status | Actual result |
| --- | --- | --- |
| Older saved conversations, refresh persistence, active selection, multiple independent chats | Fixed | **Pass A1/U1:** original `devassist_chats_v1` shape loaded; unrelated tab edits both survived, same-chat conflicts created a recovery branch, and unreadable data was guarded from overwrite. |
| Automatic titles, custom rename and delete dialogs | Retained | **Pass U1/U2:** automatic title from a suggested prompt; rename and cancel/confirm delete with fixture chats. |
| Real-time case-insensitive title/question/answer search, archived answer search, clear, empty state and selection | Retained | **Pass A1/U1:** matching titles, current and archived text, empty and clear states, and selecting the intended conversation. |
| Markdown, JSON and plain-text conversation exports | Retained | **Pass A1/U4:** browser completed all three downloads; tests checked filenames, dates/metadata preservation, and unfinished code fences. |
| Edit branches, answer versions, version navigation and retry | Retained | **Pass A1/U2:** original retained after editing; regenerated versions navigated both ways; failed answer retried successfully. |
| Timestamps and automatic saving, including partial responses | Retained | **Pass U2:** timestamp and partial response observed in persisted data before completion. Older messages retain their original metadata; no timestamps were invented. |
| Dual-pane design, collapsible sidebar, responsive layouts, Lucide icons | Retained | **Pass U5:** desktop/tablet sidebar, 360px mobile drawer, focus restoration, and overflow checks at 360px and 820px. Design and icon usage also reviewed in source. |
| Dark/light themes, persisted preference, toasts, lightweight animations, tooltips, keyboard focus | Retained | **Pass U4/U5:** theme reload, visible copy toast and dialog focus checks. Full assistive-technology and animation testing was not performed; reduced-motion CSS and tooltips reviewed in source. |
| Suggested programming questions, code/natural-language textarea, loading/streaming/upload indicators | Retained | **Pass U2/U3:** suggestion sent, text and code passed through, states visible before and during fixture streams and uploads. |
| Markdown, syntax highlighting, math, formatted tables, secure Mermaid preview | Retained | **Pass U4:** highlighted Python fence, KaTeX, table, inert raw HTML, actual Mermaid image load. Diagrams require an explicit render action; unsafe directives and oversized inputs are rejected. |
| Full-screen code view, code file download | Retained | **Pass U4:** opened the exact code text in the dialog and completed a `.py` download. |
| Auto-scroll, scroll-to-bottom, resizing composer, Enter and Shift+Enter | Retained | **Pass U2/U5:** scroll control and composer growth verified; Enter sent and native Shift+Enter inserted a newline. |

## Settings, operations and security

| Feature | Status | Actual result |
| --- | --- | --- |
| Model selector verified against Groq, response length, temperature where supported, memory turns and RAG toggle | Retained | **Pass L1/L2/U5:** active default verified, settings saved and restored, live short/temperature request worked, and RAG off returned no sources. Provider-specific limits still apply. |
| FastAPI/Uvicorn, Vue 3 Composition API/Vite/Tailwind, Windows ports, `GET /`, Swagger, `POST /upload`, `/ws/chat` | Retained | **Pass A2/A3/L1/L2:** existing routes, payloads, ports and Vue build verified; no stack replacement. |
| Health check, document endpoint proxy, model endpoint | Retained | **Pass A3/L1:** live health through configured ports, verified model endpoint and document API. |
| Async generation, cancellation, timeout, bounded queues, input validation and concurrency protection | Retained | **Pass A2:** stream cancellation, timeout/validation fixtures, and transactional mutation rollback. Semaphore and bounded queue were source-reviewed; no sustained load test was run. |
| Secure environment loading, key protection and structured event logging | Retained | **Pass A2/A3/L1:** application used backend-only configuration; no key copied into the backup, frontend, or test output. Structured event log asserted on simulated failure. |
| Secure Markdown and no auto-execution of generated code | Retained | **Pass U4/source review:** raw HTML remained inert; code actions only copy, preview or download text. Mermaid uses a restricted renderer and displays its SVG as an image. |

See [SRS compliance](SRS_COMPLIANCE.md) for historical model availability, prompt placement and dependency differences. The existing inactive Vue starter components and CLI smoke scripts were preserved.

## Known limits

- Chat history is browser-local. The stale-tab merge preserves independently saved changes and observed conflicts, but browser `localStorage` does not provide transactions for simultaneous writes.
- The backend's programming scope and its use of retrieved evidence are prompt-driven. The recorded refusal and injection tests cover specific cases.
- Scanned PDF pages need an existing text layer. Optional persistent document storage supports one backend worker per database.
- Native picker, OS clipboard paste, screen-reader coverage, and sustained load testing remain manual or unrun. The production build emits a chunk-size warning; no lint script is configured.
