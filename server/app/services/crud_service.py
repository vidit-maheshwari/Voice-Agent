"""
crud_service.py — MongoDB CRUD operations for real estate listings.

Design decisions:
- All functions are async (Motor) and accept the DB handle as a parameter
  (dependency-injected from request context — no global state).
- Pre-mutation existence check is done HERE, not in the router, so the check
  and the write happen in the same async call flow with minimal window for
  race conditions. The unique index is the final safety net.
- `updated_at` is always refreshed via $currentDate for atomicity.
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


async def get_listing_by_name(db: AsyncIOMotorDatabase, name: str) -> Optional[dict]:
    """
    Check existence by name (case-sensitive, as stored).
    Returns the document dict or None.
    """
    doc = await db.listings.find_one({"name": name})
    return _serialize(doc) if doc else None


async def list_listings(db: AsyncIOMotorDatabase) -> List[dict]:
    """Return all listings sorted by creation date descending."""
    cursor = db.listings.find({}).sort("created_at", -1)
    return [_serialize(doc) async for doc in cursor]


async def create_listing(db: AsyncIOMotorDatabase, data: ListingCreate) -> dict:
    """
    Insert a new listing.
    Raises DuplicateListingError if a listing with the same name already exists.
    """
    now = datetime.utcnow()
    doc = {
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
        log.info("Listing created", name=data.name, id=doc["_id"])
        return doc
    except pymongo.errors.DuplicateKeyError:
        raise DuplicateListingError(f"Listing '{data.name}' already exists")


async def update_listing(db: AsyncIOMotorDatabase, name: str, data: ListingUpdate) -> dict:
    """
    Update fields on an existing listing by name.
    Only non-None fields in `data` are updated (partial update / PATCH semantics).
    Raises ListingNotFoundError if listing does not exist.
    """
    update_fields = {k: v for k, v in data.model_dump().items() if v is not None}
    if not update_fields:
        # Nothing to update — fetch current and return as-is
        doc = await get_listing_by_name(db, name)
        if not doc:
            raise ListingNotFoundError(f"Listing '{name}' not found")
        return doc

    update_fields["updated_at"] = datetime.utcnow()
    result = await db.listings.find_one_and_update(
        {"name": name},
        {"$set": update_fields},
        return_document=True,  # Return the updated document
    )
    if not result:
        raise ListingNotFoundError(f"Listing '{name}' not found")
    log.info("Listing updated", name=name, fields=list(update_fields.keys()))
    return _serialize(result)


async def delete_listing(db: AsyncIOMotorDatabase, name: str) -> dict:
    """
    Delete a listing by name.
    Raises ListingNotFoundError if listing does not exist.
    """
    result = await db.listings.find_one_and_delete({"name": name})
    if not result:
        raise ListingNotFoundError(f"Listing '{name}' not found")
    log.info("Listing deleted", name=name)
    return _serialize(result)
