# Provider budget contract

Status is design only under MQ-004. The current
tree has no provider request, usage ledger, project budget or QA session budget
implementation. The FastAPI operator session is an authentication session. The
limits and states below must be implemented and verified before provider egress
can be enabled. MQ-004 sends no provider requests.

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
egress. These are planned implementation acceptance tests.
