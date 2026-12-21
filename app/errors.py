import math
from collections.abc import Iterator
from contextlib import AbstractContextManager, contextmanager
from datetime import timedelta

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError


class DomainError(Exception):
    status_code = 400
    headers: dict[str, str] | None = None


class Unauthorized(DomainError):
    status_code = 401
    headers = {"WWW-Authenticate": "Bearer"}


class Forbidden(DomainError):
    status_code = 403


class NotFound(DomainError):
    status_code = 404


class Conflict(DomainError):
    status_code = 409


class Invalid(DomainError):
    status_code = 422


class TooManyRequests(DomainError):
    status_code = 429

    def __init__(self, message: str, retry_after: timedelta) -> None:
        super().__init__(message)
        self.headers = {"Retry-After": str(math.ceil(retry_after.total_seconds()))}


def install_error_handler(app: FastAPI) -> None:
    @app.exception_handler(DomainError)
    def handle(_: Request, error: DomainError) -> JSONResponse:
        return JSONResponse(
            {"detail": str(error)}, status_code=error.status_code, headers=error.headers
        )


@contextmanager
def constraint_as_conflict(constraint: str, message: str) -> Iterator[None]:
    try:
        yield
    except IntegrityError as error:
        if error.orig.diag.constraint_name == constraint:
            raise Conflict(message) from error
        raise


def overlap_as_conflict() -> AbstractContextManager[None]:
    return constraint_as_conflict(
        "ex_slots_no_overlap", "slot overlaps another slot for this doctor"
    )
