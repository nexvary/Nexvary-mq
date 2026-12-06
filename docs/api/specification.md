# API specification

The Stage 1 API foundation serves process liveness at `GET /healthz`. Its
HTTP 200 response is `{"status":"ok"}`. Probes can confirm the process can
serve requests without collecting infrastructure or credential details.
OpenAPI is available at `GET /openapi.json`. Readiness checks will be added
when the service has runtime dependencies.
