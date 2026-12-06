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

Stage 1 has one operator role and process-local sessions. Add individual
accounts, project authorization, shared sessions, audit logging and hardened
deployment before exposing project data or administering shared facilities.

Treat applications, builds, archives, UI observations, logs and artifacts as
untrusted. Store project evidence under scoped identifiers and validate archive
paths and sizes before extraction. Separate execution and provider credentials.
Require project and target authorization, egress restrictions, redaction and
typed allowlisted actions before enabling workers.

The local Android CLI has its own [device isolation baseline](android-worker.md)
and operator-controlled host prerequisites.
