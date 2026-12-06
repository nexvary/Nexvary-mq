# NEXVARY MQ

NEXVARY Mobile Quality is Nexvary Inc.'s self-hosted application QA project for Android, iOS and web. Target release: 0.1.0-alpha. The Stage 1 installation includes the bilingual dashboard and a single-operator API.

- [Arabic overview](README.ar.md)
- [Current status](CURRENT-STATUS.md)
- [Engineering directive](AGENTS.md)
- [Architecture](ARCHITECTURE.md)
- [Roadmap](ROADMAP.md)
- [Contributing](CONTRIBUTING.md)
- [Nexvary Inc.](https://nexvary.com)

## Run the application locally

Install Python 3.12, uv, Node.js 24 and npm. From the repository root:

```sh
uv sync --locked
npm --prefix frontend ci
npm --prefix frontend run build
uv run --locked uvicorn nexvary_mq.api:app --host 127.0.0.1 --port 3819
```

Open `http://127.0.0.1:3819/` for the dashboard. Use Settings to switch
language or theme. Follow the [deployment runbook](docs/deployment/runbook.md)
to enable operator sign-in. See [Testing](TESTING.md) for automated coverage.
