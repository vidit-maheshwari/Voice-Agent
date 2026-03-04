"""
audio.py — Audio upload endpoint + WebSocket handler + full CRUD state machine.

Entity Disambiguation Update:
  All state-machine handlers now use ID-first resolution via resolve_listing().
  Talk-backs include the listing ID so users can reference listings by ID
  instead of re-speaking the full name.

State Machine Flow:
  INCOMING AUDIO
      │
      ▼
  [STT] Whisper transcript
      │
      ▼
  [LLM] Parse → LLMResponse  (now extracts listing_id from speech like "Update L101")
      │
      ├─ confidence < threshold → TALK-BACK "please repeat"
      │
      ├─ awaiting_confirmation == True
      │     ├─ intent=YES → execute pending op (UPDATE by ID) → clear session
      │     ├─ intent=NO  → cancel → clear session
      │     └─ unclear    → ask again
      │
      ├─ operation = CREATE
      │     ├─ name not in DB → CREATE → success talk-back (includes new ID e.g. "L001")
      │     └─ name in DB     → store pending (with existing_id), set awaiting=True
      │                         → "DLF Midtown (ID: L001) already exists. Update it?"
      │
      ├─ operation = UPDATE → resolve by ID first, then name → UPDATE → talk-back
      ├─ operation = DELETE → resolve by ID first, then name → DELETE → talk-back
      ├─ operation = READ   → list all with IDs → talk-back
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
    get_listing_by_name, list_listings, resolve_listing,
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

    async def broadcast(self, payload: dict):
        """Send JSON payload to ALL active WebSockets (broadly notifying everyone)."""
        tasks = [ws.send_json(payload) for ws in self.active.values()]
        if tasks:
            results = await asyncio.gather(*tasks, return_exceptions=True)
            for res in results:
                if isinstance(res, Exception):
                    log.error("Broadcast task failed", error=str(res))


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
        while True:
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
    """Push updated listings to ALL connected frontends after any mutation."""
    listings = await list_listings(db)
    # Broadcast ensures that multiple open tabs or windows stay in sync
    await manager.broadcast({"type": "listings_update", "listings": listings})


# ─── State Machine ────────────────────────────────────────────────────────────

async def _handle_confirmation_flow(
    session_id: str, parsed: LLMResponse, db: AsyncIOMotorDatabase
) -> str:
    """
    Handle responses when awaiting_confirmation=True.
    Uses ID-based update when the original conflict stored an ID.
    Returns the talk-back message.
    """
    session = await session_manager.get_session(session_id)
    intent = parsed.confirmation_intent  # YES | NO | NULL

    if intent == "YES":
        pending = session.pending_operation
        update_data = ListingUpdate(
            price=pending.data.price,
            size=pending.data.size,
            status=pending.data.status,
            notes=pending.data.notes,
        )
        try:
            # Prefer ID-based update — unambiguous even if name changed
            updated = await update_listing(
                db, update_data,
                listing_id=pending.original_id,
                name=pending.original_name if not pending.original_id else None,
            )
            await session_manager.clear_session(session_id)
            await _push_listings(session_id, db)
            updated_name = updated.get("name", pending.original_name)
            updated_lid  = updated.get("listing_id", "")
            id_part   = f" ({updated_lid})" if updated_lid else ""
            price_part = f" at {updated.get('price')}" if updated.get("price") else ""
            return f"Updated listing {updated_name}{id_part}{price_part} successfully."
        except ListingNotFoundError:
            await session_manager.clear_session(session_id)
            return f"Could not find listing {pending.original_name} to update."

    elif intent == "NO":
        await session_manager.clear_session(session_id)
        return "Okay, I have cancelled the operation."

    else:
        # Unclear — ask again, reminding them of the ID for easier confirmation
        pending = session.pending_operation if session else None
        name = pending.original_name if pending else "the listing"
        existing_id = pending.original_id if pending else None
        id_hint = f" (ID: {existing_id})" if existing_id else ""
        return (
            f"I didn't catch that. A listing named {name}{id_hint} already exists. "
            f"Do you want to update it instead? Say yes or no."
        )


async def _handle_create(
    session_id: str, parsed: LLMResponse, db: AsyncIOMotorDatabase
) -> str:
    """
    CREATE flow with pre-mutation DB existence check.
    On success, talk-back includes the new listing ID.
    On conflict, talk-back includes the existing listing's ID for reference.
    Returns the talk-back message.
    """
    name = parsed.data.name
    if not name:
        return "I could not determine the listing name. Please repeat with the name clearly."

    # Pre-mutation check — query before writing
    existing = await get_listing_by_name(db, name)
    if existing:
        existing_id = existing.get("listing_id", "")
        id_hint = f" (ID: {existing_id})" if existing_id else ""
        # CONFLICT: store pending op (with existing ID) and await confirmation
        pending = PendingOperation(
            type="CREATE",
            data=parsed.data,
            original_name=name,
            original_id=existing_id or None,
        )
        await session_manager.set_pending_operation(session_id, pending)
        return (
            f"A listing named {name}{id_hint} already exists. "
            f"Do you want to update it instead? Say yes or no."
        )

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
        new_id     = created.get("listing_id", "")
        id_part    = f" with ID {new_id}" if new_id else ""
        price_part = f" priced at {created.get('price')}" if created.get("price") else ""
        return f"Successfully created listing {name}{id_part}{price_part}."
    except DuplicateListingError:
        # Race condition fallback — another request snuck in between check and write
        existing = await get_listing_by_name(db, name)
        existing_id = existing.get("listing_id", "") if existing else ""
        id_hint = f" (ID: {existing_id})" if existing_id else ""
        pending = PendingOperation(
            type="CREATE", data=parsed.data,
            original_name=name, original_id=existing_id or None
        )
        await session_manager.set_pending_operation(session_id, pending)
        return (
            f"A listing named {name}{id_hint} was just created by another request. "
            f"Do you want to update it instead? Say yes or no."
        )


async def _handle_update(
    session_id: str, parsed: LLMResponse, db: AsyncIOMotorDatabase
) -> str:
    """
    UPDATE flow with ID-first disambiguation.
    If the user said "Update L101 to 8 crore", we use listing_id=L101.
    Falls back to name-based lookup if no ID was extracted.
    Returns the talk-back message.
    """
    listing_id = parsed.data.listing_id
    name       = parsed.data.name

    if not listing_id and not name:
        return (
            "I could not determine which listing to update. "
            "Please include the listing name or its ID (e.g. say 'Update L101 to 8 crore')."
        )

    update_data = ListingUpdate(
        price=parsed.data.price,
        size=parsed.data.size,
        status=parsed.data.status,
        notes=parsed.data.notes,
    )
    try:
        updated = await update_listing(db, update_data, listing_id=listing_id, name=name)
        await _push_listings(session_id, db)
        updated_name = updated.get("name", name or listing_id)
        updated_lid  = updated.get("listing_id", "")
        id_part    = f" ({updated_lid})" if updated_lid else ""
        price_part = f" priced at {updated.get('price')}" if updated.get("price") else ""
        return f"Successfully updated {updated_name}{id_part}{price_part}."
    except ListingNotFoundError:
        if listing_id:
            return (
                f"No listing with ID {listing_id} was found. "
                f"Say 'show listings' to hear all IDs."
            )
        return f"No listing named {name} was found. Would you like to create it instead?"


async def _handle_delete(
    session_id: str, parsed: LLMResponse, db: AsyncIOMotorDatabase
) -> str:
    """
    DELETE flow with ID-first disambiguation.
    Returns the talk-back message.
    """
    listing_id = parsed.data.listing_id
    name       = parsed.data.name

    if not listing_id and not name:
        return (
            "I could not determine which listing to delete. "
            "Please include the listing name or its ID."
        )
    try:
        deleted = await delete_listing(db, listing_id=listing_id, name=name)
        await _push_listings(session_id, db)
        deleted_name = deleted.get("name", name or listing_id)
        deleted_lid  = deleted.get("listing_id", "")
        id_part = f" ({deleted_lid})" if deleted_lid else ""
        return f"Successfully deleted listing {deleted_name}{id_part}."
    except ListingNotFoundError:
        if listing_id:
            return f"No listing with ID {listing_id} was found."
        return f"No listing named {name} was found."


async def _handle_read(
    session_id: str, db: AsyncIOMotorDatabase
) -> str:
    """
    READ flow — lists all listings with their IDs for easier future reference.
    """
    listings = await list_listings(db)
    await _push_listings(session_id, db)
    if not listings:
        return "There are no listings in the system right now."
    # Build readable list: "L001 DLF Midtown, L002 Prestige Tower, ..."
    items = [
        f"{l.get('listing_id', '?')} {l['name']}"
        for l in listings[:5]
    ]
    names  = ", ".join(items)
    suffix = f" and {len(listings) - 5} more" if len(listings) > 5 else ""
    return f"Here are your listings: {names}{suffix}. You can say the ID to update or delete."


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
            "listing_id": parsed.data.listing_id,  # Let UI know if an ID was extracted
        })

        # ── Step 3: Confidence Check ──────────────────────────────────────────
        if not parsed.is_high_confidence(settings.CONFIDENCE_THRESHOLD):
            log.info("Low confidence", confidence=parsed.confidence, transcript=transcript)
            await _speak(session_id, "I'm not confident about that request. Could you please repeat?")
            return

        # ── Step 4: State Machine ─────────────────────────────────────────────
        session = await session_manager.get_session(session_id)
        if not session:
            session_id = await session_manager.create_session()

        if session.awaiting_confirmation:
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
            talk_back = "There is no pending operation to confirm."

        else:  # UNKNOWN
            talk_back = (
                "I'm not sure what you'd like to do. "
                "You can say: create, update L101, delete L102, or show listings."
            )

    except Exception as exc:
        log.exception("Unhandled error in audio pipeline", session_id=session_id, error=str(exc))
        talk_back = "An unexpected error occurred. Please try again."

    finally:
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
    session = await session_manager.get_session(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found. Please refresh.")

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
