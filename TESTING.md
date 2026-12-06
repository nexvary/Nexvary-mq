# Testing

Stage 0 checks repository whitespace, required documents and local links. See [testing procedures](docs/testing/procedures.md) and [development log](DEVELOPMENT-LOG.md) for executed checks. Add each feature's acceptance command and environment before closing its task.

The backend checks are:

```sh
uv sync --locked
uv run --locked python -m compileall -q backend
uv run --locked python -m unittest discover -s backend/tests -v
```
