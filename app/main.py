from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import anyio.to_thread
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app import blocks, bookings, rules, slots
from app.config import check_settings, settings
from app.db import SessionDep
from app.errors import install_error_handler


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    anyio.to_thread.current_default_thread_limiter().total_tokens = settings.db_pool_size
    yield


check_settings(settings)

DOCS_OFF = {"openapi_url": None, "docs_url": None, "redoc_url": None}
app = FastAPI(
    title="Dental booking API", lifespan=lifespan, **(DOCS_OFF if settings.is_production else {})
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)
install_error_handler(app)
app.include_router(slots.router)
app.include_router(rules.router)
app.include_router(blocks.router)
app.include_router(bookings.router)


@app.get("/health")
def health(session: SessionDep) -> dict[str, str]:
    session.execute(text("SELECT 1"))
    return {"status": "ok"}
