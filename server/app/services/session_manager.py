"""
session_manager.py — In-memory conversational session state with async locks.

Design decisions:
- Sessions are keyed by WebSocket session_id (UUID generated per connection).
- asyncio.Lock per session prevents concurrent mutation under Python's async concurrency.
- A background cleanup task evicts stale awaiting-confirmation sessions to prevent leaks.

Production upgrade path (Redis):
  Replace _sessions dict with Redis JSON commands:
    await redis.json().set(f"session:{sid}", "$", state.model_dump())
    state = SessionState(**await redis.json().get(f"session:{sid}"))
  This removes the single-node limitation and allows Nginx sticky sessions to be
  dropped, enabling true horizontal scaling. TTL is set via Redis EXPIRE.
"""
import asyncio
import uuid
from datetime import datetime, timedelta
from typing import Dict, Optional
import structlog

from app.models.listing import SessionState, PendingOperation
from app.config import settings

log = structlog.get_logger()

# In-memory store: session_id → (state, asyncio.Lock)
# Lock granularity = per session, so sessions don't block each other
_sessions: Dict[str, tuple[SessionState, asyncio.Lock]] = {}
_store_lock = asyncio.Lock()  # Protects dict mutation (add/remove sessions)


async def create_session() -> str:
    """
    Create a new session, return its ID.
    Call this when a WebSocket connection is established.
    """
    session_id = str(uuid.uuid4())
    state = SessionState(session_id=session_id)
    async with _store_lock:
        _sessions[session_id] = (state, asyncio.Lock())
    log.info("Session created", session_id=session_id)
    return session_id


async def get_session(session_id: str) -> Optional[SessionState]:
    """Return the session state, or None if not found."""
    entry = _sessions.get(session_id)
    return entry[0] if entry else None


async def acquire_session_lock(session_id: str) -> asyncio.Lock:
    """
    Return the per-session lock so callers can use `async with`.
    Ensures only one coroutine modifies a session at a time.
    """
    entry = _sessions.get(session_id)
    if not entry:
        raise KeyError(f"Session {session_id} not found")
    return entry[1]


async def set_pending_operation(session_id: str, op: PendingOperation) -> None:
    """Mark a session as awaiting confirmation for a pending operation."""
    lock = await acquire_session_lock(session_id)
    async with lock:
        state, _ = _sessions[session_id]
        state.set_pending(op)
    log.info("Session pending op set", session_id=session_id, op_type=op.type, name=op.original_name)


async def clear_session(session_id: str) -> None:
    """Clear pending operation after confirmation or cancellation."""
    lock = await acquire_session_lock(session_id)
    async with lock:
        state, _ = _sessions[session_id]
        state.clear()
    log.info("Session cleared", session_id=session_id)


async def remove_session(session_id: str) -> None:
    """Remove session entirely when WebSocket disconnects."""
    async with _store_lock:
        _sessions.pop(session_id, None)
    log.info("Session removed", session_id=session_id)


async def cleanup_expired_sessions() -> None:
    """
    Background task: sweep sessions that have been awaiting confirmation
    longer than CONFIRMATION_TIMEOUT_SECS. Runs indefinitely.

    This prevents memory leaks when users drop the connection mid-confirmation.
    """
    log.info("Session cleanup task started")
    timeout = timedelta(seconds=settings.CONFIRMATION_TIMEOUT_SECS)
    while True:
        await asyncio.sleep(30)  # Check every 30 seconds
        now = datetime.utcnow()
        expired = []
        async with _store_lock:
            for sid, (state, _) in _sessions.items():
                if state.awaiting_confirmation and (now - state.last_activity) > timeout:
                    expired.append(sid)
            for sid in expired:
                _sessions.pop(sid, None)
        if expired:
            log.warning("Auto-expired stale sessions", count=len(expired), session_ids=expired)
