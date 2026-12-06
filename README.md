# NEXVARY MQ

NEXVARY Mobile Quality is Nexvary Inc.'s self-hosted application QA project for Android, iOS and web. Target release: 0.1.0-alpha. The initial repository baseline is engineering governance and source discovery.

- [Arabic overview](README.ar.md)
- [Current status](CURRENT-STATUS.md)
- [Engineering directive](AGENTS.md)
- [Architecture](ARCHITECTURE.md)
- [Roadmap](ROADMAP.md)
- [Contributing](CONTRIBUTING.md)
- [Nexvary Inc.](https://nexvary.com)

## Run the API foundation locally

Install Python 3.12 and uv. From the repository root:

```sh
uv sync --locked
uv run --locked uvicorn nexvary_mq.api:app
```

Open `http://127.0.0.1:8000/healthz` for the liveness response. This service
is a development baseline. See [API specification](docs/api/specification.md).
