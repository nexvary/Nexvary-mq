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
