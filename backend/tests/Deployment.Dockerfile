FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64

WORKDIR /opt/nexvary
RUN --mount=type=secret,id=build_ca \
    if [ -f /run/secrets/build_ca ]; then export PIP_CERT=/run/secrets/build_ca; fi; \
    pip install --no-cache-dir uv==0.13.9
COPY pyproject.toml uv.lock ./
COPY backend/nexvary_mq backend/nexvary_mq
RUN --mount=type=secret,id=build_ca \
    if [ -f /run/secrets/build_ca ]; then export SSL_CERT_FILE=/run/secrets/build_ca; fi; \
    uv sync --locked --no-editable && chmod -R a+rX /opt/nexvary
COPY backend/tests/deployment_rehearsal.py backend/tests/deployment_rehearsal.py
ENTRYPOINT ["/opt/nexvary/.venv/bin/python", "-B", "backend/tests/deployment_rehearsal.py"]
