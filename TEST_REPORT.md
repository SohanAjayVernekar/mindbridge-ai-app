# MindBridge AI 3.0 test report

## Delivered

- Added owner-scoped Space operations for supported documents and artifacts:
  search, categories, list/grid views, project organization, templates, sharing,
  downloads, duplication, Trash, restore, and permanent deletion.
- Added searchable settings categories, persistent account AI preferences,
  password changes that verify the current password, and account data export.
- Added private-by-default profiles, opt-in public profiles, project showcases,
  and usage statistics derived from actual Groq token metadata and timestamps.
- Added additive SQLite migrations for profiles, preferences, usage, sharing,
  and trash. Updated Vite and Nginx API proxies for the new routes.
- Kept existing chat, RAG, accounts, themes, and document storage behavior.
  Unsupported file categories and unfinished settings are identified rather
  than presented as working features.

## Relevant changed files

- Backend: `backend/accounts.py`, `backend/main.py`,
  `backend/workspace_store.py`, `backend/chat.py`, `backend/rag.py`,
  `backend/account_regression_tests.py`, `backend/regression_tests.py`
- Frontend: `frontend/src/App.vue`, `frontend/src/AccessShell.vue`,
  `frontend/src/aiPreferences.js`, `frontend/src/assets/workspace.css`,
  `frontend/src/assets/access.css`, `frontend/src/components/WorkspacePanel.vue`,
  `frontend/src/components/CodeEditor.vue`,
  `frontend/src/components/SpaceView.vue`,
  `frontend/src/components/SettingsView.vue`,
  `frontend/src/components/ProfileView.vue`, `frontend/vite.config.js`
- Deployment and documentation: `nginx/default.conf`, `README.md`,
  `ARCHITECTURE.md`, `TEST_REPORT.md`

## Automated validation

| Check | Result |
| --- | --- |
| Backend regressions: `.\venv\Scripts\python.exe -m unittest -v account_regression_tests regression_tests` from `backend` | **Passed: 37 tests** |
| Frontend regressions: `node.exe --test tests/*.test.js` from `frontend` | **Passed: 12 tests** |
| Production build: `npm.cmd run build` from `frontend` | **Passed** |

Backend coverage includes three-document comparisons, duplicate filenames,
missing evidence, account isolation, profiles and public-field privacy,
additive migrations, persisted provider usage, password verification and
session revocation, project ownership, sharing, and Trash/restore behavior.

The production build succeeds with existing large-bundle warnings; the main
JavaScript bundle is approximately 4.3 MB before gzip.

## Isolated browser smoke test

Used a temporary FastAPI database and a separate Vite port. Registered a
throwaway account, loaded the Settings and Profile views through the API proxy,
created a Space, created a Technical Report template, and confirmed a 390 px
viewport has no horizontal page overflow. The Space routes initially fell back
to the Vue entry page; adding the missing Vite and Nginx proxy paths fixed the
issue, after which the flows succeeded.

The smoke backend used a dummy Groq key to avoid external provider calls. Model
discovery therefore returned an expected unavailable response, which Settings
handles without blocking other categories. Automated backend tests mock
provider responses and verify usage metadata handling; no live Groq request was
made.

## Remaining limitations

- Archived-chat management and permanent account deletion remain planned and
  are not exposed as functional controls.
- Slides, Sheets, Images, and Sites are explicitly unsupported.
- Tasks remain browser-local, and original uploaded bytes remain transient
  unless document persistence is configured.
- No live Groq response or real PDF rendering was exercised in this smoke test;
  scanned-document OCR is not implemented.

## 2026-12-03 patch verification

- Updated the system prompt for natural greetings, direct technical answers,
  technical document analysis, independently attributed comparisons, and
  varied redirection for unrelated requests. Removed the frontend check for
  the old fixed DevAssist refusal sentence.
- The navigation rail now keeps Downloads and Settings at the bottom, with the
  active account avatar serving as the Profile destination. Removed redundant
  Settings links from the sidebar menu, Tools cards, Space header, and model
  status pill; removed the duplicate Chat/Space header tabs and old sidebar
  brand control. The model pill remains informational. Tooltips stay to the
  right of the rail, focus rings are explicit, and inactive hover styling is
  distinct from the active destination.
- Backend comparison regression uploaded three extractable PDF fixtures named
  `same.pdf`, each with a unique ID and page evidence, plus an unselected PDF.
  All selected IDs appeared in the grouped model references and source metadata;
  the unselected file did not. The existing tests still verify ordinary global
  Top-3 retrieval and account/project isolation.
- Backend regressions: **37 passed**. Frontend regressions: **12 passed**.
  Production build: **passed** with the existing large-chunk warning.
- Light base theme tokens and dark theme overrides were checked in the shared
  theme CSS. A visual browser pass could not be completed because computer-use
  access to Chrome was not approved in this environment.

## Chat response intelligence update

- The chat carries the last selected document IDs into follow-up turns; a new
  attachment set replaces that selection. Older chats without document IDs
  continue using global retrieval.
- Ordinary questions retain global Top-3 retrieval. Complex questions use up to
  six results; comprehensive document requests use up to twelve per document
  and expand the search across purpose/scope, organization, methods, findings,
  and limitations. References sent to Groq preserve filename, document ID, page,
  and chunk range within a fair 10,000-byte context budget.
- Added `backend/answer_quality_cases.json` with 12 representative scenarios
  and renderer tests for readable Markdown, safe HTML, tables, code actions,
  Mermaid, and KaTeX. Tests preserve explicit model choice during complex
  requests.
- Backend regressions: **37 passed**. Frontend regressions: **12 passed**.
  Production build results are recorded in `PATCH_TEST_RESULTS.md`.
