"""Opaque operator and named gateway sessions for the self-hosted alpha."""

import hashlib
import json
import logging
import os
import re
import secrets
from dataclasses import dataclass
from time import monotonic
from urllib.parse import urlsplit

from fastapi import HTTPException, Request, Response

from .budget import IDENTIFIER_PATTERN

LOGGER = logging.getLogger(__name__)
DIGEST_PATTERN = r"[a-f0-9]{64}"

SESSION_AGE = 3600
LOGIN_WINDOW = 60
MAX_ATTEMPTS = 10
MAX_SESSIONS = 32


@dataclass(frozen=True)
class SecurityConfig:
    origin: str | None = None
    token_digest: str | None = None
    local_http: bool = False
    gateway_digests: tuple[tuple[str, str], ...] = ()

    def __post_init__(self) -> None:
        if self.gateway_digests:
            principals = [name for name, _ in self.gateway_digests]
            digests = [digest for _, digest in self.gateway_digests]
            if (
                not self.local_http or len(principals) > MAX_SESSIONS
                or len(set(principals)) != len(principals) or len(set(digests)) != len(digests)
                or self.token_digest in digests
                or any(not re.fullmatch(IDENTIFIER_PATTERN, name) for name in principals)
                or any(not re.fullmatch(DIGEST_PATTERN, digest) for digest in digests)
            ):
                raise ValueError("Configure distinct, valid gateway credential digests for loopback mode.")
        if self.origin is None and self.token_digest is None and not self.local_http:
            return
        if (
            not self.origin or (self.token_digest is None and not self.gateway_digests)
            or (self.token_digest is not None and not re.fullmatch(DIGEST_PATTERN, self.token_digest))
        ):
            raise ValueError("Configure NEXVARY_ORIGIN and a valid operator or gateway credential digest.")
        parsed = urlsplit(self.origin)
        if (
            not parsed.hostname
            or parsed.username is not None
            or self.origin != f"{parsed.scheme}://{parsed.netloc}"
            or parsed.netloc != parsed.netloc.lower()
        ):
            raise ValueError("NEXVARY_ORIGIN must be a canonical origin without a path.")
        port = parsed.port
        if port == {"http": 80, "https": 443}.get(parsed.scheme):
            raise ValueError("Omit default ports from NEXVARY_ORIGIN.")
        if self.local_http:
            if parsed.scheme != "http" or parsed.hostname not in {"127.0.0.1", "localhost"}:
                raise ValueError("Local HTTP is restricted to an explicit loopback origin.")
        elif parsed.scheme != "https":
            raise ValueError("NEXVARY_ORIGIN must use HTTPS.")

    @classmethod
    def from_environment(cls) -> "SecurityConfig":
        local_http = os.getenv("NEXVARY_LOCAL_HTTP", "0")
        if local_http not in {"0", "1"}:
            raise ValueError("NEXVARY_LOCAL_HTTP must be 0 or 1.")
        configured = os.getenv("NEXVARY_GATEWAY_IDENTITY_DIGESTS")
        gateway_digests = ()
        if configured is not None:
            try:
                mapping = json.loads(configured)
                if not isinstance(mapping, dict) or not mapping or any(
                    not isinstance(digest, str) for digest in mapping.values()
                ):
                    raise ValueError
                gateway_digests = tuple(mapping.items())
            except (ValueError, RecursionError):
                raise ValueError("NEXVARY_GATEWAY_IDENTITY_DIGESTS requires a nonempty JSON object.") from None
        return cls(
            origin=os.getenv("NEXVARY_ORIGIN"),
            token_digest=os.getenv("NEXVARY_OPERATOR_TOKEN_SHA256"),
            local_http=local_http == "1",
            gateway_digests=gateway_digests,
        )

    @property
    def cookie_name(self) -> str:
        return "nexvary-local-session" if self.local_http else "__Host-nexvary-session"


@dataclass(frozen=True)
class Session:
    expires: float
    principal: str | None


class Sessions:
    """Opaque sessions kept in one API process with bounded memory and lifetime."""

    def __init__(self, config: SecurityConfig):
        self.config = config
        self.sessions: dict[str, Session] = {}
        self.failures: list[float] = []

    def require_origin(self, request: Request) -> None:
        if not self.config.origin:
            raise HTTPException(503, "Operator access is unavailable")
        if request.headers.getlist("origin") != [self.config.origin]:
            raise HTTPException(403, "Origin rejected")

    def login(self, request: Request, response: Response) -> None:
        self.require_origin(request)
        now = monotonic()
        self.failures = [failure for failure in self.failures if failure > now - LOGIN_WINDOW]
        if len(self.failures) >= MAX_ATTEMPTS:
            raise HTTPException(429, "Try again later", headers={"Retry-After": str(LOGIN_WINDOW)})
        authorization = request.headers.get("authorization", "")
        match = re.fullmatch(r"Bearer ([A-Za-z0-9_-]{43,128})", authorization)
        digest = hashlib.sha256(match[1].encode()).hexdigest() if match else ""
        is_operator = self.config.token_digest is not None and secrets.compare_digest(
            digest, self.config.token_digest,
        )
        principal = None
        for candidate, expected in self.config.gateway_digests:
            if secrets.compare_digest(digest, expected):
                principal = candidate
        if not is_operator and principal is None:
            self.failures.append(now)
            raise HTTPException(401, "Invalid operator credential")
        self.failures.clear()
        self.revoke(request)
        self.sessions = {key: session for key, session in self.sessions.items() if session.expires > now}
        if len(self.sessions) == MAX_SESSIONS:
            del self.sessions[next(iter(self.sessions))]
        key = secrets.token_urlsafe(32)
        self.sessions[self.digest(key)] = Session(now + SESSION_AGE, principal)
        response.set_cookie(
            self.config.cookie_name, key, max_age=SESSION_AGE, path="/",
            secure=not self.config.local_http, httponly=True, samesite="strict",
        )

    @staticmethod
    def digest(key: str) -> str:
        return hashlib.sha256(key.encode()).hexdigest()

    def revoke(self, request: Request) -> None:
        key = request.cookies.get(self.config.cookie_name, "")
        self.sessions.pop(self.digest(key), None)

    def _session(self, request: Request) -> Session | None:
        key = request.cookies.get(self.config.cookie_name, "")
        session = self.sessions.get(self.digest(key))
        return session if session is not None and session.expires > monotonic() else None

    def session_role(self, request: Request) -> str:
        session = self._session(request)
        if session is None:
            raise HTTPException(401, "Operator session required")
        return "android" if session.principal is not None else "operator"

    async def require_operator(self, request: Request) -> None:
        session = self._session(request)
        if session is None or session.principal is not None:
            raise HTTPException(401, "Operator session required")

    async def require_gateway_identity(self, request: Request) -> str:
        session = self._session(request)
        if session is None or session.principal is None:
            LOGGER.warning("gateway_request_denied reason=named_session_required")
            raise HTTPException(401, "Named gateway session required")
        return session.principal
