# Security model

## Stage 1 boundary

Anonymous users can read the web shell, liveness, OpenAPI and minimal runtime
metadata. Operator runtime calls require an opaque cookie issued only after
validation of a long randomly generated bearer token. The browser keeps the
language and theme in local storage; credentials and session identifiers stay
out of script-readable storage. Use one API worker. Sessions are bounded to
32 entries, expire after one hour, rotate at sign-in, and are revoked at sign-out
or process restart. The server holds session digests in memory.

The credential digest is provided through the environment. Misconfigured
credentials prevent startup, while omitted credentials disable sign-in.
Same-origin checks guard login and logout. Authentication uses constant-time
digest comparison. A process-wide limit blocks sign-in for up to one minute
after ten recent failures. Restrict access at the reverse proxy and avoid
logging Authorization, Cookie or Set-Cookie headers. The production cookie
uses the `__Host-` prefix, Secure, HttpOnly and SameSite=Strict. Optional plain
HTTP is for explicit loopback development only. The service applies a same-origin
asset policy, frame blocking and restrictive browser permissions.

## Future boundaries

Stage 1 has one operator role and process-local sessions. Shared sessions,
full account lifecycle management and hardened deployment remain required
before exposing project data or administering shared facilities.

Treat applications, builds, archives, UI observations, logs and artifacts as
untrusted. Store project evidence under scoped identifiers and validate archive
paths and sizes before extraction. Separate execution and provider credentials.
Require project and target authorization, egress restrictions, redaction and
typed allowlisted actions before enabling workers.

The local Android CLI has its own [device isolation baseline](android-worker.md)
and operator-controlled host prerequisites.

## Loopback gateway project and QA session grants

MQ-008 adds named fixture gateway identities. A server-configured map binds
a unique token digest to a stable principal ID. A successful sign-in stores
that ID with the opaque session in memory. The principal never comes from a
request body, project path or forwarded header. Named sessions have no
operator runtime or access administration rights. The legacy operator
credential has no implicit project or QA session grants.

On a schema-2 ledger, each dispatch or receipt request requires both a
project membership and a matching QA session grant. The grant's composite
foreign keys bind the session to the requested project. The API checks
authorization before looking up a prior attempt, so an unauthorized caller
gets the same denial whether the receipt exists or not. A grant allows
access to receipts within that QA session. Receipt reads are protected by
the session cookie and return no-store responses.

The authorization check, reservation and dispatch intent for each scoped
attempt commit in one SQLite write transaction. Access administration uses
the same database writer lock. If revocation commits first, the request
gets no new hold, intent or provider send. An intent that committed first
may still send and settle after revocation. Revocation does not cancel
network I/O already authorized, erase accounting or waive a pending hold.
Every retry or fallback needs another authorization transaction. A receipt
read that already passed its transaction can finish; subsequent reads and
replays are denied.

The ledger records access changes with principal, scope, action, service
UID and timestamp. Export application warnings to a restricted sink for
scope and storage denials. Rejection warnings contain only the typed scope,
principal and reason; credential values and request payloads are excluded.
Use the [deployment runbook](../deployment/runbook.md#scoped-loopback-gateway)
for offline administration, migration and recovery.
