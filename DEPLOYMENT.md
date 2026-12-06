# Deployment

Stage 1 runs locally as a single FastAPI process serving the built web client
and API from the same origin. See the [deployment runbook](docs/deployment/runbook.md)
for the verified local workflow, operator configuration and HTTPS constraints.
Docker Compose and production acceptance remain future gates.

MQ-007 adds a repeatable [offline gateway deployment rehearsal](docs/deployment/runbook.md#offline-gateway-deployment-rehearsal)
and a SQLite backup and restore procedure. The runbook lists the remaining
acceptance gates for the intended deployment and first provider connection.
