# Provider budget contract

MQ-005 enforces this contract for the opt-in local fixture gateway. It uses one
server-selected project and persisted QA session under the existing
single-operator boundary. The FastAPI operator session authenticates the
caller. QA session accounting survives logout and process restart.
The fixture sends no network requests and has no credentials.

## Scope and charge ceiling

- Authenticate the caller and resolve an authorized project and persisted QA
  session on the server. A session belongs to exactly one project. A project
  has a cap for a fixed accounting window. A session has a lifetime cap
  regardless of project window rollover. Both caps apply to every provider
  attempt, including retries and fallback, across workers and models.
- Use one configured billing currency per project and integer minor units with
  conservative rounding. Snapshot a trusted, versioned tariff for the chosen
  provider, model and options. Derive an upper bound from bounded input,
  enforced output and reasoning limits, and every billable category the adapter
  can trigger. Reserve the full upper bound including fixed charges. A model
  or feature with an unknown tariff, an unbounded category, or an
  unenforceable cap is ineligible. A nominally free route still needs a
  verifiable zero ceiling and authorization.
- Check the same invariant at both scopes in the dispatch transaction:
  `settled_actual + outstanding_reserved + attempt_ceiling <= limit`.
  Available funds and outstanding holds come from the durable shared ledger,
  never from caller counters or process-local caches. Keep active reservations
  on their original accounting records. Carry unresolved holds forward as
  encumbrances against the new project window until resolved, with no duplicate
  actual charge. Attribute later corrections to the original attempt and
  accounting window. Exhausted caps and cap reductions stop new dispatch.

## Atomic reservation and dispatch

1. Assign an immutable attempt ID under the project, session and logical
   request. Each potentially billable dispatch gets its own attempt. Store the
   ordinal, payload identity, tariff version, ceiling, currency, project
   window, and state with a unique constraint on the attempt identity.
2. In a single database transaction, take write ownership of both accounting
   rows in a fixed order (project, then session), revalidate scope and policy,
   verify both balances, and insert the hold and dispatch authorization
   together. Use a serializable transaction or an equivalent locked write
   transaction with the same invariant. Deny dispatch on lock timeout,
   storage errors or unknown commit state. On commit uncertainty,
   resolve the existing attempt before any send. An exact duplicate returns
   the same state. A reused identity with different inputs fails.
3. The gateway is the sole component with provider egress and credential
   access. Before touching the provider client it atomically claims the
   committed reserved attempt, rechecks that the authorization and policy are
   still active, and records dispatch intent. Enforce bounded
   attempts and disable hidden SDK retries. Dispatch may proceed only for the
   durable claimant after a confirmed commit. A worker restart never resets a
   possibly sent attempt to available. Use the attempt ID as a provider
   idempotency key when its semantics are documented. Local ledger idempotency
   alone cannot guarantee remote exactly-once billing.
4. A retry or fallback that can incur another charge gets a new attempt ID
   and a fresh reservation under the same project and QA session. Apply the
   candidate's own tariff and limits, and keep earlier unresolved holds in
   both scope balances. Route only to authorized providers. Parallel requests
   compete for the same locked balances. A denied reservation emits no
   provider request and cannot be bypassed by fallback.

## Reconciliation and fail-closed behavior

A trusted metered response, verified provider usage record or billing line
item can settle an attempt. In one transaction, replace the hold at both
scopes with the verified actual charge. Release any unused amount and retain
the original estimate, source, actual units, pricing revision, timestamp and
attempt reference for audit. A unique provider event or billing key makes
duplicate settlements a no-op. Corrections are idempotent ledger adjustments.
Assistant text, caller estimates and missing usage fields are insufficient.

A reservation proven unsent may expire or be released with a guarded state
transition. For timeouts, disconnects, cancellations, crashes after dispatch
intent or missing usage, keep the hold in an unresolved state until a
verified charge or proof of no charge arrives. Surface unresolved holds for
reconciliation. Disable the affected route and suspend new dispatch for the
affected scopes if a verified actual exceeds its reserved ceiling. Account
for the full actual, flag the overrun and require review before reopening.
The reservation cannot reverse an externally incurred charge.

Deny without dispatch and return a stable machine reason such as
`budget_exceeded`, `budget_unverifiable`, `tariff_unavailable` or
`scope_invalid`. This includes missing budgets, ledger unavailability,
uncertain reservations, untrusted tariff inputs and inconsistent balances.
Audit scope, attempt ID, decision, estimate and verified actual. Keep provider
keys, prompts, raw response bodies and tenant data out of budget logs.

## Required verification before enablement

Use a fake adapter and the real ledger transaction layer. Verify exact-limit
admission at both scopes, independent project and session rejections, parallel
attempts whose combined reservations exceed a limit, duplicate and divergent
attempt IDs, retries and model/provider fallback, project rollover with
unresolved holds, successful and duplicate settlement, verified zero charge,
over-ceiling settlement, and a process interruption around commit or dispatch.
Assert zero adapter sends for denied and unverifiable budgets. Run the
concurrency and accounting tests on every supported database before enabling
egress. MQ-005 verifies the SQLite fixture path. Each future adapter and database needs its own enablement evidence.

## MQ-005 runtime and storage

- The fixture uses USD cents, a UTC calendar day for the project and lifetime
  accounting for the QA session. The server binds the authenticated operator
  to `local-project/local-session` and supplies versioned fixture ceilings of
  10 cents for the primary and 7 cents for the fallback. The request body
  supplies a UUID and an optional allowlisted test scenario. It cannot supply
  scope, destination, payload bytes, tariff or monetary amounts.
- Each SQLite operation opens a fresh connection. `BEGIN IMMEDIATE` takes the
  single writer lock before reading either budget and holds it through the
  reservation commit. A separate write transaction rechecks both balances
  and route authorization and durably records intent. The adapter is
  called only after that transaction commits. A one-second SQLite lock wait,
  missing file, unsupported schema or other SQLite error fails closed.
  An unsettled attempt counts at its full ceiling in every later project
  window. Settlement replaces the hold at both scopes and attributes project
  usage to the attempt's original UTC day.
- Uniqueness is scoped to project, QA session, request UUID and attempt
  ordinal. The record binds the fixture scenario, route, tariff, currency
  and ceiling. Replaying the UUID returns the current first-attempt receipt
  if dispatch intent is already recorded. A reservation with no intent can
  be claimed once on replay after revalidation. A replay does not restart a
  retry/fallback chain whose first attempt already recorded intent. The live
  route tries at most two attempts and returns the last attempt it reached
  or the budget rejection. A failed first reservation never tries the
  cheaper fallback.
- The fixture meter sends immutable event IDs. The ledger keys events by
  route and event ID, and stores source, amount, timestamp and the referenced
  reservation with its tariff. A correction must name the current event it
  supersedes. Duplicate events preserve the current settlement, including
  a newer correction. An initial settlement requires recorded intent.
  The retry scenario uses verified zero charge for the first attempt. The
  fallback scenario leaves the first hold pending and budgets the second
  separately. A timeout or missing usage keeps the committed hold pending.
  The trusted settlement method can apply a later event. There is no
  automatic expiry, release or reopening workflow.
- A verified overrun replaces the hold with the full actual and persistently
  suspends the route, project and QA session. Subsequent reservations and
  claims for those scopes fail even if the remaining balance would cover
  the request. Already committed dispatch intents may still incur a charge.
  The admission ceiling limits authorized reservations. An external
  provider could charge more, so the ledger records the overrun and blocks
  further authorization without promising an external billing cap.
- HTTP denial details include a stable `reason` and a `limit_scope` for
  `budget_exceeded`. Storage failures return `budget_unverifiable`.
  Attempts and usage events persist in SQLite across process restarts. To
  collect rejected decisions too, configure the
  `nexvary_mq.budget` logger at INFO with a restricted sink. Its audit
  fields contain fixture scope IDs, attempt identity, decision and amounts.

## Local setup and rollback

Use SQLite 3.37 or later for the strict tables. Use an absolute path on a
single host's local filesystem, in a directory writable only by the service
owner. Keep the database and SQLite sidecar files in the same private
directory. Initialize once from the checkout with the locked runtime:

```sh
umask 077
install -d -m 700 /path/to/private-mq-data
uv run --locked python -m nexvary_mq.local_provider \
  /path/to/private-mq-data/budget.sqlite3 --project-cents 16 --session-cents 16
```

Initialization creates and seeds schema version 1 atomically and refuses to
reinitialize an existing version. Amounts are integers from zero through
1,000,000,000,000 cents. Dispatch opens the existing database in read/write
mode without creating it. A missing or unknown schema stays unavailable.
Keep the private ledger across application restarts. Use a consistent
SQLite backup and preserve pending records before any future migration.

Set `NEXVARY_LOCAL_PROVIDER_LEDGER` to that database, set
`NEXVARY_LOCAL_HTTP=1`, and configure the existing loopback
`NEXVARY_ORIGIN` and `NEXVARY_OPERATOR_TOKEN_SHA256`. Bind Uvicorn to
loopback, for example
`uv run --locked uvicorn nexvary_mq.api:app --host 127.0.0.1 --port 3819`
with origin `http://127.0.0.1:3819`. Log in through `POST /api/session`
using the configured operator bearer token and matching `Origin`. Send the
resulting session cookie and the same `Origin` on
`POST /api/operator/local-provider/dispatch`. Use a new UUID for each new
logical request. The fixture accepts `success`, `retry`, `fallback`,
`missing_usage`, `disconnect` and `overrun` scenarios. With the sample caps,
one `success` settles 6 cents, one `disconnect` then holds 10 cents and
a third request returns HTTP 429. A restart preserves the result.

Rollback by unsetting `NEXVARY_LOCAL_PROVIDER_LEDGER` and restarting the API.
Keep the database for accounting and review. The endpoint is registered only
when the ledger is explicitly enabled and the operator is configured for
local HTTP. The fixture is scoped to local acceptance on one host.

## MQ-006 loopback HTTP acceptance

The same operator endpoint and ledger can use an HTTP fixture. With the local
setup above, set `NEXVARY_LOCAL_PROVIDER_HTTP_PORT` and
`NEXVARY_LOCAL_PROVIDER_FALLBACK_HTTP_PORT` to distinct decimal ports for two
test listeners bound to `127.0.0.1`. The service validates both ports at
startup when either is set. Unset both and restart to return to the
in-process fixture. The local route can still be disabled by unsetting the
ledger path. Keep the SQLite file and outstanding holds in either rollback.

Each attempt opens one direct connection to the server-selected port and
sends one `POST /dispatch`. The JSON body contains `attempt_id` (project,
session, request UUID and ordinal joined by slashes), `route` and `scenario`.
The client uses a two-second socket inactivity timeout and accepts a bounded
HTTP 200 JSON response with a single content length of up to 4096 bytes.
The object echoes `attempt_id`, supplies `actual_cents` as an integer in
the ledger range or explicit `null`, and may include a boolean `retryable`.
The adapter generates the fixture usage event ID from the attempt ID.
The client makes direct connections without proxies, follows zero redirects
and makes zero transport retries. Requests carry only fixture fields.
The operator session and credentials stay on the API side of the boundary.

An invalid or mismatched response, non-200 status, timeout or disconnect
leaves usage pending. In the explicit `retry` scenario the fixture can
authorize the next attempt with a verified zero. In the explicit `fallback`
scenario a valid envelope with null usage and the retryable flag can select
the second port while the first hold remains pending. Both use the existing
fresh-reservation path. These ports and the meter are trusted test fixtures
on an isolated local development host. See the
[MQ-006 handover](../handover/2026-12-06-mq-006.md) for the locally verified
cases and the separate deployment gates.

## MQ-008 scoped fixture admission

Schema 2 requires an authenticated named principal, project membership
and a matching QA session grant in each admission transaction. That
transaction authorizes before lookup or reservation and commits the hold
and dispatch intent together. It serializes with grant revocation. Receipt
lookup uses the same grant check before exposing the first attempt.
Settlement and reconciliation continue for already authorized dispatches
after grants are revoked. The
[scoped gateway runbook](../deployment/runbook.md#scoped-loopback-gateway)
covers setup, upgrade and restore. Schema 1 retains the original fixture
workflow.
