"""
main.py — FastAPI application entrypoint.

Responsibilities:
- Lifespan: connect/disconnect MongoDB, start session cleanup background task.
- Middleware: CORS for browser requests, request ID logging.
- Routers: audio (WebSocket + processing) and listings (REST CRUD).
- Health endpoint: for Nginx upstream checks.

Observability:
- structlog is configured for JSON structured logs in production.
- Every request gets a unique request_id header for distributed tracing.
"""
import asyncio
import logging
import uuid
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.config import settings
from app.db.mongodb import connect_db, close_db
from app.routers import audio, listings
from app.services.session_manager import cleanup_expired_sessions

# ─── Structured Logging ───────────────────────────────────────────────────────
# JSON logs in production for log aggregation (Datadog, CloudWatch, etc.)
structlog.configure(
    wrapper_class=structlog.make_filtering_bound_logger(logging.INFO),
    processors=[
        structlog.contextvars.merge_contextvars,
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.JSONRenderer(),
    ],
)
log = structlog.get_logger()


# ─── Lifespan (startup / shutdown) ───────────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Startup:
      1. Connect to MongoDB and ensure indexes.
      2. Launch background session-cleanup task.
    Shutdown:
      1. Cancel cleanup task.
      2. Close MongoDB connection pool.
    """
    log.info("Starting up Voice Real Estate API", env=settings.APP_ENV)
    await connect_db()

    # Background task that auto-cancels stale confirmation sessions
    cleanup_task = asyncio.create_task(cleanup_expired_sessions())
    log.info("Session cleanup task scheduled")

    yield  # ← application runs here

    log.info("Shutting down")
    cleanup_task.cancel()
    try:
        await cleanup_task
    except asyncio.CancelledError:
        pass
    await close_db()


# ─── App Instance ─────────────────────────────────────────────────────────────
app = FastAPI(
    title="Voice-First Real Estate CRUD API",
    version="1.0.0",
    description=(
        "Voice-driven real estate listing management system. "
        "Audio → Groq STT → LLM parsing → Confidence scoring → "
        "MongoDB CRUD → WebSocket talk-back."
    ),
    lifespan=lifespan,
    # Disable docs in production if needed
    docs_url="/docs" if settings.APP_ENV != "production" else None,
    redoc_url=None,
)


# ─── CORS ─────────────────────────────────────────────────────────────────────
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.BACKEND_CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ─── Request ID Middleware ────────────────────────────────────────────────────
@app.middleware("http")
async def add_request_id(request: Request, call_next):
    """
    Inject a unique request ID into each request for distributed tracing.
    The ID is echoed back in the response header and bound to structlog context.
    """
    request_id = request.headers.get("X-Request-ID", str(uuid.uuid4()))
    structlog.contextvars.bind_contextvars(request_id=request_id)
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    structlog.contextvars.clear_contextvars()
    return response


# ─── Global Exception Handler ─────────────────────────────────────────────────
@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    log.exception("Unhandled exception", path=request.url.path, error=str(exc))
    return JSONResponse(
        status_code=500,
        content={"detail": "Internal server error. Please try again."},
    )


# ─── Routers ─────────────────────────────────────────────────────────────────
app.include_router(audio.router)
app.include_router(listings.router)


# ─── Health Check ─────────────────────────────────────────────────────────────
@app.get("/health", tags=["health"])
async def health():
    """
    Nginx upstream health probe.
    Returns 200 when the application is alive and MongoDB is reachable.
    """
    from app.db.mongodb import mongodb
    try:
        await mongodb.client.admin.command("ping")
        db_ok = True
    except Exception:
        db_ok = False
    return {"status": "healthy" if db_ok else "degraded", "db": db_ok}
