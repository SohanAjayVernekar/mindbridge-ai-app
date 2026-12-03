# MindBridge AI Architecture

MindBridge AI is a local-first programming assistant. The browser hosts the Vue
workspace and keeps conversation history; FastAPI handles accounts, document
processing, retrieval, and chat orchestration; Groq generates streamed answers.
Document embeddings are computed locally.

The browser-facing product is named **MindBridge AI**. Some internal names,
including the FastAPI title and browser storage keys, retain **DevAssist** for
compatibility.

## System context

```mermaid
flowchart LR
  person[User] --> browser[Browser]

  subgraph client[Frontend]
    browser --> shell[AccessShell.vue]
    shell --> workspace[App.vue two-level navigation and chat]
    workspace --> local[(Browser localStorage)]
    workspace --> library[DocumentLibrary.vue]
    workspace --> markdown[ChatMarkdown.vue]
    workspace --> panel[WorkspacePanel.vue]
    panel --> pdf[DocumentViewer.vue PDF.js]
    panel --> editor[CodeEditor.vue Monaco]
    workspace --> tasks[TasksView.vue]
    workspace --> downloads[DownloadsView.vue]
    workspace --> space[SpaceView.vue]
    workspace --> settings[SettingsView.vue]
    workspace --> profile[ProfileView.vue]
  end

  subgraph server[Backend - FastAPI]
    api[main.py routes]
    auth[accounts.py]
    chat[chat.py WebSocket]
    rag[rag.py retrieval and ingestion]
    store[document_store.py]
    workspaceStore[workspace_store.py]
    llm[llm.py]
    api --> auth
    api --> rag
    api --> workspaceStore
    chat --> auth
    chat --> rag
    chat --> llm
    rag --> store
  end

  workspace -->|HTTP: auth, models, documents, projects, artifacts, uploads| api
  workspace <-->|WebSocket: /ws/chat| chat
  auth --> accountsDb[(SQLite accounts and sessions)]
  store -. optional snapshot .-> indexDb[(SQLite document index)]
  workspaceStore --> workspaceDb[(SQLite projects, preferences, artifacts, versions)]
  rag --> embeddings[Local Sentence Transformers model]
  rag --> vectors[In-memory TurboVec IdMapIndex]
  llm <-->|HTTPS streaming API| groq[Groq]
```

In development, Vite serves the frontend on `http://localhost:7498` and proxies
API and WebSocket requests to FastAPI on `http://127.0.0.1:8085`. The browser
uses same-origin URLs; Vite handles the local proxy. A production host must
serve the SPA for its client routes and proxy the API paths and WebSocket
upgrade to FastAPI on the same origin.

## Source map

| Area | Responsibility |
| --- | --- |
| `frontend/src/main.js` | Imports global styles and mounts the Vue application. |
| `frontend/src/AccessShell.vue` | Selects cover, login, registration, or workspace; reads and changes the account session. |
| `frontend/src/App.vue` | Workspace state, two-level navigation, chat lifecycle, project controls, WebSocket streaming, browser history, and panel resizing. |
| `frontend/src/components/DocumentLibrary.vue` | Project-aware upload, filter, list, refresh, delete, and document-open UI. |
| `frontend/src/components/WorkspacePanel.vue` | Document tabs, project-scoped artifact editor, version history, downloads, and selected-text AI handoff. |
| `frontend/src/components/DocumentViewer.vue` | Authorized original-file loading, PDF.js page rendering, search, selectable text, TXT/Markdown previews, and download. |
| `frontend/src/components/CodeEditor.vue` | Monaco editor configuration, syntax modes, theme, and code selection events. |
| `frontend/src/components/TasksView.vue` | Browser-local tasks scoped to account and selected project. |
| `frontend/src/components/DownloadsView.vue` | Project-scoped original document and artifact download list. |
| `frontend/src/components/SpaceView.vue` | Searchable document/artifact management, trash, sharing, and project views. |
| `frontend/src/components/SettingsView.vue` | Searchable settings categories, account preferences, provider usage, and data controls. |
| `frontend/src/components/ProfileView.vue` | Private profile editing, optional public profile, project showcase, and usage statistics. |
| `frontend/src/components/AiSettings.vue` | Model and response settings, memory, temperature, and RAG preferences. |
| `frontend/src/components/ChatMarkdown.vue` and `frontend/src/markdown.js` | Safe Markdown rendering, syntax highlighting, code actions, KaTeX, and Mermaid previews. |
| `frontend/src/chatStorage.js`, `chatArchive.js`, `answerVersions.js` | Browser chat archive validation, synchronization, export, and answer branching/version selection. |
| `frontend/src/aiPreferences.js` | Reads and validates AI preferences in browser storage. |
| `frontend/vite.config.js` | Vite development server and API/WebSocket proxy configuration. |
| `backend/main.py` | FastAPI app, health routes, file upload/content, document, project, and artifact endpoints. |
| `backend/accounts.py` | Account registration/login/logout, signed-in session lookup, and workspace ownership. |
| `backend/chat.py` | Model listing and WebSocket request validation, retrieval orchestration, and stream framing. |
| `backend/rag.py` | Text extraction, chunking, local embeddings, TurboVec retrieval, and owner-scoped document operations. |
| `backend/document_store.py` | Optional SQLite snapshot of the TurboVec index, chunk rows, and document metadata. |
| `backend/workspace_store.py` | Owner-scoped project preferences, artifacts, and artifact version history in SQLite. |
| `backend/llm.py` | Groq client, active model list cache, prompt construction, reference budgeting, and token streaming. |
| `backend/config.py` | Loads backend `.env` and resolves model, storage, and allowed-origin configuration. |

## Main runtime flows

### Startup and navigation

1. `main.js` mounts `AccessShell.vue`.
2. `AccessShell.vue` handles `/`, `/login`, `/register`, and `/workspace` with
   the History API rather than a separate router package.
3. It reads `/auth/session`; the workspace renders after that check completes.
   If the account service is unavailable, the user can still work as a guest.
4. `App.vue` loads the account-local chat archive and builds the two-level rail,
   collapsible sidebar, chat, task/download views, and resizable document panel.
   The rail routes every visible destination to a working view or settings
   dialog.

### Chat and streamed answers

```mermaid
sequenceDiagram
  actor User
  participant UI as Vue workspace
  participant API as FastAPI /ws/chat
  participant RAG as Local retrieval
  participant Groq as Groq API

  User->>UI: Submit programming question
  UI->>UI: Collect valid recent turns and preferences
  UI->>API: WebSocket message, history, options, workspace_id, project_id
  API->>API: Validate request and resolve guest/account owner
  opt Project selected
    API->>API: Validate project ownership and apply project AI preferences
  end
  opt RAG enabled
    API->>RAG: Retrieve matching owner-scoped excerpts
    RAG-->>API: Up to three relevant chunks
  end
  API->>Groq: Programming prompt, history, references, model options
  loop Streamed output
    Groq-->>API: Token / usage information
    API-->>UI: streaming or metadata frame
  end
  API-->>UI: done frame
  UI->>UI: Render Markdown and save conversation locally
```

The browser sends the question, selected options, recent conversation history,
selected attachment document IDs, and a workspace identifier. Follow-up turns
carry forward the latest selected document set; attaching a new set replaces
that selection, and the composer can clear the inherited set. When a project is selected it also sends that project ID; the
backend validates ownership and retrieves only that project's document rows.
Long histories are budgeted
and older turns are summarized extractively. `llm.py` builds the
programming-focused prompt and streams Groq output. The browser appends tokens
as they arrive, displays returned source/model/usage metadata, and saves the
completed or interrupted response with its attachment cards.

The WebSocket protocol uses JSON frames with `streaming`, `metadata`, `done`,
and `error` statuses. The chat endpoint limits concurrent generation and
request queue size. Request and history lengths, response length, memory turns,
and temperature are validated in `chat.py`.

### Document ingestion and retrieval

1. The document library sends `PDF`, `TXT`, or `MD` files smaller than 5 MiB to
   `POST /upload`, with the selected project ID when applicable.
2. FastAPI extracts text (`pypdf` for PDFs, UTF-8 for text formats) and rejects
   empty or unreadable documents.
3. `rag.py` splits text into 500-character chunks with 50 characters of
   overlap, then lazily loads `sentence-transformers/all-MiniLM-L6-v2` on CPU.
4. Normalized embeddings are added to a 384-dimensional, 4-bit TurboVec
   `IdMapIndex`. Document
   metadata records the owner; each chunk row maps back to its document ID.
5. On an ordinary RAG request, retrieval searches only the current owner's rows,
   uses the current question and recent conversation context, and keeps the
   global Top-3. Complex document queries retrieve up to six chunks; a
   comprehensive review retrieves up to twelve and adds semantic queries for
   purpose/scope, organization, methods, findings, and limitations.
6. Selected comparison documents are searched independently through TurboVec
   allowlists. Repeated and overlapping excerpts are merged, and each evidence
   record retains filename, document ID, page, and chunk location.
7. `llm.py` gives selected documents a fair share of a 10,000-byte serialized
   reference budget, then groups evidence by source while preserving page and
   chunk citations in each excerpt record. Retrieved document text is treated
   as untrusted reference data, not as instructions, and incomplete evidence
   is identified as such.

The first upload can take longer while the local embedding model is downloaded
or initialized. With no persistence setting, the document library exists in
backend memory and is cleared when the backend process restarts. Original bytes
are kept in memory by default; enabling `DEVASSIST_INDEX_PATH` stores them with
the index metadata in the optional SQLite document database. The document
viewer sends the document ID, workspace identity, and selected project ID when
requesting original content. FastAPI checks the owner and project association
and sends `no-store` and `nosniff` headers.

### Projects and workspace artifacts

Projects and artifacts are stored in the separate `workspace_store.py` SQLite
database (`MINDBRIDGE_WORKSPACE_PATH`, default `backend/data/workspace.sqlite3`).
Project CRUD and artifact reads/writes require the account owner. Project
preferences are validated before they are applied to a chat request. The UI
filters document and artifact lists by the selected project and sends the
project ID with uploads and chat retrieval. Deleting a project unassigns its
documents and leaves the document bytes and index entries intact.

Space uses the same owner-checked document and artifact stores. Document and
artifact trash timestamps, username-based read-only shares, profile data,
account preferences, and usage events are maintained through additive,
idempotent SQLite migrations. Sharing grants access only to the specific item;
owners can revoke a share, while recipients can remove it from their list.
Trash operations revoke active shares. Original upload bytes follow the
document-index persistence setting, while saved artifacts persist in the
workspace database independently of the transient vector index.

The right workspace maintains open document tabs by document ID, so identical
filenames remain distinct. PDF.js renders actual PDF pages; TXT files use a
plain-text preview and Markdown uses the application's existing safe renderer.
Source citations carry document IDs and page metadata, and open the correct
document/page. Code and writing artifacts are saved by account and project;
Monaco edits source without executing it. Previous content is retained as a
version when an artifact is saved again. The Tasks view is currently browser
local storage (account/project keyed), rather than a server-synchronized task
service.

### Authentication and workspace ownership

- Guest access requires no account. Guest documents are shared in the active
  document store and persist across restarts when document persistence is enabled.
- Signed-in accounts are stored in SQLite. Passwords are scrypt-hashed and
  session tokens are stored as hashes; the browser receives an HTTP-only,
  SameSite-strict cookie with a seven-day lifetime.
- The backend resolves each request to an account ID or the guest owner (`None`).
  Document list, retrieval, and delete operations are filtered by that owner.
- The frontend sends an expected workspace ID on document and chat requests so
  a session change in another tab cannot silently use the previous workspace.
- Project-filtered document and artifact content requests include the project
  ID; the backend returns not-found for IDs outside that project. Account
  ownership is still required independently.
- Signed-in and guest chat archives are separate browser-local records; they
  are not synchronized to the backend or across devices.

### Settings, profile, and provider usage

The settings view loads the authenticated account, preferences, project list,
and document metadata through same-origin API calls. Signed-in AI preferences
are stored per account in the workspace SQLite database; guests continue to use
browser-local preferences. Password updates verify the current password and
invalidate other sessions.

Profiles are private by default. A public profile is served only after the
owner opts in and includes the display name, username, optional biography,
selected project names, and usage aggregates; account email, private documents,
conversations, and credentials are excluded. Project showcase membership is
validated against the authenticated owner's projects.

Groq token counts and timestamps are recorded only when the provider returns
actual usage metadata. Lifetime, daily, weekly, peak-day, current-streak, and
longest-streak values are derived from those SQLite events; missing provider
metadata is not estimated. The public view exposes aggregate usage, never
individual prompts or responses.

Archived chat management and permanent account deletion remain unimplemented
and are marked as planned in Settings. Slides, Sheets, Images, and Sites are
also visibly unsupported; Space does not present them as working file actions.

## State and persistence

| Data | Location | Lifetime and scope |
| --- | --- | --- |
| Guest conversation history | Browser `localStorage`, key `devassist_chats_v1` | Current browser; shared by guest workspace sessions in that browser. |
| Signed-in conversation history | Browser `localStorage`, key `devassist_chats_v1:<account-id>` | Current browser and account; not server-synced. |
| AI preferences | Browser `localStorage`, key `devassist_ai_settings` | Current browser; includes model, response length, temperature, memory turns, and RAG toggle. |
| Theme | Browser `localStorage`, key `devassist_theme` | Current browser. |
| Tasks | Browser `localStorage`, key `mindbridge_tasks_v1:<account-id>:<project-id-or-workspace>` | Current browser; account and project scoped. |
| Signed-in AI preferences | SQLite workspace DB, `user_preferences` | Account-scoped; guest preferences remain browser-local. |
| Profile and project showcase | SQLite workspace DB, profile tables | Private by default; public route returns only approved profile fields. |
| Provider usage events | SQLite workspace DB, `usage_events` | Actual Groq token usage and UTC timestamp per successful response. |
| Shared item grants | SQLite workspace DB, shares table | Owner-revocable, item-specific, read-only recipient access. |
| Accounts and sessions | SQLite, default `backend/data/accounts.sqlite3` | Persists across backend restarts. Override with `MINDBRIDGE_ACCOUNTS_PATH`. |
| Uploaded-document index | Backend memory by default; optional SQLite snapshot | Enable with `DEVASSIST_INDEX_PATH`; the file stores serialized TurboVec vectors and metadata. |
| Original document bytes | Backend memory by default; optional same document SQLite database | Available for PDF/TXT/Markdown preview and download; transient unless `DEVASSIST_INDEX_PATH` is set. |
| Projects and artifacts | SQLite, default `backend/data/workspace.sqlite3` | Account-owned; override with `MINDBRIDGE_WORKSPACE_PATH`. |
| Embedding model | Local Sentence Transformers cache | Downloaded/managed by the local ML runtime. |
| Generated answers | Groq API response, streamed through FastAPI | Conversation copy is persisted in browser storage. |

The TurboVec index and its metadata are process-local while the app runs.
Persistent document storage is a single SQLite snapshot; use one backend worker
per configured document database.

## HTTP and WebSocket surface

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/` | Backend status. |
| `GET` | `/health` | Health and application version. |
| `GET` | `/auth/session` | Current account or guest session. |
| `POST` | `/auth/register` | Create an account and session. |
| `POST` | `/auth/login` | Authenticate and create a session. |
| `POST` | `/auth/logout` | Revoke the current session. |
| `POST` | `/auth/password` | Verify the current password and update credentials. |
| `GET` | `/models` | Return configured default and currently available supported models. |
| `POST` | `/upload` | Extract and index a document for the current workspace. |
| `GET` | `/documents` | List documents and chunk counts for the current workspace. |
| `GET`, `PATCH` | `/documents/{document_id}` | Read metadata or rename/move an owned document. |
| `GET` | `/documents/{document_id}/content` | Retrieve original file bytes, optionally project-scoped. |
| `DELETE` | `/documents/{document_id}` | Delete one owned document. |
| `DELETE` | `/documents?confirm=true` | Clear the current workspace's documents. |
| `GET`, `POST` | `/projects` | List or create account-owned projects. |
| `PATCH`, `DELETE` | `/projects/{project_id}` | Update or delete a project and its preferences. |
| `GET`, `PATCH` | `/profile` | Read or update the authenticated private profile and showcase. |
| `GET` | `/profiles/{username}` | Read an explicitly public profile with privacy-filtered usage aggregates. |
| `GET`, `PUT` | `/settings/preferences` | Read or persist account-scoped AI preferences. |
| `GET`, `POST` | `/space/shares` | List owned shares or share a supported document/artifact. |
| `GET` | `/space/shared` | List read-only items shared with the current account. |
| `DELETE` | `/space/shares/{share_id}`, `/space/shared/{share_id}` | Revoke an owned share or remove an incoming share. |
| `GET`, `POST` | `/artifacts` | List or create code/writing artifacts. |
| `GET`, `PUT`, `PATCH`, `DELETE` | `/artifacts/{artifact_id}` | Read, version/update, rename/move, or delete an artifact. |
| `POST` | `/documents/{id}/trash`, `/artifacts/{id}/trash` | Move an owned item to Trash. |
| `POST` | `/documents/{id}/restore`, `/artifacts/{id}/restore` | Restore an owned item from Trash. |
| `POST` | `/documents/{id}/duplicate`, `/artifacts/{id}/duplicate` | Duplicate an owned document or artifact. |
| `DELETE` | `/documents/{id}/permanent`, `/artifacts/{id}/permanent` | Permanently delete a trashed item. |
| `GET` | `/artifacts/{artifact_id}/versions` | List saved artifact versions. |
| WebSocket | `/ws/chat` | Validate a chat request, retrieve optional context, and stream a response. |

`frontend/vite.config.js` proxies `/auth`, `/upload`, `/documents`, `/projects`,
`/artifacts`, `/models`, `/health`, `/profile`, `/profiles`, `/settings`,
`/space`, and `/ws` during development. Production must proxy the same paths
and support WebSocket upgrades.

## Configuration and local development

- `GROQ_API_KEY` is read from `backend/.env`; keep it out of source control.
- `GROQ_MODEL` optionally overrides the default `openai/gpt-oss-20b`.
- `MINDBRIDGE_ACCOUNTS_PATH` optionally changes the accounts database path.
- `MINDBRIDGE_WORKSPACE_PATH` optionally changes the projects/artifacts database path.
- `DEVASSIST_INDEX_PATH` enables document persistence at the configured path.
- `DEVASSIST_ALLOWED_ORIGINS` controls allowed frontend origins; development
  defaults to `http://localhost:7498` and `http://127.0.0.1:7498`.

Run FastAPI from `backend` with the existing Windows virtual environment:

```powershell
.\venv\Scripts\python.exe -m uvicorn main:app --reload --port 8085
```

Run the frontend from `frontend`:

```powershell
npm.cmd run dev
```

The account/API regression suites are documented in `README.md`. The frontend
production bundle is built with `npm.cmd run build`.
