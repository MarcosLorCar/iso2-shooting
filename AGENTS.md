# iso2-shooting — Project Agent Rules

## Architecture & Invariants
- **Zero runtime dependencies**: Python 3.10+ stdlib + Tkinter (`test_app.py`, `scripts/`) and vanilla HTML/CSS/JS (`web/`). Do not introduce third-party runtime packages or frontend build steps.
- **Parser parity**: `scripts/parser_core.py` and `web/app.js` (`parseBank`) must stay in exact parity for canonical, Aiken, numbered options (`1.`–`8.`), inline options, and Markdown heading handling. Always run the Node-backed parity tests in `tests/test_pipeline.py` after any parser change.
- **Desktop parser note**: `test_app.py` currently has its own parser and does not import `scripts/parser_core.py`. Keep that divergence in mind when editing bank formats or desktop loading.
- **Catalog lifecycle**: `catalog.json` at repo root is NOT updated in question-bank PRs — `.github/workflows/pages.yml` builds `_site/catalog.json` dynamically on push to `main`. Keep `catalog.json` out of question contribution PRs.

## Question Banks & Contributions
- Store banks under `preguntas/<YYYY-YY>/<GROUP>.txt` (UTF-8, canonical format). Follow `ADD_QUESTIONS.md` for ingestion and submission workflows.
- Never invent or commit unreviewed `E:` explanations.
- Contribution forms (`.github/ISSUE_TEMPLATE/add-questions.yml`) intentionally omit `Grupo` (auto-detected from question IDs) and `Fuente`; do not re-add them unless requested.
- When editing `.github/workflows/issue-to-pr.yml`, preserve its security boundaries: check out trusted `main`, read untrusted issue bodies from `GITHUB_EVENT_PATH` JSON (never shell-interpolate), restrict `.txt`/`.md` attachment fetches and redirects to HTTPS on `github.com` / `*.githubusercontent.com` with a 2 MiB cap, and stage only validated bank paths.

## Upstream Relationship (`DavidCOAlmagro`)
- `iso2-shooting` is adapted from `DavidCOAlmagro/simulador-tests-uni` (MIT). Upstream uses a two-repo split:
  - `DavidCOAlmagro/simulador-tests-uni`: simulator app (Tkinter + PyInstaller Windows `.exe`/`.zip` + offline PWA web app).
  - `DavidCOAlmagro/simulador-tests-catalogo`: shared multi-course ESI question catalog with `validar.py --base` and `CODEOWNERS`.
- When preparing PRs for upstream:
  - Keep pure question-bank PRs (`preguntas/**`) separate from tooling/workflow PRs.
  - Keep upstream catalog parsers (`parse_text` / `parseBank`) strictly canonical; apply Aiken/Markdown conversion only on local import or bot ingestion, tagging unverified items `Verificación: sin revisar`.
  - Verify compatibility with fork PR workflows (note upstream `validar.yml` uses `pull_request_target` + `actions/checkout@v4`, which rejects fork checkouts unless `allow-unsafe-pr-checkout: true` is set or `pull_request` is used).

## Verification
Before finishing code or question-bank changes, run:
- `python3 scripts/build_catalog.py --check`
- `python3 -m unittest discover -s tests`
- `python3 test_app.py --check` (when touching desktop or bank parsing)
