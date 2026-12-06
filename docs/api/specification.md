# API specification

The FastAPI build serves Vite assets and four shell routes from the same origin.
The machine-readable contract is available at `GET /openapi.json`. Interactive
API documentation is disabled so the application needs no CDN assets.

| Method | Path | Access | Behavior |
| --- | --- | --- | --- |
| GET | /healthz | Public | Returns `{"status":"ok"}` for process liveness |
| GET | /api/runtime | Public | Returns the installed API package version, connection status and operator availability |
| POST | /api/session | Canonical origin and operator bearer token | Issues a one-hour opaque HttpOnly session cookie |
| GET | /api/session | Operator cookie | Returns the current operator role |
| DELETE | /api/session | Canonical origin | Revokes the cookie session and clears the cookie |
| GET | /api/operator/runtime | Operator cookie | Returns the actual session storage mode |

Session mutations return 204 on success. Requests with a missing or foreign
origin return 403 when configured. Disabled operator access returns 503 on
mutations. Invalid or expired credentials return 401 and excessive failed
sign-ins return 429. API responses use `Cache-Control: no-store`. Readiness
dependent on external infrastructure will be introduced with those dependencies.
