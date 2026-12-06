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
