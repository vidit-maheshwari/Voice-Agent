"""
audio.py — Audio upload endpoint + WebSocket handler + full CRUD state machine.

This is the heart of the system. It implements:
1. POST /audio/process — Receives audio blob, runs STT → LLM → state machine
2. GET  /ws/{session_id} — WebSocket for real-time talk-back to the browser

State Machine Flow:
  INCOMING AUDIO
      │
      ▼
  [STT] Whisper transcript
      │
      ▼
  [LLM] Parse → LLMResponse
      │
      ├─ confidence < threshold → TALK-BACK "please repeat"
      │
      ├─ awaiting_confirmation == True
      │     ├─ intent=YES → execute pending op (UPDATE) → clear session
      │     ├─ intent=NO  → cancel → clear session
      │     └─ unclear    → ask again
      │
      ├─ operation = CREATE
      │     ├─ name not in DB → CREATE → success talk-back
      │     └─ name in DB     → set pending, set awaiting_confirmation=True
      │                         → conflict talk-back → WAIT
      │
      ├─ operation = UPDATE → UPDATE → success talk-back
      ├─ operation = DELETE → DELETE → success talk-back
      ├─ operation = READ   → fetch all → list talk-back
      └─ operation = UNKNOWN → clarification talk-back
"""
import json
import asyncio
import structlog
from fastapi import APIRouter, UploadFile, File, WebSocket, WebSocketDisconnect, Depends, BackgroundTasks, HTTPException
from fastapi.responses import JSONResponse
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.db.mongodb import get_db
from app.services.groq_service import transcribe_audio, GroqSTTError, GroqLLMError
from app.services.llm_parser import parse_transcript, LLMParseError
from app.services import session_manager
from app.services.crud_service import (
    create_listing, update_listing, delete_listing,
    get_listing_by_name, list_listings,
    DuplicateListingError, ListingNotFoundError,
)
from app.models.listing import ListingCreate, ListingUpdate, LLMResponse, PendingOperation
from app.config import settings

log = structlog.get_logger()
router = APIRouter(prefix="/audio", tags=["audio"])

# ─── WebSocket Manager ────────────────────────────────────────────────────────

class ConnectionManager:
    """
    Manages active WebSocket connections keyed by session_id.
    Thread-safe via asyncio (single-threaded event loop per worker).
    """
    def __init__(self):
        self.active: dict[str, WebSocket] = {}

    async def connect(self, session_id: str, ws: WebSocket):
        await ws.accept()
        self.active[session_id] = ws
        log.info("WebSocket connected", session_id=session_id)

    def disconnect(self, session_id: str):
        self.active.pop(session_id, None)
        log.info("WebSocket disconnected", session_id=session_id)

    async def send(self, session_id: str, payload: dict):
        """Send JSON payload to a specific session's WebSocket."""
        ws = self.active.get(session_id)
        if ws:
            try:
                await ws.send_json(payload)
            except Exception as exc:
                log.error("WebSocket send failed", session_id=session_id, error=str(exc))


manager = ConnectionManager()


# ─── WebSocket Endpoint ───────────────────────────────────────────────────────

@router.websocket("/ws/{session_id}")
async def websocket_endpoint(session_id: str, ws: WebSocket):
    """
    Persistent WebSocket connection per browser session.
    The frontend opens this on page load and keeps it open.
    All talk-back messages are pushed through here.
    """
    await manager.connect(session_id, ws)
    try:
        # Keep connection alive — ping/pong handled by starlette
        while True:
            # We receive keep-alive pings from the client
            data = await ws.receive_text()
            if data == "ping":
                await ws.send_text("pong")
    except WebSocketDisconnect:
        manager.disconnect(session_id)
        await session_manager.remove_session(session_id)


# ─── Talk-back Helpers ────────────────────────────────────────────────────────

async def _speak(session_id: str, message: str, event_type: str = "talkback", extra: dict = None):
    """
    Send a talk-back message to the frontend over WebSocket.
    The frontend's SpeechSynthesis API will speak it aloud.
    """
    payload = {"type": event_type, "message": message, **(extra or {})}
    await manager.send(session_id, payload)
    log.info("Talk-back sent", session_id=session_id, message=message[:80])


async def _push_listings(session_id: str, db: AsyncIOMotorDatabase):
    """Push updated listings to frontend after any mutation."""
    listings = await list_listings(db)
    await manager.send(session_id, {"type": "listings_update", "listings": listings})


# ─── State Machine ────────────────────────────────────────────────────────────

async def _handle_confirmation_flow(
    session_id: str, parsed: LLMResponse, db: AsyncIOMotorDatabase
) -> str:
    """
    Handle responses when awaiting_confirmation=True.
    Returns the talk-back message.
    """
    session = await session_manager.get_session(session_id)
    intent = parsed.confirmation_intent  # YES | NO | NULL

    if intent == "YES":
        # Convert the pending CREATE into an UPDATE
        pending = session.pending_operation
        update_data = ListingUpdate(
            price=pending.data.price,
            size=pending.data.size,
            status=pending.data.status,
            notes=pending.data.notes,
        )
        try:
            updated = await update_listing(db, pending.original_name, update_data)
            await session_manager.clear_session(session_id)
            await _push_listings(session_id, db)
            name = updated.get("name", pending.original_name)
            price_part = f" at {updated.get('price')}" if updated.get("price") else ""
            return f"Updated listing {name}{price_part} successfully."
        except ListingNotFoundError:
            await session_manager.clear_session(session_id)
            return f"Could not find listing {pending.original_name} to update."

    elif intent == "NO":
        await session_manager.clear_session(session_id)
        return "Okay, I have cancelled the operation."

    else:
        # Unclear — ask again
        name = session.pending_operation.original_name if session.pending_operation else "the listing"
        return f"I didn't catch that. A listing named {name} already exists. Do you want to update it instead? Say yes or no."


async def _handle_create(
    session_id: str, parsed: LLMResponse, db: AsyncIOMotorDatabase
) -> str:
    """
    CREATE flow with pre-mutation DB existence check.
    Returns the talk-back message.
    """
    name = parsed.data.name
    if not name:
        return "I could not determine the listing name. Please repeat with the name clearly."

    # Pre-mutation check — query before writing
    existing = await get_listing_by_name(db, name)
    if existing:
        # CONFLICT: store pending op, await confirmation
        pending = PendingOperation(
            type="CREATE",
            data=parsed.data,
            original_name=name,
        )
        await session_manager.set_pending_operation(session_id, pending)
        return f"A listing named {name} already exists. Do you want to update it instead?"

    # Clear path — create new listing
    listing_data = ListingCreate(
        name=name,
        price=parsed.data.price,
        size=parsed.data.size,
        status=parsed.data.status,
        notes=parsed.data.notes,
    )
    try:
        created = await create_listing(db, listing_data)
        await _push_listings(session_id, db)
        price_part = f" priced at {created.get('price')}" if created.get("price") else ""
        return f"Successfully created listing {name}{price_part}."
    except DuplicateListingError:
        # Race condition fallback — another request snuck in between check and write
        pending = PendingOperation(type="CREATE", data=parsed.data, original_name=name)
        await session_manager.set_pending_operation(session_id, pending)
        return f"A listing named {name} was just created by another request. Do you want to update it instead?"


async def _handle_update(
    session_id: str, parsed: LLMResponse, db: AsyncIOMotorDatabase
) -> str:
    name = parsed.data.name
    if not name:
        return "I could not determine which listing to update. Please include the listing name."
    update_data = ListingUpdate(
        price=parsed.data.price,
        size=parsed.data.size,
        status=parsed.data.status,
        notes=parsed.data.notes,
    )
    try:
        updated = await update_listing(db, name, update_data)
        await _push_listings(session_id, db)
        price_part = f" priced at {updated.get('price')}" if updated.get("price") else ""
        return f"Successfully updated listing {name}{price_part}."
    except ListingNotFoundError:
        return f"No listing named {name} was found. Would you like to create it instead?"


async def _handle_delete(
    session_id: str, parsed: LLMResponse, db: AsyncIOMotorDatabase
) -> str:
    name = parsed.data.name
    if not name:
        return "I could not determine which listing to delete. Please include the listing name."
    try:
        await delete_listing(db, name)
        await _push_listings(session_id, db)
        return f"Successfully deleted listing {name}."
    except ListingNotFoundError:
        return f"No listing named {name} was found."


async def _handle_read(
    session_id: str, db: AsyncIOMotorDatabase
) -> str:
    listings = await list_listings(db)
    await _push_listings(session_id, db)
    if not listings:
        return "There are no listings in the system right now."
    names = ", ".join(l["name"] for l in listings[:5])
    suffix = f" and {len(listings) - 5} more" if len(listings) > 5 else ""
    return f"Here are your listings: {names}{suffix}."


# ─── Core Processing Pipeline ─────────────────────────────────────────────────

async def _process_audio_pipeline(
    session_id: str,
    audio_bytes: bytes,
    filename: str,
    db: AsyncIOMotorDatabase,
):
    """
    Full async pipeline: STT → LLM → state machine → talk-back.
    Runs as a BackgroundTask so the HTTP response returns immediately (202).
    """
    talk_back = ""
    try:
        # ── Step 1: Speech-to-Text ──────────────────────────────────────────
        await _speak(session_id, "", event_type="status", extra={"status": "transcribing"})
        try:
            transcript = await transcribe_audio(audio_bytes, filename)
        except GroqSTTError as exc:
            log.error("STT failed", session_id=session_id, error=str(exc))
            await _speak(session_id, "Sorry, I could not understand the audio. Please try again.")
            return

        await manager.send(session_id, {"type": "transcript", "text": transcript})

        # ── Step 2: LLM Structured Parsing ───────────────────────────────────
        await _speak(session_id, "", event_type="status", extra={"status": "parsing"})
        try:
            parsed = await parse_transcript(transcript)
        except (LLMParseError, GroqLLMError) as exc:
            log.error("LLM parsing failed", session_id=session_id, error=str(exc))
            await _speak(session_id, "I had trouble understanding that request. Please try again.")
            return

        # Broadcast parsed metadata to frontend for display
        await manager.send(session_id, {
            "type": "parsed",
            "operation": parsed.operation,
            "confidence": parsed.confidence,
            "reasoning": parsed.reasoning,
        })

        # ── Step 3: Confidence Check ──────────────────────────────────────────
        if not parsed.is_high_confidence(settings.CONFIDENCE_THRESHOLD):
            log.info("Low confidence", confidence=parsed.confidence, transcript=transcript)
            await _speak(session_id, "I'm not confident about that request. Could you please repeat?")
            return

        # ── Step 4: State Machine ─────────────────────────────────────────────
        session = await session_manager.get_session(session_id)
        if not session:
            # Session expired — create a fresh one
            session_id = await session_manager.create_session()

        if session.awaiting_confirmation:
            # We are in confirmation flow
            talk_back = await _handle_confirmation_flow(session_id, parsed, db)

        elif parsed.operation == "CREATE":
            talk_back = await _handle_create(session_id, parsed, db)

        elif parsed.operation == "UPDATE":
            talk_back = await _handle_update(session_id, parsed, db)

        elif parsed.operation == "DELETE":
            talk_back = await _handle_delete(session_id, parsed, db)

        elif parsed.operation == "READ":
            talk_back = await _handle_read(session_id, db)

        elif parsed.operation == "CONFIRMATION":
            # Confirmation occurred but we weren't awaiting one — edge case
            talk_back = "There is no pending operation to confirm."

        else:  # UNKNOWN
            talk_back = "I'm not sure what you'd like to do. You can say: create, update, delete, or show listings."

    except Exception as exc:
        log.exception("Unhandled error in audio pipeline", session_id=session_id, error=str(exc))
        talk_back = "An unexpected error occurred. Please try again."

    finally:
        # ALWAYS send a talk-back — never fail silently
        if talk_back:
            await _speak(session_id, talk_back)
        await _speak(session_id, "", event_type="status", extra={"status": "ready"})


# ─── HTTP Endpoint ────────────────────────────────────────────────────────────

@router.post("/process/{session_id}", status_code=202)
async def process_audio(
    session_id: str,
    background_tasks: BackgroundTasks,
    audio: UploadFile = File(..., description="Audio blob from browser MediaRecorder"),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    """
    Accepts an audio file and schedules async processing via BackgroundTasks.
    Returns 202 immediately so the browser is not blocked.
    Talk-back is sent over WebSocket asynchronously.
    """
    # Validate session exists
    session = await session_manager.get_session(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found. Please refresh.")

    # Read audio bytes — file size guard (max 10MB)
    audio_bytes = await audio.read()
    if len(audio_bytes) > 10 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Audio file too large (max 10MB)")
    if len(audio_bytes) < 100:
        raise HTTPException(status_code=400, detail="Audio file too small — recording may have failed")

    filename = audio.filename or "audio.webm"
    background_tasks.add_task(_process_audio_pipeline, session_id, audio_bytes, filename, db)

    return {"status": "processing", "session_id": session_id}


@router.post("/session/create")
async def create_session():
    """Create a new session and return the session_id. Called by frontend on load."""
    session_id = await session_manager.create_session()
    return {"session_id": session_id}
