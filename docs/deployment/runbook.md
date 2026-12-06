# Deployment runbook

## Local Stage 1

Install Python 3.12, uv, Node 24 and npm. From the repository root:

```sh
uv sync --locked
npm --prefix frontend ci
npm --prefix frontend run build
uv run --locked uvicorn nexvary_mq.api:app --host 127.0.0.1 --port 3819
```

The frontend and API share `http://127.0.0.1:3819`. This default exposes
read-only public routes and disables operator sign-in. To test sign-in on a
loopback-only listener, generate a fresh operator token and its digest:

```sh
python3 -c 'import hashlib, secrets; token = secrets.token_urlsafe(32); print("Operator token:", token); print("SHA256:", hashlib.sha256(token.encode()).hexdigest())'
```

Save the token in a password manager. Set the following in the API process
environment using the digest value only, then restart the API:

- `NEXVARY_ORIGIN=http://127.0.0.1:3819`
- `NEXVARY_OPERATOR_TOKEN_SHA256` to the generated digest
- `NEXVARY_LOCAL_HTTP=1`

For an HTTPS deployment, disable local HTTP, use the exact public HTTPS origin
without a trailing slash, preserve the public Host header and run behind a
trusted TLS reverse proxy. Bind the API to a private interface reachable only
from the proxy. Use one worker, set proxy header and body limits, and omit
credentials from proxy logs. Rotating the operator token requires updating
its digest and restarting, which revokes all sessions.

Stage 1 is a single-operator foundation. Production installation, database
migrations, backup, restore and upgrade procedures remain future gates. iOS
simulators require macOS and Xcode. Check GitHub runner minutes, storage, macOS
availability and concurrency before enabling device CI.

## Offline gateway deployment rehearsal

Run the MQ-007 acceptance profile on a Linux Docker host with BuildKit.
It builds the pinned Debian/Python image with the locked backend
dependencies, then runs the source and restore phases in fresh containers
with `--network none`, a read-only root filesystem, a private temporary
working area and distinct gateway and worker UIDs. The isolated profile
uses Uvicorn, a SQLite ledger and HTTP fixtures on IPv4 loopback. It publishes
no ports. The restore container mounts the snapshot volume read-only and
creates a fresh working ledger. The runner removes the temporary volume
on exit and prints only redacted assertions and balances.

```sh
sh backend/tests/run_deployment_rehearsal.sh
```

The image build needs access to its base image and Python dependencies.
Where the build uses a trusted TLS inspection proxy, pass the approved CA
bundle as a build secret. The bundle is mounted only during dependency
installation.

```sh
MQ_BUILD_CA_FILE=/path/to/approved-ca-bundle.pem sh backend/tests/run_deployment_rehearsal.sh
```

The local fixture accepts an optional synthetic bearer token from
`NEXVARY_LOCAL_PROVIDER_FIXTURE_TOKEN_FILE`. Use an owner-only regular
file readable by the gateway service UID and protected by a private parent
directory. Its value must start with `mq-fixture-` followed by 32 to 96
URL-safe characters. Both loopback fixture ports are required when this
file is configured. The API refuses invalid fixture configuration at
startup. The adapter sends the token only to its configured loopback
listeners and follows zero redirects. Keep this setting confined to
synthetic fixture deployments. Existing in-process and credential-free
HTTP fixture modes remain available.

### SQLite backup and restore

Run the snapshot utility as the ledger owner. Use an existing private
destination directory on a local filesystem that supports hard links.
It creates an owner-only standalone copy using the SQLite online backup
API, checks the schema version, integrity and foreign keys, and publishes a
new file. Both the backup and restore destinations must be absent. A
running SQLite source may have committed state in its WAL. Copying the
main database file alone can lose that state.

```sh
umask 077
install -d -m 700 /private/mq-backup /private/mq-restore
uv run --locked python -m nexvary_mq.ledger_snapshot \
  /private/mq-live/ledger.sqlite3 /private/mq-backup/checkpoint.sqlite3
uv run --locked python -m nexvary_mq.ledger_snapshot \
  /private/mq-backup/checkpoint.sqlite3 /private/mq-restore/ledger.sqlite3
```

For a recovery exercise, fence the original gateway, keep its data for
investigation, and start an isolated instance with the restored ledger.
Compare the accounting window, balance, pending holds, usage event IDs
and route or scope suspensions with the expected checkpoint. Replay a
previously settled UUID against a fixture and verify no request or charge.
A checkpoint can omit committed work from after its capture. Reconcile
that interval against authoritative provider records and preserve remote
idempotency before switching a deployed instance to a restored ledger.
Reopen egress only after the first-connection gates have owner approval.
For rollback from the fixture profile, stop the instance and remove its
fixture configuration while preserving all ledger and reconciliation data.

### First live provider gates

| Gate | MQ-007 evidence | Required in the intended deployment |
| --- | --- | --- |
| Project and QA session authorization | A single operator can send only in the server-owned test scope. Attempts to supply a different project or session produce zero provider requests. | Enforce user membership, persisted QA session grants and revocation. Demonstrate authorized access and cross-project and cross-session denial through the deployed API. |
| Credential and egress isolation | Separate Linux UIDs, an owner-only synthetic credential file, zero secret matches in captured logs and evidence, fixed loopback destinations, a blocked redirect and a no-route container network. | Verify dedicated identities, secret references and rotation, worker and tested-app isolation, log redaction, outbound allowlisting, TLS peer verification, total deadlines, no hidden retries and adapter idempotency. |
| Tariff and usage reconciliation | Versioned synthetic tariff, duplicate event, tariff mismatch, a late correction and an unknown charge retained until evidence arrived. | Verify a trusted tariff and all billable categories, correlate authoritative usage and billing records, and exercise correction and unresolved hold or overrun review. |
| Storage and disaster recovery | A committed WAL checkpoint restored in a separate container. Both scope limits, settlement, held amount, replay protection and event history were verified. | Test backup retention and access, consistency with the deployment billing audit trail, restore, recovery time and data-loss objectives, interruption and concurrency against the intended storage. |
| Owner authorization | Offline synthetic test profile. | Record explicit approval to enable the specific provider and egress policy after the preceding gates pass. |

The [MQ-007 handover](../handover/2026-12-06-mq-007.md) records the actual
environment, commands and redacted results.
