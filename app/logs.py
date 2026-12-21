"""One JSON object per log line, each with the request's ID.

Bodies, query strings and raw paths are never logged. Exceptions are logged by type and location,
without their message: Postgres puts the whole failing row in it, patient names included.
"""

import json
import logging
import re
import sys
import time
import traceback
import uuid
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DBAPIError
from starlette.types import ASGIApp, Message, Receive, Scope, Send

logger = logging.getLogger("app")
request_id: ContextVar[str | None] = ContextVar("request_id", default=None)

# A backstop: nothing should log these in the first place.
SECRETS = re.compile(r"eyJ[\w-]+\.[\w-]+\.[\w-]*|\bdv[ar]_[\w-]+|(?i:bearer)\s+\S+")
PHONES = re.compile(r"(?<![\w+-])(?:\+\d{7,15}|\d{10,15})(?![\w-])")


def mask(value: str) -> str:
    value = SECRETS.sub("[secret]", value)
    return PHONES.sub(lambda phone: "*" * (len(phone[0]) - 2) + phone[0][-2:], value)


def describe_exception(error: BaseException) -> dict[str, Any]:
    frames = traceback.extract_tb(error.__traceback__)
    described: dict[str, Any] = {
        "type": type(error).__name__,
        "frames": [f"{frame.filename}:{frame.lineno} {frame.name}" for frame in frames],
    }
    if isinstance(error, DBAPIError):
        described["sqlstate"] = getattr(error.orig, "sqlstate", None)
        diagnostics = getattr(error.orig, "diag", None)
        described["constraint"] = getattr(diagnostics, "constraint_name", None)
    cause = error.__cause__ or error.__context__
    if cause is not None:
        described["cause"] = type(cause).__name__
    return described


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        entry = {
            "time": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": mask(record.getMessage()),
            "request_id": request_id.get(),
        }
        for key, value in getattr(record, "fields", {}).items():
            entry[key] = mask(value) if isinstance(value, str) else value
        if record.exc_info and record.exc_info[1]:
            entry["exception"] = describe_exception(record.exc_info[1])
        return json.dumps(entry, default=str)


def configure_logging() -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(logging.INFO)
    for name in ("uvicorn", "uvicorn.error"):
        logging.getLogger(name).handlers = []
        logging.getLogger(name).propagate = True
    # Replaced by RequestLog; uvicorn's version includes query strings.
    access = logging.getLogger("uvicorn.access")
    access.handlers, access.propagate = [], False


class RequestLog:
    """Gives each request an ID, logs its outcome, and turns crashes into a plain 500."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        current = str(uuid.uuid4())
        reset = request_id.set(current)
        started, status = time.perf_counter(), None

        async def send_with_id(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                message["headers"] = [
                    *message.get("headers", []),
                    (b"x-request-id", current.encode()),
                ]
            await send(message)

        try:
            await self.app(scope, receive, send_with_id)
        except Exception:
            logger.exception("unhandled error")
            if status is not None:
                raise  # too late to answer; the server closes the connection
            response = JSONResponse({"detail": "internal server error"}, status_code=500)
            await response(scope, receive, send_with_id)
        finally:
            fields = {
                "method": scope["method"],
                # The template, such as /clinics/{clinic_id}/slots; None if nothing matched.
                "route": getattr(scope.get("route"), "path", None),
                "status": status,
                "duration_ms": round((time.perf_counter() - started) * 1000, 1),
                **scope.get("state", {}).get("log_fields", {}),
            }
            logger.info("request", extra={"fields": fields})
            request_id.reset(reset)


def install_validation_handler(app: FastAPI) -> None:
    """The default 422 response repeats the input, which may be a password."""

    @app.exception_handler(RequestValidationError)
    def handle(_: Request, error: RequestValidationError) -> JSONResponse:
        detail = [{key: item[key] for key in ("type", "loc", "msg")} for item in error.errors()]
        return JSONResponse({"detail": detail}, status_code=422)
