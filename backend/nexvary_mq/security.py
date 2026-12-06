"""Single-operator session boundary for the self-hosted alpha."""

import hashlib
import os
import re
import secrets
from dataclasses import dataclass
from time import monotonic
from urllib.parse import urlsplit

from fastapi import HTTPException, Request, Response

SESSION_AGE = 3600
LOGIN_WINDOW = 60
MAX_ATTEMPTS = 10
MAX_SESSIONS = 32


@dataclass(frozen=True)
class SecurityConfig:
    origin: str | None = None
    token_digest: str | None = None
    local_http: bool = False

    def __post_init__(self) -> None:
        if self.origin is None and self.token_digest is None and not self.local_http:
            return
        if not self.origin or not re.fullmatch(r"[a-f0-9]{64}", self.token_digest or ""):
            raise ValueError("Set NEXVARY_ORIGIN and a valid NEXVARY_OPERATOR_TOKEN_SHA256.")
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
        return cls(
            origin=os.getenv("NEXVARY_ORIGIN"),
            token_digest=os.getenv("NEXVARY_OPERATOR_TOKEN_SHA256"),
            local_http=local_http == "1",
        )

    @property
    def cookie_name(self) -> str:
        return "nexvary-local-session" if self.local_http else "__Host-nexvary-session"


class Sessions:
    """Opaque sessions kept in one API process with bounded memory and lifetime."""

    def __init__(self, config: SecurityConfig):
        self.config = config
        self.sessions: dict[str, float] = {}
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
        if not secrets.compare_digest(digest, self.config.token_digest or ""):
            self.failures.append(now)
            raise HTTPException(401, "Invalid operator credential")
        self.failures.clear()
        self.revoke(request)
        self.sessions = {key: expiry for key, expiry in self.sessions.items() if expiry > now}
        if len(self.sessions) == MAX_SESSIONS:
            del self.sessions[next(iter(self.sessions))]
        key = secrets.token_urlsafe(32)
        self.sessions[self.digest(key)] = now + SESSION_AGE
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

    async def require_operator(self, request: Request) -> None:
        key = request.cookies.get(self.config.cookie_name, "")
        if self.sessions.get(self.digest(key), 0) <= monotonic():
            raise HTTPException(401, "Operator session required")
