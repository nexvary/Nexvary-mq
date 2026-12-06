"""NEXVARY MQ control-plane API."""

import os
from importlib.metadata import version
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .budget import BudgetError, Ledger, State
from .http_fixture_provider import LoopbackFixtureProvider
from .local_provider import LocalGateway, LocalProvider, Scenario
from .security import SecurityConfig, Sessions

VERSION = version("nexvary-mq")
WEB_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"


class RuntimeResponse(BaseModel):
    version: str
    api_status: Literal["ok"] = "ok"
    operator_access: Literal["configured", "unavailable"]


class SessionResponse(BaseModel):
    role: Literal["operator"] = "operator"


class OperatorRuntimeResponse(BaseModel):
    storage: Literal["memory"] = "memory"


class LocalDispatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request_id: UUID
    scenario: Scenario = "success"


class LocalDispatchResponse(BaseModel):
    attempt: int
    state: State
    actual_cents: int | None


def create_app(
    config: SecurityConfig | None = None, *, local_gateway: LocalGateway | None = None,
) -> FastAPI:
    config = config if config is not None else SecurityConfig.from_environment()
    sessions = Sessions(config)
    app = FastAPI(title="NEXVARY MQ", version=VERSION, docs_url=None, redoc_url=None)
    if config.origin:
        host = urlsplit(config.origin).hostname
        if host is not None:
            app.add_middleware(TrustedHostMiddleware, allowed_hosts=[host])

    @app.middleware("http")
    async def response_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        response.headers["Content-Security-Policy"] = (
            "default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; "
            "img-src 'self'; connect-src 'self'; base-uri 'none'; "
            "form-action 'self'; frame-ancestors 'none'"
        )
        return response

    @app.get("/healthz", response_model=HealthResponse, tags=["health"])
    async def health() -> HealthResponse:
        """Report whether the API process can serve requests."""
        return HealthResponse()

    @app.get("/api/runtime", response_model=RuntimeResponse)
    async def runtime() -> RuntimeResponse:
        return RuntimeResponse(
            version=VERSION, operator_access="configured" if config.origin else "unavailable"
        )

    @app.post("/api/session", status_code=204)
    async def login(request: Request, response: Response) -> None:
        sessions.login(request, response)

    @app.get("/api/session", dependencies=[Depends(sessions.require_operator)])
    async def session() -> SessionResponse:
        return SessionResponse()

    @app.delete("/api/session", status_code=204)
    async def logout(request: Request, response: Response) -> None:
        sessions.require_origin(request)
        sessions.revoke(request)
        response.delete_cookie(
            config.cookie_name, path="/", secure=not config.local_http,
            httponly=True, samesite="strict",
        )

    @app.get("/api/operator/runtime", dependencies=[Depends(sessions.require_operator)])
    async def operator_runtime() -> OperatorRuntimeResponse:
        return OperatorRuntimeResponse()

    if local_gateway is not None and config.local_http:
        @app.post(
            "/api/operator/local-provider/dispatch",
            dependencies=[Depends(sessions.require_operator), Depends(sessions.require_origin)],
        )
        def local_dispatch(body: LocalDispatchRequest) -> LocalDispatchResponse:
            try:
                result = local_gateway.dispatch(body.request_id, body.scenario)
            except BudgetError as exc:
                status = {
                    "budget_exceeded": 429,
                    "budget_suspended": 423,
                    "scope_invalid": 403,
                    "attempt_conflict": 409,
                }.get(exc.reason, 503)
                raise HTTPException(
                    status, {"reason": exc.reason, "limit_scope": exc.limit_scope},
                ) from exc
            return LocalDispatchResponse(
                attempt=result.ordinal, state=result.receipt.state, actual_cents=result.receipt.actual,
            )

    if (WEB_DIST / "index.html").is_file():
        app.mount("/assets", StaticFiles(directory=WEB_DIST / "assets"), name="assets")

        @app.get("/", include_in_schema=False)
        @app.get("/settings", include_in_schema=False)
        @app.get("/about/developer", include_in_schema=False)
        @app.get("/about/system", include_in_schema=False)
        async def web_shell() -> FileResponse:
            return FileResponse(WEB_DIST / "index.html", headers={"Cache-Control": "no-cache"})

    return app


def app_from_environment() -> FastAPI:
    config = SecurityConfig.from_environment()
    local_path = os.getenv("NEXVARY_LOCAL_PROVIDER_LEDGER")
    if not config.local_http or not local_path:
        return create_app(config)

    primary_port = os.getenv("NEXVARY_LOCAL_PROVIDER_HTTP_PORT")
    fallback_port = os.getenv("NEXVARY_LOCAL_PROVIDER_FALLBACK_HTTP_PORT")
    token_file = os.getenv("NEXVARY_LOCAL_PROVIDER_FIXTURE_TOKEN_FILE")
    provider = (
        LoopbackFixtureProvider(
            primary_port, fallback_port,
            token_file=Path(token_file) if token_file is not None else None,
        )
        if any(value is not None for value in (primary_port, fallback_port, token_file))
        else LocalProvider()
    )
    gateway = LocalGateway(Ledger(Path(local_path)), provider)
    return create_app(config, local_gateway=gateway)


app = app_from_environment()
