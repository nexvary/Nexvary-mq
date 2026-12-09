"""Bounded, private staging for APK candidates awaiting worker-owner approval."""

import asyncio
import fcntl
import hashlib
import logging
import os
import re
import stat
from collections.abc import Callable
from pathlib import Path

from fastapi import HTTPException, Request
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect

MAX_APK_BYTES = 128 * 1024 * 1024
MAX_PENDING_APKS = 4
UPLOAD_SECONDS = 90
APK_MEDIA_TYPE = "application/vnd.android.package-archive"
LOGGER = logging.getLogger(__name__)


def private_inbox(path: Path) -> Path:
    info = path.lstat()
    if (
        not path.is_absolute() or not stat.S_ISDIR(info.st_mode)
        or info.st_uid != os.geteuid() or info.st_mode & 0o077
    ):
        raise ValueError("Android APK inbox must be an absolute, private, service-owned directory.")
    return path


async def stage_apk_candidate(
    request: Request, inbox: Path, authorize: Callable[[], None],
) -> dict[str, str | int]:
    if request.headers.getlist("content-type") != [APK_MEDIA_TYPE]:
        raise HTTPException(415, "apk_media_type")
    lengths = request.headers.getlist("content-length")
    declared = None
    if lengths:
        if len(lengths) != 1 or not re.fullmatch(r"[0-9]{1,10}", lengths[0]):
            raise HTTPException(400, "invalid_content_length")
        declared = int(lengths[0])
        if declared > MAX_APK_BYTES:
            raise HTTPException(413, "apk_size_limit")

    partial = inbox / ".upload"
    try:
        private_inbox(inbox)
        fd = os.open(inbox / ".upload.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "rb") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise HTTPException(409, "upload_in_progress") from None

            # A killed process can leave a partial file, but never a candidate.
            partial.unlink(missing_ok=True)
            try:
                size, digest = await receive(request, partial, declared)
                await run_in_threadpool(authorize)
                destination = inbox / f"{digest}.apk"
                if not destination.exists():
                    if sum(1 for _ in inbox.glob("*.apk")) >= MAX_PENDING_APKS:
                        raise HTTPException(507, "apk_inbox_full")
                    os.link(partial, destination)
                return {"sha256": digest, "size_bytes": size, "status": "staged"}
            finally:
                partial.unlink(missing_ok=True)
    except (OSError, ValueError):
        raise HTTPException(503, "apk_inbox_unavailable") from None


async def receive(request: Request, partial: Path, declared: int | None) -> tuple[int, str]:
    digest = hashlib.sha256()
    header = bytearray()
    size = 0
    try:
        async with asyncio.timeout(UPLOAD_SECONDS):
            fd = os.open(partial, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as stream:
                async for chunk in request.stream():
                    size += len(chunk)
                    if size > MAX_APK_BYTES:
                        raise HTTPException(413, "apk_size_limit")
                    if len(header) < 4:
                        header.extend(chunk[:4 - len(header)])
                        if not b"PK\x03\x04".startswith(header):
                            raise HTTPException(422, "apk_container_required")
                    digest.update(chunk)
                    await run_in_threadpool(stream.write, chunk)
                if len(header) != 4 or (declared is not None and declared != size):
                    raise HTTPException(422, "invalid_apk_body")
                await run_in_threadpool(stream.flush)
                await run_in_threadpool(os.fsync, stream.fileno())
    except TimeoutError:
        raise HTTPException(408, "apk_upload_timeout") from None
    except ClientDisconnect:
        LOGGER.info("Android APK upload disconnected before staging.")
        raise HTTPException(400, "upload_disconnected") from None
    return size, digest.hexdigest()
