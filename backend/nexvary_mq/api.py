"""NEXVARY MQ control-plane API."""

import logging
import os
import re
from importlib.metadata import version
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import Depends, FastAPI, HTTPException, Path as PathParameter, Request, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .android_api import AndroidGateway, android_routes
from .android_upload import private_inbox
from .gateway_access import private_ledger
from .budget import IDENTIFIER_PATTERN, BudgetError, GatewayAccess, Ledger, Scope, State
from .http_fixture_provider import LoopbackFixtureProvider
from .local_provider import LocalGateway, LocalProvider, Scenario
from .security import SecurityConfig, Sessions

LOGGER = logging.getLogger(__name__)
ScopedIdentifier = Annotated[str, PathParameter(pattern=IDENTIFIER_PATTERN)]
SCOPED_GATEWAY = "/api/projects/{project_id}/qa-sessions/{session_id}/local-provider"

VERSION = version("nexvary-mq")
WEB_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"


class RuntimeResponse(BaseModel):
    version: str
    api_status: Literal["ok"] = "ok"
    operator_access: Literal["configured", "unavailable"]


class SessionResponse(BaseModel):
    role: Literal["operator", "android"] = "operator"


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


def gateway_error(error: BudgetError, access: GatewayAccess | None = None) -> HTTPException:
    if access is not None:
        LOGGER.warning(
            "gateway_request_denied principal=%s project=%s session=%s reason=%s",
            access.principal, access.scope.project_id, access.scope.session_id, error.reason,
        )
    status = {
        "budget_exceeded": 429,
        "budget_suspended": 423,
        "scope_invalid": 403,
        "access_denied": 403,
        "attempt_conflict": 409,
        "receipt_not_found": 404,
    }.get(error.reason, 503)
    return HTTPException(status, {"reason": error.reason, "limit_scope": error.limit_scope})


def create_app(
    config: SecurityConfig | None = None, *, local_gateway: LocalGateway | None = None,
    android_gateway: AndroidGateway | None = None,
) -> FastAPI:
    config = config if config is not None else SecurityConfig.from_environment()
    sessions = Sessions(config)
    android_enabled = android_gateway is not None and config.local_http and bool(config.gateway_digests)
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
            version=VERSION, operator_access="configured" if config.token_digest or android_enabled else "unavailable"
        )

    @app.post("/api/session", status_code=204)
    async def login(request: Request, response: Response) -> None:
        sessions.login(request, response)

    @app.get("/api/session")
    async def session(request: Request) -> SessionResponse:
        if android_enabled:
            return SessionResponse(role=sessions.session_role(request))
        await sessions.require_operator(request)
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

    if android_enabled:
        app.include_router(android_routes(android_gateway, sessions))

    if local_gateway is not None and config.local_http and config.gateway_digests:
        def scoped_access(
            project_id: ScopedIdentifier,
            session_id: ScopedIdentifier,
            principal: Annotated[str, Depends(sessions.require_gateway_identity)],
        ) -> GatewayAccess:
            return GatewayAccess(principal, Scope(project_id, session_id))

        @app.post(SCOPED_GATEWAY + "/dispatch", dependencies=[Depends(sessions.require_origin)])
        def scoped_dispatch(
            body: LocalDispatchRequest, access: Annotated[GatewayAccess, Depends(scoped_access)],
        ) -> LocalDispatchResponse:
            try:
                result = local_gateway.dispatch(body.request_id, body.scenario, access=access)
            except BudgetError as exc:
                raise gateway_error(exc, access) from exc
            return LocalDispatchResponse(
                attempt=result.ordinal, state=result.receipt.state, actual_cents=result.receipt.actual,
            )

        @app.get(SCOPED_GATEWAY + "/receipts/{request_id}")
        def scoped_receipt(
            request_id: UUID, access: Annotated[GatewayAccess, Depends(scoped_access)],
        ) -> LocalDispatchResponse:
            try:
                receipt = local_gateway.ledger.receipt(access, str(request_id))
            except BudgetError as exc:
                raise gateway_error(exc, access) from exc
            return LocalDispatchResponse(attempt=1, state=receipt.state, actual_cents=receipt.actual)

    elif local_gateway is not None and config.local_http:
        @app.post(
            "/api/operator/local-provider/dispatch",
            dependencies=[Depends(sessions.require_operator), Depends(sessions.require_origin)],
        )
        def local_dispatch(body: LocalDispatchRequest) -> LocalDispatchResponse:
            try:
                result = local_gateway.dispatch(body.request_id, body.scenario)
            except BudgetError as exc:
                raise gateway_error(exc) from exc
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
    android_gateway = None
    android_socket = os.getenv("NEXVARY_ANDROID_SOCKET")
    if android_socket:
        project_id = os.getenv("NEXVARY_ANDROID_PROJECT", "")
        session_id = os.getenv("NEXVARY_ANDROID_SESSION", "")
        ledger = os.getenv("NEXVARY_ANDROID_ACCESS_LEDGER", "")
        if (
            not config.local_http or not config.gateway_digests or not ledger
            or not Path(android_socket).is_absolute()
            or not all(re.fullmatch(IDENTIFIER_PATTERN, scope) for scope in (project_id, session_id))
        ):
            raise ValueError("Configure the private Android socket and named loopback project/session access.")
        inbox = os.getenv("NEXVARY_ANDROID_UPLOAD_INBOX")
        android_gateway = AndroidGateway(
            Path(android_socket), Ledger(private_ledger(Path(ledger))), Scope(project_id, session_id),
            private_inbox(Path(inbox)) if inbox is not None else None,
        )
    local_path = os.getenv("NEXVARY_LOCAL_PROVIDER_LEDGER")
    if not config.local_http or not local_path:
        return create_app(config, android_gateway=android_gateway)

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
    return create_app(config, local_gateway=gateway, android_gateway=android_gateway)


app = app_from_environment()
