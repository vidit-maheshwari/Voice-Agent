"""
crud_service.py — MongoDB CRUD operations for real estate listings.

Entity Disambiguation Update:
- Every listing now gets an auto-generated sequential ID (L001, L002, …)
  stored in `listing_id`. This allows users to say "Update L101" instead of
  having to repeat the full listing name exactly.
- `resolve_listing()` tries listing_id first, falls back to name.
- `update_listing()` and `delete_listing()` accept keyword-only
  `listing_id` or `name` — listing_id takes precedence when both are supplied.

Design decisions:
- ID counter uses MongoDB findAndModify (atomic increment) on a `counters`
  collection. This is race-condition safe across multiple backend instances.
- All functions are async (Motor) and accept the DB handle as a parameter
  (dependency-injected from request context — no global state).
- `updated_at` is always refreshed for atomicity.
- Duplicate key errors (code 11000) are caught and returned as structured errors
  rather than letting 500s propagate.
"""
from datetime import datetime
from typing import Optional, List
from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorDatabase
import pymongo.errors
import structlog

from app.models.listing import ListingCreate, ListingUpdate

log = structlog.get_logger()


class DuplicateListingError(Exception):
    """Raised when a CREATE would violate the unique name index."""


class ListingNotFoundError(Exception):
    """Raised when an UPDATE or DELETE targets a non-existent listing."""


def _serialize(doc: dict) -> dict:
    """Convert ObjectId to string for JSON serialisation."""
    if doc and "_id" in doc:
        doc["_id"] = str(doc["_id"])
    return doc


# ─── Sequential ID Generator ──────────────────────────────────────────────────

async def get_next_listing_id(db: AsyncIOMotorDatabase) -> str:
    """
    Atomically increment the listing_id counter and return the next ID.
    Uses MongoDB findAndModify (find_one_and_update) for race-safe sequential IDs.
    Format: L001, L002, … L999, L1000 (no zero-padding beyond 3 digits).
    """
    result = await db.counters.find_one_and_update(
        {"_id": "listing_id"},
        {"$inc": {"seq": 1}},
        upsert=True,
        return_document=True,   # Return the UPDATED document (post-increment)
    )
    seq = result["seq"]
    # Zero-pad to 3 digits for seq ≤ 999, raw number for larger values
    return f"L{seq:03d}" if seq <= 999 else f"L{seq}"


# ─── Lookup Helpers ───────────────────────────────────────────────────────────

async def get_listing_by_id(db: AsyncIOMotorDatabase, listing_id: str) -> Optional[dict]:
    """
    Find a listing by its short human-friendly ID (e.g. "L101").
    Case-insensitive: normalizes to uppercase before querying.
    Returns the document dict or None.
    """
    doc = await db.listings.find_one({"listing_id": listing_id.upper().strip()})
    return _serialize(doc) if doc else None


async def get_listing_by_name(db: AsyncIOMotorDatabase, name: str) -> Optional[dict]:
    """
    Check existence by name (case-sensitive, as stored).
    Returns the document dict or None.
    """
    doc = await db.listings.find_one({"name": name})
    return _serialize(doc) if doc else None


async def resolve_listing(
    db: AsyncIOMotorDatabase,
    listing_id: Optional[str],
    name: Optional[str],
) -> Optional[dict]:
    """
    Resolve a listing using ID-first strategy:
      1. If listing_id provided → look up by ID (exact, unambiguous)
      2. Else if name provided  → look up by name
      3. Else                   → return None

    This is the core of the disambiguation fix: an explicit ID always wins
    over a potentially fuzzy name match.
    """
    if listing_id:
        return await get_listing_by_id(db, listing_id)
    if name:
        return await get_listing_by_name(db, name)
    return None


async def list_listings(db: AsyncIOMotorDatabase) -> List[dict]:
    """Return all listings sorted by creation date descending."""
    cursor = db.listings.find({}).sort("created_at", -1)
    return [_serialize(doc) async for doc in cursor]


# ─── Write Operations ─────────────────────────────────────────────────────────

async def create_listing(db: AsyncIOMotorDatabase, data: ListingCreate) -> dict:
    """
    Insert a new listing with an auto-generated sequential listing_id.
    Raises DuplicateListingError if a listing with the same name already exists.
    """
    now = datetime.utcnow()
    listing_id = await get_next_listing_id(db)

    doc = {
        "listing_id": listing_id,
        "name": data.name,
        "price": data.price,
        "size": data.size,
        "status": data.status,
        "notes": data.notes,
        "created_at": now,
        "updated_at": now,
    }
    try:
        result = await db.listings.insert_one(doc)
        doc["_id"] = str(result.inserted_id)
        log.info("Listing created", name=data.name, listing_id=listing_id, id=doc["_id"])
        return doc
    except pymongo.errors.DuplicateKeyError:
        raise DuplicateListingError(f"Listing '{data.name}' already exists")


async def update_listing(
    db: AsyncIOMotorDatabase,
    data: ListingUpdate,
    *,
    listing_id: Optional[str] = None,
    name: Optional[str] = None,
) -> dict:
    """
    Update fields on an existing listing.

    ID-first resolution: if listing_id is supplied it takes precedence over name.
    Only non-None fields in `data` are updated (partial update / PATCH semantics).
    Raises ListingNotFoundError if no document matches.
    """
    if not listing_id and not name:
        raise ListingNotFoundError("No listing identifier provided (need listing_id or name)")

    # Build the MongoDB filter — prefer ID-based lookup
    filter_ = (
        {"listing_id": listing_id.upper().strip()}
        if listing_id
        else {"name": name}
    )

    update_fields = {k: v for k, v in data.model_dump().items() if v is not None}
    if not update_fields:
        # Nothing to update — fetch and return current state as-is
        doc = await db.listings.find_one(filter_)
        if not doc:
            id_label = listing_id or name
            raise ListingNotFoundError(f"Listing '{id_label}' not found")
        return _serialize(doc)

    update_fields["updated_at"] = datetime.utcnow()
    result = await db.listings.find_one_and_update(
        filter_,
        {"$set": update_fields},
        return_document=True,   # Return the updated document
    )
    if not result:
        id_label = listing_id or name
        raise ListingNotFoundError(f"Listing '{id_label}' not found")

    log.info("Listing updated", filter=filter_, fields=list(update_fields.keys()))
    return _serialize(result)


async def delete_listing(
    db: AsyncIOMotorDatabase,
    *,
    listing_id: Optional[str] = None,
    name: Optional[str] = None,
) -> dict:
    """
    Delete a listing by ID (preferred) or name.
    Raises ListingNotFoundError if no document matches.
    """
    if not listing_id and not name:
        raise ListingNotFoundError("No listing identifier provided (need listing_id or name)")

    filter_ = (
        {"listing_id": listing_id.upper().strip()}
        if listing_id
        else {"name": name}
    )

    result = await db.listings.find_one_and_delete(filter_)
    if not result:
        id_label = listing_id or name
        raise ListingNotFoundError(f"Listing '{id_label}' not found")

    log.info("Listing deleted", filter=filter_)
    return _serialize(result)
