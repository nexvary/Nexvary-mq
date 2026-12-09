# MQ-SRV-02 scoped browser APK intake

[Draft PR #11](https://github.com/nexvary/Nexvary-mq/pull/11) is stacked on
[PR #10 at b8dd93a](https://github.com/nexvary/Nexvary-mq/commit/b8dd93aa032b38bf042ec68ee66daa7b36928a49).
See the [implementation](https://github.com/nexvary/Nexvary-mq/commit/a7a54e5bb5a6194874a90baaa807609ee0f64bf1),
[CI](https://github.com/nexvary/Nexvary-mq/pull/11/checks) and
[operator runbook](../testing/android-dashboard.md#stage-an-apk-from-the-dashboard).

The browser uploads raw bytes under the existing project membership, QA
session grant and same-origin checks. The API performs a second scope check
before it publishes a private digest-addressed candidate. It enforces a
128 MiB byte limit even without Content-Length, a 90-second deadline, one
active upload per inbox and four pending candidates. Repeating the same
bytes returns the same receipt. The inbox is separate from the worker's
approved catalog. Only a worker owner can review the signer and import the
candidate with an independently approved digest. The API does not extract
ZIP entries or dispatch work during staging.

## Verified browser intake and signed fixture

The Nexvary fixture was built using Android build tools 35.0.0 and a
disposable signing key, with Eclipse ECJ 3.41.0 used for Java compilation
on the available Java 21 runtime. The fixture build and
`apksigner verify --print-certs` passed.
The signed APK was 12,715 bytes and had SHA-256
`a30ab6dfd8e6449ccab454c326cb9822c58e00fb26b2649bc1313ddad737b8f5`.
The existing catalog CLI accepted it with the real SDK `aapt` and
matched version code 2 and scenario `review`.

In actual Chromium against local FastAPI, the named tester signed in and
staged the signed APK from the Dashboard. The browser's receipt matched
the independently computed SHA-256 and the private persisted copy was
byte-identical. Anonymous access returned 401. An authenticated user with
no grants and an alternate session each received 403. The worker owner
verified the staged copy's signature and imported it into a separate
approved catalog release. The input and resulting APK copies matched.

## Authorized emulator rehearsal

The authorized disposable `mq-scenario` AVD ran Android 9 (API 28)
under Emulator 37.3.10.0 with TCG and a dedicated loopback ADB server.
The worker loaded each signed release and checked the AVD identity and
transport. The first `review` attempt from the initial signed catalog and
the second from the browser-sourced catalog both reached installation but
exceeded the worker's existing install and cleanup deadlines. The worker
entered `recovery_required` as designed. The retry used a fresh evidence
directory after checking the fixture's removal. The bounds and recovery
checks were preserved.

The worker owner's direct, separately bounded ADB acceptance then installed
the browser-sourced approved release for Android user 0 on the verified
transport. ADB returned `Success` in 91.054 seconds. The copy pulled from
the AVD matched the approved and browser-uploaded APK byte for byte.
`am start -W` returned `Status: ok` and the activity manager reported
`inc.nexvary.mq.smoke/.MainActivity` in the foreground. The captured PNG
had SHA-256
`6d655edfb248bf5161d66110d99f0419341e19804fd739b0d6987e5e2dbcc1e5`.
The manual uninstall returned `Success`. The worker's automated `review` result remains unverified on this TCG
profile because its install limit is 60 seconds.

For the live check, use the same scoped catalog intake from the runbook
after signature verification. The independent device commands use
`adb -H 127.0.0.1 -P 5038 -t 1` on the checked single emulator transport.
Run `install --no-streaming --user 0`, resolve the installed path with
`shell pm path inc.nexvary.mq.smoke`, then `pull` the APK and compare
the bytes. Launch via `shell am start --user 0 -W -n` and check foreground
activity before capturing the screenshot. Remove the fixture from the
disposable AVD once finished.

## Regression commands

| Command | Observed result |
| --- | --- |
| `UV_CACHE_DIR=/tmp/nexvary-mq-uv uv run --locked python -m unittest discover -s backend/tests -q` | 58 passed, including origin and scope denial, revoked access during streaming, bounded streaming and inbox quota |
| `python3 -m unittest discover -s workers/android/tests -q` | 30 passed |
| `npm --prefix frontend run build` | Passed |
| `UV_CACHE_DIR=/tmp/nexvary-mq-uv MQ_CHROMIUM_PATH=/usr/bin/chromium npm --prefix frontend test` | 20 passed, including eight upload combinations across English and Arabic, light and dark, desktop and mobile, with axe and overflow checks |
| `git diff --check` | Passed |

The served OpenAPI document exposed zero provider dispatch routes. No external inference provider or provider credential was enabled. Live
production authorization, administrative retention and multi-worker
deployment remain separate acceptance checkpoints.
