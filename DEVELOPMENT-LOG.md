# Development log

## 2026-12-06 — MQ-001

- Verified Nexvary repository identity, write access, absent remote refs, and no open issues or PRs.
- Reviewed upstream revision `e21de04d4cc66a8e936309dc2a034dab7c5d4d75`, MIT license and notice, workflow, worker scripts and reuse candidates.
- Upstream `python3 -m unittest discover -s tests` ran 288 cases with 5 loopback permission errors and 3 skips in the ordinary sandbox. The approved loopback-capable rerun finished with 285 passes and 3 skips. Test output includes a mocked provider cost. No paid requests or runners were started.
- Validated the required documentation inventory, relative Markdown links and Git whitespace. Device and platform security acceptance remain future work.
- Pushed the governance branch at `c8491888fe4588369ca539f62f77e1c555ed9323`. GitHub selected it as the initial default branch.

## 2026-12-06 — MQ-002

- Opened the Stage 1 API foundation branch from the published governance baseline.
- Added the locked Python service, its liveness and OpenAPI contract tests, and a backend workflow.
- Locked install, Python compilation, both ASGI tests and a real Uvicorn loopback liveness check passed. Browser, device and production security checks remain pending.
- Published `4d91ba6c41bcb6af1f1f49020e90a204dcd08f6c` and opened [draft PR #1](https://github.com/nexvary/Nexvary-mq/pull/1) against the governance baseline. Limited subsequent CI to pull requests to avoid duplicate runs for published PR branches.
- Audited the 13 locked runtime distributions with pip-audit and the PyPI advisory service. No known vulnerabilities were reported. Development tooling, infrastructure and application security controls are outside that check.
- With owner approval, initialized `main` at the Stage 0 commit and verified draft PR #1 targets `main`. The repository settings API rejected the default-branch update with HTTP 403, Resource not accessible by integration. GitHub still lists the original governance branch as default.
- [Backend CI passed](https://github.com/nexvary/Nexvary-mq/actions/runs/47610789323) at `8b607c1`. Updated the two pinned actions to their verified Node 24 revisions after the runner reported a Node 20 deprecation.

### MQ-002 web and security verification

- Added React and TypeScript Dashboard, Settings, About Developer and About System on the existing API origin. Preferences persist in the browser, and the dashboard renders actual API and configuration status.
- Added a bounded single-operator session with secure HTTPS cookies, origin checks, expiry, revocation, login throttling and protected runtime metadata. Preserved the upstream audit and left device work under MQ-003.
- Locked installation, TypeScript checking, production build and all eight backend tests passed. Chromium passed 12 tests, including four pages across eight locale, theme and viewport combinations, with no axe WCAG A/AA findings in the scanned views. Captured 11 screenshots. The dependency scans reported no known vulnerabilities.
- Fluent headless SVG components use the upstream CSS file and pass the existing Content Security Policy. Vite reports that the package's React Server Component directives are discarded in the client-only bundle.
