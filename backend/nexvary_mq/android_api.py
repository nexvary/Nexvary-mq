"""Project-scoped control-plane routing for the private Android worker."""

import base64
import json
import logging
import re
import socket
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Path as PathParameter, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from .budget import IDENTIFIER_PATTERN, BudgetError, GatewayAccess, Ledger, Scope
from .security import Sessions
from . import android_upload
from .android_reports import format_report

ScopeId = Annotated[str, PathParameter(pattern=IDENTIFIER_PATTERN)]
MAX_REPLY_BYTES = 6 * 1024 * 1024
LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class AndroidGateway:
    address: Path
    ledger: Ledger
    scope: Scope
    upload_inbox: Path | None = None

    def authorize(self, access):
        if access.scope != self.scope:
            raise HTTPException(403, "scope_denied")
        try:
            self.ledger.authorize_scope(access)
        except BudgetError as error:
            if error.reason != "access_denied":
                raise HTTPException(503, "authorization_unavailable") from None
            raise HTTPException(403, "scope_denied") from None

    def call(self, action, **arguments):
        message = {
            "action": action, "scope": [self.scope.project_id, self.scope.session_id],
            **arguments,
        }
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
                connection.settimeout(4)
                connection.connect(str(self.address))
                connection.sendall(json.dumps(message).encode() + b"\n")
                with connection.makefile("rb") as stream:
                    raw = stream.readline(MAX_REPLY_BYTES + 1)
            if not raw.endswith(b"\n") or len(raw) > MAX_REPLY_BYTES:
                raise ValueError
            reply = json.loads(raw)
            if reply["status"] not in {200, 400, 403, 404, 409, 503} or not isinstance(reply["result"], dict):
                raise ValueError
        except (OSError, ValueError, TypeError, KeyError, RecursionError):
            raise HTTPException(503, "worker_unavailable") from None
        if reply["status"] != 200:
            raise HTTPException(reply["status"], reply["result"].get("code", "worker_error"))
        return reply["result"]


class StartRun(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scenario: str = Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}$", max_length=64)


def android_routes(gateway: AndroidGateway, sessions: Sessions) -> APIRouter:
    router = APIRouter(prefix="/api/v1", tags=["android"])
    root = "/projects/{project_id}/qa-sessions/{session_id}/android"
    principal_dependency = Depends(sessions.require_gateway_identity)
    same_origin = [Depends(sessions.require_origin)]

    def authorized(project_id: ScopeId, session_id: ScopeId, principal: str = principal_dependency):
        access = GatewayAccess(principal, Scope(project_id, session_id))
        gateway.authorize(access)
        return access

    @router.get("/android/scopes")
    def scopes(principal: str = principal_dependency):
        gateway.authorize(GatewayAccess(principal, gateway.scope))
        result = {"project_id": gateway.scope.project_id, "session_id": gateway.scope.session_id}
        if gateway.upload_inbox is not None:
            result["max_apk_bytes"] = android_upload.MAX_APK_BYTES
        return result

    if gateway.upload_inbox is not None:
        inbox = gateway.upload_inbox

        @router.post(root + "/apk-candidates", status_code=201, dependencies=same_origin)
        async def upload(request: Request, access: Annotated[GatewayAccess, Depends(authorized)]):
            candidate = await android_upload.stage_apk_candidate(
                request, inbox, lambda: gateway.authorize(access),
            )
            LOGGER.info(
                "apk_candidate_staged principal=%s project=%s session=%s sha256=%s size_bytes=%s",
                access.principal, access.scope.project_id, access.scope.session_id,
                candidate["sha256"], candidate["size_bytes"],
            )
            return candidate

    @router.get(root, dependencies=[Depends(authorized)])
    def overview(offset: Annotated[int, Query(ge=0, lt=100)] = 0):
        return gateway.call("overview", offset=offset)

    async def start_body(request: Request) -> StartRun:
        data = bytearray()
        async for chunk in request.stream():
            if len(data) + len(chunk) > 1024:
                raise HTTPException(413, "request_limit")
            data.extend(chunk)
        try:
            return StartRun.model_validate_json(bytes(data))
        except ValueError:
            raise HTTPException(422, "invalid_scenario") from None

    @router.post(
        root + "/runs", status_code=201, dependencies=[*same_origin, Depends(authorized)],
        openapi_extra={"requestBody": {"required": True, "content": {
            "application/json": {"schema": StartRun.model_json_schema()},
        }}},
    )
    def start(body: Annotated[StartRun, Depends(start_body)]):
        return gateway.call("start", scenario=body.scenario)

    @router.post(root + "/runs/{run_id}/cancel", dependencies=[*same_origin, Depends(authorized)])
    def cancel(run_id: UUID):
        return gateway.call("cancel", run=str(run_id))

    @router.get(root + "/runs/{run_id}", dependencies=[Depends(authorized)])
    def report(run_id: UUID):
        return gateway.call("report", run=str(run_id))

    @router.get(root + "/runs/{run_id}/report.{extension}", dependencies=[Depends(authorized)])
    def download_report(
        project_id: ScopeId, session_id: ScopeId, run_id: UUID,
        extension: Literal["json", "html", "md"], locale: Literal["en", "ar"] = "en",
    ):
        value = gateway.call("report", run=str(run_id))
        evidence_base = (
            f"{sessions.config.origin}/api/v1/projects/{project_id}/qa-sessions/{session_id}"
            f"/android/runs/{run_id}/evidence"
        )
        content, media_type = format_report(value, extension, locale, evidence_base)
        return Response(
            content,
            media_type=media_type,
            headers={
                "Content-Disposition": f'attachment; filename="mq-{run_id}.{extension}"',
                "Content-Language": locale,
            },
        )

    @router.get(root + "/runs/{run_id}/evidence/{filename}", dependencies=[Depends(authorized)])
    def evidence(run_id: UUID, filename: str):
        if not re.fullmatch(r"step-[0-9]{2}\.png", filename):
            raise HTTPException(404, "evidence_unavailable")
        value = gateway.call("evidence", run=str(run_id), filename=filename)
        try:
            png = base64.b64decode(value["png"], validate=True)
        except (ValueError, KeyError, TypeError):
            raise HTTPException(503, "evidence_unavailable") from None
        return Response(png, media_type="image/png")

    return router
