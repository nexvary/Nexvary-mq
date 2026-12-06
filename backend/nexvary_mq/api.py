"""NEXVARY MQ control-plane API."""

from importlib.metadata import version
from typing import Literal

from fastapi import FastAPI
from pydantic import BaseModel

app = FastAPI(title="NEXVARY MQ", version=version("nexvary-mq"))


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"


@app.get("/healthz", response_model=HealthResponse, tags=["health"])
async def health() -> HealthResponse:
    """Report whether the API process can serve requests."""
    return HealthResponse()
