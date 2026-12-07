# Feature matrix

| Capability | State | Evidence or acceptance gate |
| --- | --- | --- |
| Stage 0 governance and upstream audit | Verified | Documentation check and offline reference baseline |
| API liveness and OpenAPI contract | Verified | Python integration tests and real HTTP browser checks |
| Responsive dashboard, settings and About pages | Implemented in MQ-002 | Real Chromium desktop and mobile tests |
| Arabic RTL, English LTR and persistent light/dark/system themes | Implemented in MQ-002 | Locale parity, browser preference and accessibility checks |
| Single-operator access baseline | Implemented in MQ-002 | Validated configuration, origin checks, throttling, expiry and revocation tests |
| Android APK install and launch smoke, screenshot and startup crash evidence | Verified on one AVD | [Android 9 report](docs/testing/evidence/mq-003/report.json) and [screenshot](docs/testing/evidence/mq-003/screen.png) |
| AAB, device allocation, extended Android functional, upgrade and crash tests | Planned | Authorized app and device acceptance for each capability |
| Device metrics, live monitoring and reports | Planned | Real runner data and accepted evidence |
| Model routing, accounting, inference and replay | Planned | Provider contracts, accounting and real replay |
| Visual, localization, accessibility, performance, stability and regression testing for target apps | Planned | Real fixtures and artifacts |
| iOS, web and compatibility testing for target apps | Planned | Real simulator and browser sessions |
| Permissions, defensive controls, network failure and API integration testing for target apps | Planned | Authorized fixtures and scoped acceptance tests |
| MQ-008 scoped gateway authorization | Verified with loopback fixture | [Authorization and revocation evidence](docs/handover/2026-12-07-mq-008.md) |

## Owner-approved Server Edition targets

| Requirement | State | Acceptance checkpoints |
| --- | --- | --- |
| MQ-MODE-01 | Android 9 CLI slice verified | [Real assertion, defect, replay, cancellation and timeout evidence](docs/handover/2026-12-07-mq-mode-01-android.md). Web execution remains planned. |
| MQ-MODE-02 | Planned | Real Ollama and LM Studio requests, capability checks and failure isolation. |
| MQ-MODE-03 | Planned | Scoped BYOK, verified pricing and authorized adapter evidence for each provider. |
| MQ-MODE-04 | Planned | Deterministic default, explicit mode selection, reports and no silent fallback. |
| MQ-MODE-05 | Planned | Typed assistive suggestions and independent deterministic evidence. |
| MQ-SRV-01 | Planned | Idempotent Ubuntu install with secure bootstrap and preflight. |
| MQ-SRV-02 | Local single-worker slice verified | [Browser start, cancellation, evidence, exports and bilingual acceptance](docs/handover/2026-12-07-mq-srv-02-android.md). Broader administration remains planned. |
| MQ-SRV-03 | Planned | Authenticated isolated workers with bounded leases and cancellation. |
| MQ-SRV-04 | Planned | Approved versioned upgrade and verified recovery. |
| MQ-SRV-05 | Planned | Resource limits, audit and backup with verified restore. |
| MQ-SRV-06 | Planned | Release acceptance across security, usability, load and recovery. |
