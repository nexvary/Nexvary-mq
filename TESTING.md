# Testing

From the repository root:

```sh
uv sync --locked
uv run --locked python -m compileall -q backend
uv run --locked python -m unittest discover -s backend/tests -v
npm --prefix frontend ci
npm --prefix frontend run build
npm --prefix frontend exec -- playwright install chromium
npm --prefix frontend test
```

To use an installed Chromium, set `MQ_CHROMIUM_PATH` to its executable before
running Playwright. The Playwright suite starts a real FastAPI server on
loopback with an ephemeral operator token. It exercises same-origin runtime
and session APIs, localization parity, preferences, four pages and automated
axe WCAG A/AA checks across the combined language, theme and viewport matrix.
It also covers loading, failure and retry by interrupting one HTTP request.
Screenshots are recorded in `frontend/test-results/`.

For dependency checks, run `npm --prefix frontend audit --audit-level=moderate`.
See [testing procedures](docs/testing/procedures.md) and the [development log](DEVELOPMENT-LOG.md)
for evidence. See [Android smoke testing](docs/testing/android-smoke.md) for
MQ-003 worker checks and the single-emulator acceptance procedure.
