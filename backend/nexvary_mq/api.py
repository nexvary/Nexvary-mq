"""NEXVARY MQ control-plane API."""

from importlib.metadata import version
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, Request, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.middleware.trustedhost import TrustedHostMiddleware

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


def create_app(config: SecurityConfig | None = None) -> FastAPI:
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

    if (WEB_DIST / "index.html").is_file():
        app.mount("/assets", StaticFiles(directory=WEB_DIST / "assets"), name="assets")

        @app.get("/", include_in_schema=False)
        @app.get("/settings", include_in_schema=False)
        @app.get("/about/developer", include_in_schema=False)
        @app.get("/about/system", include_in_schema=False)
        async def web_shell() -> FileResponse:
            return FileResponse(WEB_DIST / "index.html", headers={"Cache-Control": "no-cache"})

    return app


app = create_app()
