# MQ-SRV-02 authenticated local Android workflow

The implementation
[`a4f25b3`](https://github.com/nexvary/Nexvary-mq/commit/a4f25b3dd5ce063705c981d416a93a3c00fd41e1)
is based on [draft PR #8](https://github.com/nexvary/Nexvary-mq/pull/8).
The [operator runbook](../testing/android-dashboard.md) covers the local
configuration, API, worker state, recovery and rollback.

## Independent execution

A named browser session selected the approved Nexvary fixture on the single
Android 9 AVD and started `save-count` from the React dashboard. FastAPI
checked the MQ-008 grants and sent the scoped request over the private Unix
socket. The Android service launched the isolated CLI. The worker verified
the APK, accepted text input, dismissed the keyboard, opened Review and
saved one item. It returned a failed result in 100.7 seconds. The
`one-save-counts-once` assertion expected 1 and the screen displayed 2.
The browser downloaded and opened the actual JSON result, then verified
the screenshot obtained from the API against the report's SHA-256.

A separate browser-started run was cancelled in 17.2 seconds and the
worker confirmed successful cleanup. Both reports record zero inference
requests. A worker and control-plane restart preserved the recorded
results. After restart the browser downloaded localized Arabic HTML and
Markdown exports and exercised pagination. Actual cloud infrastructure
cost was unavailable. No paid AI or new paid infrastructure was used.

- [Downloaded JSON](../testing/evidence/mq-srv-02/web-report.json)
- [Arabic HTML](../testing/evidence/mq-srv-02/web-report.ar.html)
- [Arabic Markdown](../testing/evidence/mq-srv-02/web-report.ar.md)
- [Defect screenshot](../testing/evidence/mq-srv-02/defect.png)
- [Cancelled run](../testing/evidence/mq-srv-02/web-cancel.json)
- [English light desktop](../testing/evidence/mq-srv-02/en-light-desktop-results.png)
- [Arabic dark mobile](../testing/evidence/mq-srv-02/ar-dark-mobile-results.png)

An initial web-started run encountered an unavailable UI Automator
hierarchy after keyboard input. It returned an infrastructure error and
cleaned up. The final fixture dismisses the keyboard explicitly and the
worker retries idle/root acquisition within the existing deadline.

## Verification and security

| Check | Result |
| --- | --- |
| `.venv/bin/python -m unittest discover -s backend/tests -q` | 55 passed, including new scoped access, CSRF and request size tests |
| `python3 -m unittest discover -s workers/android/tests -q` | 23 passed, including refusal to return a modified or unlisted screenshot |
| `npm --prefix frontend run build` | Type checking and production build passed |
| `MQ_CHROMIUM_PATH=/usr/bin/chromium npm --prefix frontend test` | 12 passed |
| `node frontend/tests/android-live.mjs` with the runbook environment | Real browser start, defect, image, JSON download, denial and cancellation passed |
| Same script with `MQ_ANDROID_EXISTING_RUN` after restarting API and worker | Persisted result, exact evidence digest, Arabic HTML/Markdown downloads, pagination, and eight Arabic/English, light/dark, desktop/mobile combinations passed with axe and overflow checks |

The unauthenticated browser received 401. A named credential without
grants received 403 for the report and the screenshot. A request with an
alternate project or origin received 403. Direct worker access is protected
by the socket directory and file permissions. The worker storage is scoped,
single-process and private. The local acceptance used process separation
under the Cloud task identity with a controlled fixture. Cross-UID
deployment, guest network enforcement and production identity acceptance
remain deployment work. No provider dispatch or budget control was changed.

## Remaining scope

The verified profile supports one configured scope, one AVD and a
pre-approved APK catalog. General project and application administration,
browser APK uploads, worker allocation and leases, periodic screenshots,
structured findings, visual baselines, local AI, BYOK and Ubuntu Server
Edition remain open. Android 15 was unavailable in this Cloud environment.
Next, extend MQ-SRV-02 with authorized project/application/scenario
administration before MQ-SRV-03 multi-device acceptance.
