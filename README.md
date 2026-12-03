# MindBridge AI 3.0

MindBridge AI is a programming assistant built with Vue 3, FastAPI, and Groq. It
streams answers over WebSocket and uses a local embedding model and TurboVec to
retrieve relevant excerpts from uploaded documents.

MindBridge AI is the browser-facing name of DevAssist.

## Comparing documents

Attach the files to a chat and send “compare it”. Standard and Detailed request a
report that explains each document, compares technical details and features in
tables, and interprets the important differences. Short requests a concise answer.
For technical architecture comparisons the answer can show the components of each
system side by side. Open an inline citation to read the supporting page.

With conversation memory enabled, “go deeper” continues the comparison using
the selected files. An explicit attachment selection takes precedence over the
filename filter for general library searches. Newly uploaded PDFs are indexed
by page. Previously indexed files retain their saved location metadata.

## Run locally on Windows

Use the existing `backend\venv` and `backend\.env`. The backend reads
`GROQ_API_KEY` and uses `openai/gpt-oss-20b` by default; `GROQ_MODEL` can override
the default. Keep the key in `backend\.env`.

In one PowerShell window:

```powershell
cd C:\path\to\DevAssist\backend
.\venv\Scripts\python.exe -m uvicorn main:app --reload --port 8085
```

If the existing environment needs its dependencies restored:

```powershell
.\venv\Scripts\python.exe -m pip install "fastapi>=0.115" "uvicorn[standard]" "groq>=1.7,<2" python-dotenv "sentence-transformers>=6.3,<7" turbovec pypdf python-multipart
```

In a separate PowerShell window, with Node.js 22.18+ in the 22.x line or
24.12+:

```powershell
cd C:\path\to\DevAssist\frontend
npm.cmd ci
npm.cmd run dev
```

For a temporary Cloudflare Quick Tunnel, set `CLOUDFLARE_HOST` to its hostname
before starting the frontend and add its `https://` origin to
`DEVASSIST_ALLOWED_ORIGINS` before starting the backend. Quick Tunnel URLs
change when recreated; keep both app servers and the tunnel running while
sharing the preview. The frontend proxies API and WebSocket requests to
`DEVASSIST_BACKEND_URL`, which defaults to `http://127.0.0.1:8085`; set it if
the backend uses another port.

For a local Vite development override, set `DEVASSIST_BACKEND_URL` in
`frontend/.env.development.local`. Use the same port for Uvicorn. For example,
if that file selects `http://127.0.0.1:8087`, start Uvicorn with `--port 8087`.
An explicit environment variable takes precedence, so separate previews can use
different backends. The workspace needs the MindBridge 3.0 backend for account
preferences and projects.

### Nginx reverse proxy

Build the frontend with `npm.cmd run build`, then serve the contents of
`frontend\dist` from `/usr/share/nginx/html` and install
`nginx/default.conf` as the Nginx site configuration. The config serves the
single-page app, proxies API requests and WebSockets to FastAPI on
`127.0.0.1:8085`, and forwards the HTTPS scheme from an upstream proxy when
provided. For public access, terminate TLS at Nginx or an upstream proxy.

On Windows with Docker Desktop, `nginx/cloudflare-compose.yml` runs Nginx on
`127.0.0.1:8080`; `nginx/cloudflare.conf` serves the built frontend and proxies
the API and WebSocket requests to the backend on the same origin. Start the
backend in one PowerShell window:

```powershell
cd C:\path\to\DevAssist-2.0\backend
.\venv\Scripts\python.exe -m uvicorn main:app --host 0.0.0.0 --port 8085
```

Build and start Nginx from the project root:

```powershell
cd C:\path\to\DevAssist-2.0
cd frontend
npm.cmd run build
cd ..
docker compose -f nginx\cloudflare-compose.yml up -d
```

Then start a temporary Cloudflare Quick Tunnel in another window:

```powershell
cloudflared tunnel --url http://127.0.0.1:8080
```

Open the `https://*.trycloudflare.com` URL printed by `cloudflared`. Keep the
backend, Nginx container, and tunnel running; the temporary URL changes when
the tunnel is recreated. Anyone with the URL can reach the app, including its
guest workspace, so share it only with trusted users. Stop the tunnel with
Ctrl+C and stop Nginx with
`docker compose -f nginx\cloudflare-compose.yml down`.

Open the [cover page](http://localhost:7498), [workspace](http://localhost:7498/workspace),
or [Swagger UI](http://127.0.0.1:8085/docs). Sign in at `/login`, create an
account at `/register`, or choose **Continue as guest** on the cover page.
Run `npm.cmd run build` from `frontend` to compile the production bundle. A
production host must serve the Vue entry page for `/`, `/login`, `/register`,
and `/workspace`, proxy `/auth`, `/upload`, `/documents`, `/projects`,
`/artifacts`, `/models`, `/health`, `/profile`, `/profiles`, `/settings`,
`/space`, and `/ws` to FastAPI on the same origin, and support WebSocket
upgrades for `/ws`. Serve over HTTPS outside trusted
localhost development.
Set `DEVASSIST_ALLOWED_ORIGINS` to a comma-separated list of permitted frontend
origins if you serve the UI at an address other than `http://localhost:7498` or
`http://127.0.0.1:7498`. The app is intended for trusted local use.

### Accounts and guest access

- Local accounts and hashed sessions are stored in `backend/data/accounts.sqlite3`.
  Set `MINDBRIDGE_ACCOUNTS_PATH` to use a different database. Passwords are
  hashed with scrypt, and the session cookie is HTTP-only. Local accounts do
  not require an email delivery or payment service.
- The guest workspace still reads the original `devassist_chats_v1` browser
  history and guest uploads. Signed-in chat history is stored separately per
  account in the current browser. It does not sync across browsers or devices.
- Signed-in document uploads, lists, deletes, and RAG retrieval are private to
  that account. Guests see the guest library shared by visitors to the same
  backend process. The persistence setting below applies to both libraries.

## Use MindBridge AI

- MindBridge AI responds naturally to greetings, then focuses on programming,
  software engineering, AI, and technical document analysis. It compares selected
  documents independently and cites page locations when available.
- Search the sidebar by conversation title, question, or answer. Open a chat
  and use **Export** to download it as Markdown, JSON, or plain text.
- Drop files anywhere in the app or choose **Upload Document**. You can select
  multiple PDFs, UTF-8 text files, or Markdown files, each under 5 MiB. PDF
  uploads require extractable text. The first upload may download the local
  embedding model if it is not cached.
- The document sidebar reads from the backend. Delete a specific upload by
  its row, or clear the library using its header's trash button. Identical
  filenames are allowed and are tracked by distinct IDs.
- Conversations stay in the browser. Editing a message creates a branch and
  keeps the original conversation.
  Regenerating keeps previous answers; the arrow buttons switch versions.
  An interrupted response retains the partial text saved during streaming.
- Use **AI settings** to choose a text model verified against the Groq API,
  adjust response length or supported temperature, set the number of memory
  turns, switch RAG on or off, and optionally restrict retrieval to a filename.
  Duplicate filenames are searched together. When available, answers show
  retrieved excerpts and token usage. AI settings and theme preferences are
  stored in the current browser.
- Attach PDF, TXT, or Markdown files in the composer. Uploading, indexing,
  ready, and failed states are shown; successfully indexed attachment cards
  remain with sent messages and their document IDs scope retrieval.
- Follow-up questions retain the chat's selected document IDs until another
  document set is attached. Ordinary questions use global Top-3 retrieval;
  comparisons retrieve independently per selected document, and comprehensive
  reviews search additional purpose, methods, findings, and limitations facets.
  Evidence carries page and chunk locations into the model context. Use
  **Stop using them** in the composer to clear inherited document context.
- Code fences support copying, full-screen display, and file downloads.
  Markdown supports KaTeX math. Use **Render diagram** on a Mermaid fence
  to preview it as an image; diagram configuration directives are disabled.
- Embeddings are generated locally. Relevant excerpts and recent chat turns
  are sent to Groq to generate a response.

## Workspace features

- The 50 px navigation rail switches between Home, Files, Tasks, Knowledge
  Library, Tools, Downloads, Settings, and Profile. Its adjacent sidebar can be
  collapsed independently and retains chat history, project controls, and
  account actions.
- The chat and document workspace are resizable on desktop. The right panel
  keeps multiple document tabs and previews PDF pages through PDF.js, including
  page navigation, zoom, search, selectable text, download, and fullscreen.
  TXT files are shown as plain text and Markdown files use the existing safe
  Markdown renderer. Attachments and retrieved citations open the matching
  document ID and cited page.
- Create, rename, and delete account-owned projects. Project uploads, chat
  retrieval, and saved artifacts follow the selected project; project AI
  preferences can override response length and document retrieval. Deleting a
  project unassigns its documents rather than deleting them.
- Code and writing artifacts are editable in the right panel. Monaco provides
  syntax highlighting for code; artifacts can be saved, downloaded, copied,
  revised with selected text, and restored from prior versions. Generated code
  is never executed by the application.
- Tasks are stored in browser local storage, scoped by account and selected
  project. Downloads lists original uploaded files and saved artifacts.

Original uploaded bytes remain transient by default. When
`DEVASSIST_INDEX_PATH` is configured, the original bytes are stored in the
same optional SQLite document database as the TurboVec index. Project and
artifact records use `MINDBRIDGE_WORKSPACE_PATH`, defaulting to
`backend\data\workspace.sqlite3`.

### Space, settings, and profile

- **Space** includes All, Your items, Shared with you, Spaces, Recents, and
  Trash views; searchable document/artifact lists; grid/list layouts; and
  programming-oriented writing templates. Existing PDFs, text, Markdown, code,
  and writing artifacts can be opened in the workspace. Slides, Sheets, Images,
  and Sites are shown as unsupported rather than offered as non-working actions.
- Upload and artifact bytes remain in the document index or workspace database
  according to their existing persistence settings. Space can rename, move,
  duplicate, download, trash, restore, and permanently delete supported items.
  Sharing is username-based and read-only; access is account-scoped and can be
  revoked by the owner.
- **Settings** provides searchable categories for account, general preferences,
  appearance, AI models, personalization, memory, usage, security, shortcuts,
  archived chats, device storage, data controls, RAG, and developer status.
  Account preferences persist in SQLite for signed-in accounts and in browser
  storage for guests. Password changes require the current password and revoke
  other active sessions.
- Archived chat management and permanent account deletion are not implemented;
  those settings are identified as planned. Account deletion is not exposed.
- **Profile** is private by default. Users may opt into a public profile and
  choose project names to showcase. Public profiles expose only the display
  name, username, optional biography, selected project names, and actual
  provider usage totals; they never expose email, documents, chat history, or
  credentials.
- Lifetime, daily, weekly, peak-day, and streak statistics are calculated from
  actual Groq token usage metadata persisted with timestamps in SQLite. Calls
  without provider usage metadata are not estimated or counted.

### Optional document persistence

By default, documents are stored in memory. Browser refreshes retain them,
and backend restarts clear them. Original file bytes and vector metadata are
transient unless persistence is enabled. To
retain uploaded documents across restarts, add this setting to your existing
`backend\.env` or set it in the backend PowerShell environment before startup:

```dotenv
DEVASSIST_INDEX_PATH=data/documents.sqlite3
```

The path is relative to `backend` unless you provide an absolute path. The
backend creates the directory when saving the library. TurboVec vectors,
document IDs, extracted text, and original file bytes are saved together in a
local SQLite transaction. Keep the database in a trusted location with
appropriate access permissions. Use one backend worker per database. Re-upload
any documents previously held only in memory after switching on persistence.

## API

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/` | Backend status |
| GET | `/health` | Application health and version |
| GET | `/auth/session` | Current account or guest state |
| POST | `/auth/register`, `/auth/login`, `/auth/logout` | Create, sign in to, or sign out of a local account |
| POST | `/auth/password` | Change password after verifying the current password |
| POST | `/upload` | Multipart upload with a `file` field; returns `document_id`, `filename`, and `chunks_processed` |
| GET | `/documents` | List documents with document and chunk counts |
| GET, PATCH | `/documents/{document_id}` | Get metadata or rename/move an owned document |
| GET | `/documents/{document_id}/content` | Retrieve original file bytes; supports `download=true` and project scope |
| DELETE | `/documents/{document_id}` | Remove one upload and return the remaining library |
| DELETE | `/documents?confirm=true` | Clear the library and return empty counts |
| GET, POST | `/projects` | List or create account-owned projects |
| PATCH, DELETE | `/projects/{project_id}` | Rename, update preferences, or delete an owned project |
| GET, PATCH | `/profile` | Read or update the signed-in user's private profile and showcase |
| GET | `/profiles/{username}` | Read an explicitly public profile |
| GET, PUT | `/settings/preferences` | Read or persist account-level AI preferences |
| GET, POST | `/space/shares` | List owned shares or share a supported item |
| GET | `/space/shared` | List incoming shared items |
| DELETE | `/space/shares/{share_id}`, `/space/shared/{share_id}` | Revoke an owned share or remove an incoming share |
| GET, POST | `/artifacts` | List or create account-owned code and writing artifacts |
| GET, PUT, PATCH, DELETE | `/artifacts/{artifact_id}` | Read, update/version, rename/move, or delete an owned artifact |
| GET | `/artifacts/{artifact_id}/versions` | List prior artifact versions |
| POST | `/documents/{document_id}/trash`, `/artifacts/{artifact_id}/trash` | Move supported items to Trash |
| POST | `/documents/{document_id}/restore`, `/artifacts/{artifact_id}/restore` | Restore items from Trash |
| POST | `/documents/{document_id}/duplicate`, `/artifacts/{artifact_id}/duplicate` | Duplicate an owned document or artifact |
| DELETE | `/documents/{document_id}/permanent`, `/artifacts/{artifact_id}/permanent` | Permanently delete a trashed item |
| GET | `/models` | Verified Groq text models and their editable settings |
| WebSocket | `/ws/chat` | Send `{ "message": "...", "history": [], "project_id": "..." }` and receive `streaming`, `metadata`, `done`, or `error` frames |

For optional response information, send `options` with `metadata: true`.
This opts into additional `metadata` frames. Other supported options are
`model`, `response_length` (`short`, `standard`, or `long`), `temperature`
(`0` to `1` on supported models), `memory_turns` (`0` to `8`), `rag`
(`true` or `false`), and `filename_filter` (an exact filename). Omit
`filename_filter` or set it to `null` to search all documents in the workspace.
Rate limits use the PDF's fixed 10-second retry message by default. Set
`provider_retry_after` to `true` to opt in to Groq's `Retry-After` delay.

Run the backend regression suite from the project root with
`python -m unittest discover -s backend -p '*regression_tests.py' -v`. From
`backend`, the equivalent command is
`.\venv\Scripts\python.exe -m unittest -v account_regression_tests regression_tests`.

## Regression audit

See the [architecture guide](ARCHITECTURE.md) for system boundaries and data flows.
The [feature tracker](FEATURE_TRACKER.md), [original SRS comparison](SRS_COMPLIANCE.md),
and [regression checklist](REGRESSION_CHECKLIST.md) cover audit results and commands.
