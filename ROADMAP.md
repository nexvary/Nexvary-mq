# Roadmap

| Stage | Scope | Exit evidence |
| --- | --- | --- |
| 0 | Repository discovery, source and license audit, governance, shared ledger | Pinned source review, baseline checks and reviewable branch |
| 1 | API and web foundations, configuration, CI, initial security controls, UI localization and licensed assets | Reproducible checks, health contract, bilingual browser evidence, security baseline |
| 2 | Android tooling, install, screenshots, functional actions, crash evidence and replay | Authorized APK on one emulator, retained redacted evidence and repeatable replay |
| 3 | Dashboard, device grid, real activity, theme switching, About tabs, help and settings | Real English and Arabic browser captures across supported themes and viewport sizes |
| 4 | Provider adapters, vision, model routing, usage reconciliation and budgets | Provider contract tests and verified budget enforcement including fallback |
| 5 | Visual, performance, accessibility, localization, deduplication and exports | Known-defect fixtures, reproducible findings and redacted exports |
| 6 | iOS and web workers, compatible builds and cross-platform reporting | macOS simulator run and Playwright run using authorized fixtures |
| 7 | Parallel allocation, scheduling, RBAC, GitHub integration and extensions | Isolation, retry and load tests, scaling measurements under approved limits |
| 8 | Production hardening and release | Security audit, complete regression evidence, verified deploy and recovery, owner release approval |

## Server Edition acceptance milestones

The owner-approved requirements in [AGENTS.md](AGENTS.md) set the target.
Deliver deterministic worker and dashboard integration and scoped gateway
authorization before enabling provider egress. Verify MQ-MODE-01 on a single
Android AVD with a known-defect fixture, then wire MQ-SRV-02 to authenticated
device and session results. Add MQ-SRV-03 monitoring and structured findings
after the core workflow. Validate local adapters and BYOK separately, then
exercise the server installation and recovery profile.

| Requirement | Acceptance checkpoints |
| --- | --- |
| MQ-MODE-01 | Android and web fixtures complete with AI disabled and zero inference calls. Verify iOS on an authorized macOS worker. |
| MQ-MODE-02 | Verify Ollama and LM Studio independently for capability discovery, bounded inference, cancellation and offline failure. |
| MQ-MODE-03 | Verify OpenAI, Gemini, Anthropic and DeepSeek independently for scoped BYOK, tariffs, metering, denial and authorized requests. |
| MQ-MODE-04 | Persist an explicit authorized mode per scope and report the actual provider and model. Verify default mode, revocation and no silent fallback. |
| MQ-MODE-05 | Use known-defect fixtures to verify typed suggestions and preserve deterministic assertions as the evidence authority. |
| MQ-SRV-01 | Reproduce pinned Ubuntu 24.04 installation, secure bootstrap, readiness and firewall preflight. |
| MQ-SRV-02 | Verify bilingual operational views against actual projects, grants, workloads and reports. |
| MQ-SRV-03 | Verify authenticated worker registration, allocation, lease expiry, cancellation and artifact isolation. |
| MQ-SRV-04 | Exercise an approved, integrity-checked upgrade and recovery on a disposable server. |
| MQ-SRV-05 | Measure resource limits and alerts. Restore application data, secret references and budget records with egress fenced. |
| MQ-SRV-06 | Publish scoped security, accessibility, functional, load and recovery evidence with measured hardware requirements. |
