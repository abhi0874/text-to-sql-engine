# UI-R1 redesign and acceptance

The dashboard uses the reference’s charcoal frame, inset light workspace, four-card KPI row, paired charts and compact evidence lists. The accuracy bars compare measured configurations. The ring shows the share of schema tokens removed in the separate retrieval study. Both charts use published evidence. [Design reference](https://in.pinterest.com/pin/1123366700839424622/) · [Benchmark results](EVALUATION.md)

## Navigating the workspace

| Section | Main action |
| --- | --- |
| Overview | Compare Qwen accuracy and latency, inspect context reduction, or open a recording. |
| Query Workbench | Replay a saved business question and inspect result rows, numbered SQL, schema context and provenance. On Pages, explicitly select Restricted Live AI to open the separate composer. Its successful response includes structured results, validation and an optional JSON disclosure. |
| Schema Explorer | Search the 67 synthetic tables and their columns, expand types and inspect primary keys and FK targets. A regression compares every published field against an isolated local fixture. |
| Security | Review measured outcomes, follow the validation and execution boundaries, and open the recorded rejection. |
| Evaluation | Compare mean accuracy, complex accuracy, median and p95 latency. Inspect the negative pruning and retry findings and the scope of the Gemini smoke test. |
| Documentation | Compare local and hosted capabilities and follow architecture, reproduction, deployment and hosted CI evidence. |

## Design and interaction

CSS custom properties define the shell, paper, cards, text, borders and semantic states. The base shell is `#171817`, the workspace is `#f7f7f4`, and chart accents use orange and gold. System typography, local vector icons and native controls keep playback self-contained. The default light workspace contrasts with persistent dark navigation. The dark workspace has independent text, chart and table colors. An external script applies the saved theme before styles load. Only the theme preference enters browser storage.

A mobile navigation disclosure replaces the rail below 1,001 px. Narrow screens use labeled horizontal chart bars and stacked panels. SQL and wide result tables scroll inside their own regions. Keyboard support includes a skip link, section heading focus, Escape to close navigation, and arrow/Home/End controls on recording tabs. Live progress reports an outstanding request; recorded stages describe the original evidence. Reduced-motion preferences disable transitions and entry animation.

The local demo and Pages use the same dashboard, rendering code, schema snapshot and styles. A small transport reads allow-listed local recording routes or the embedded static bundle. The export validates the recording bundle before packaging and limits output to the intended files. Only Pages adds the optional live composer. Its submission uses the existing private access code, consent, Turnstile challenge and API contract. SQL, cell values and errors are rendered as text. The backend policy and infrastructure are outside this change.

## Review evidence

| Review | Captures |
| --- | --- |
| Desktop baseline and redesign | [Before](media/ui-r1/before-desktop.png) · [Light overview](media/ui-r1/overview-light.png) · [Dark overview](media/ui-r1/overview-dark.png) |
| Query Workbench | [Light](media/ui-r1/workbench-light.png) · [Dark](media/ui-r1/workbench-dark.png) · [SQL inspection](media/ui-r1/sql-light.png) |
| Dedicated views | [Schema](media/ui-r1/schema.png) · [Security](media/ui-r1/security.png) · [Evaluation](media/ui-r1/evaluation.png) |
| Mobile | [Overview](media/ui-r1/mobile-overview-light.png) · [Workbench](media/ui-r1/mobile-workbench-dark.png) |

Direct comparison of the first browser capture with the reference led to single-line desktop navigation, a more compact brand lockup, clearer context-chart labels and a paired chart/table layout for evaluation. At narrow widths the chart now uses legible native bars, and the header accommodates long section names at 320 px.

Chromium exercised all six sections in both themes at 1920, 1440, 1280, 1024, 768, 390 and 320 px. Checks cover page overflow, recording identities, SQL copy, table rows, rejection details, keyboard tabs, schema search, navigation, theme persistence and blocked external traffic. The configured fixture intercepted every external request locally and exercised loading, structured success, rejection and credential clearing. The local FastAPI demo separately passed recording selection, direct session links and catalog navigation. WebKit also passed navigation, recording playback and theme persistence at 1440, 390 and 320 px. Desktop axe checks reported zero WCAG A/AA rule violations across all six sections in both themes.

The offline Python suite passed 1,030 tests with zero failures, zero skips, one opt-in live deselection and 94.20% coverage. The new test verifies the public schema projection and shared asset bytes. The two existing Node DOM tests passed. Dependency locks, lint, format, strict typing and pre-commit passed. The deterministic gate blocked 104 of 104 attack cases and accepted 48 of 48 supported-valid queries, with zero unexpected accepts, misclassifications or false rejects.

## Preview and publication

To start an independent recorded preview, run these commands from the repository root:

```sh
uv sync --locked --all-groups
uv run python scripts/export_static.py
python3 -m http.server 8191 --bind 127.0.0.1 --directory dist/pages
```

That command serves the recorded bundle at `http://127.0.0.1:8191/`. The local application demo is available at `http://127.0.0.1:8000/demo` after running `make demo`. The optional browser regression lives in `tests/demo/workspace.browser.cjs` and accepts `UI_PREVIEW`, `UI_SCREENSHOTS` and `UI_LIVE_FIXTURE`. It requires a locally installed Playwright Chromium runtime. Its live fixture accepts only the test configuration checked by the script.

The default `dist/pages` is recorded-only. The reviewed `dist/pages-restricted` release candidate uses the existing public site key and backend origin from the deployed static configuration. Only `config.js` and `_headers` differ between those bundles. For a release to the existing Pages project, build the restricted static bundle from the approved main commit after hosted CI succeeds. Preserve the documented recorded-only rollback. [Deployment and rollback](FREE_ONLINE_DEPLOYMENT.md)
