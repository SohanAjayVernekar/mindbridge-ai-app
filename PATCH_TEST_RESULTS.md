# MindBridge AI 3.0 patch test results

Date: 2026-12-03

The latest comparison, inline citation, and account preference routing changes were delivered without running
tests or a production build at the user's request. The results below are from
the preceding revision.

## Backend

Command (from `backend`):

```powershell
.\venv\Scripts\python.exe -m unittest -v account_regression_tests regression_tests
```

Result: **40 tests passed**, including comparison response-format guidance, selected-document fallback, and expanded output-budget checks.

Coverage includes account and project isolation, selected-document allowlists, global Top-3 retrieval, duplicate filenames, page citations, and a three-PDF comparison flow. The comparison fixture uploads three extractable PDFs with the filenames shown in the reported scenario, distinct IDs, and unique evidence, plus an unselected PDF. The exact prompt `compare` sends evidence from all selected PDFs to the model; the unselected source does not. A fallback test confirms each selected indexed document still contributes a citation if TurboVec returns no hits for that document.

The update also checks that short comparison prompts trigger section-facet expansion and comprehensive retrieval, page and chunk coordinates in model evidence, the expanded 10,000-byte reference budget, numbered comparison guidance, and a long output budget for multi-document comparisons using the standard response setting. An explicitly selected short setting remains short.

The 12-case answer-quality corpus records questions and review criteria; it is
not represented as a measured live-Groq quality score.

## Frontend

Command (from `frontend`):

```powershell
node.exe --test tests/*.test.js
```

Result: **12 tests passed**. Added coverage for attachment context reuse and
Markdown safety, tables, code actions, Mermaid, and KaTeX.

Comparison answers are guided to explain why important similarities and
differences matter, interpret table rows in plain language, and distinguish
source-backed conclusions from recommendations. Source details show filenames
and page numbers only; raw retrieved passage text is hidden in the chat UI and
is not requested in the generated answer unless the user asks for excerpts.

## Production build

Command (from `frontend`):

```powershell
npm.cmd run build
```

Result: **Passed**. Vite emitted the existing large-chunk warning (main bundle about 4.31 MB before gzip).

## Theme and navigation

The production build passed with light base theme tokens and dark theme overrides present. Dark and light theme tokens, active-only rail styling, rail focus rings, and right-side no-wrap tooltip rules were reviewed in source. A visual browser pass could not be completed because computer-use access to Chrome was not approved in this environment.

Settings has one navigation destination in the rail; the chat model label is informational and no longer opens a second Settings route.


