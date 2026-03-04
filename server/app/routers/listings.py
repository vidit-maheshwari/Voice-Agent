"""
listings.py — REST CRUD endpoints for direct programmatic access.
These complement the voice interface for admin/debug use.

Entity Disambiguation Update:
- Added GET/PATCH/DELETE endpoints that accept a listing_id (e.g. L101).
- Existing name-based endpoints remain for backward compatibility.
"""
from fastapi import APIRouter, Depends, HTTPException
from motor.motor_asyncio import AsyncIOMotorDatabase
from typing import List

from app.db.mongodb import get_db
from app.models.listing import ListingCreate, ListingUpdate
from app.services.crud_service import (
    create_listing, update_listing, delete_listing,
    get_listing_by_name, get_listing_by_id, list_listings,
    DuplicateListingError, ListingNotFoundError,
)

router = APIRouter(prefix="/listings", tags=["listings"])


# ─── Read ──────────────────────────────────────────────────────────────────────

@router.get("/", summary="Get all listings")
async def get_all_listings(db: AsyncIOMotorDatabase = Depends(get_db)):
    return await list_listings(db)


@router.get("/by-id/{listing_id}", summary="Get listing by short ID (e.g. L101)")
async def get_listing_by_short_id(listing_id: str, db: AsyncIOMotorDatabase = Depends(get_db)):
    listing = await get_listing_by_id(db, listing_id)
    if not listing:
        raise HTTPException(status_code=404, detail=f"Listing ID '{listing_id}' not found")
    return listing


@router.get("/{name}", summary="Get listing by name")
async def get_listing(name: str, db: AsyncIOMotorDatabase = Depends(get_db)):
    listing = await get_listing_by_name(db, name)
    if not listing:
        raise HTTPException(status_code=404, detail=f"Listing '{name}' not found")
    return listing


# ─── Create ───────────────────────────────────────────────────────────────────

@router.post("/", status_code=201, summary="Create listing (listing_id auto-assigned)")
async def create(data: ListingCreate, db: AsyncIOMotorDatabase = Depends(get_db)):
    try:
        return await create_listing(db, data)
    except DuplicateListingError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


# ─── Update ───────────────────────────────────────────────────────────────────

@router.patch("/by-id/{listing_id}", summary="Update listing by short ID (e.g. L101)")
async def update_by_id(listing_id: str, data: ListingUpdate, db: AsyncIOMotorDatabase = Depends(get_db)):
    try:
        return await update_listing(db, data, listing_id=listing_id)
    except ListingNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.patch("/{name}", summary="Update listing by name")
async def update(name: str, data: ListingUpdate, db: AsyncIOMotorDatabase = Depends(get_db)):
    try:
        return await update_listing(db, data, name=name)
    except ListingNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


# ─── Delete ───────────────────────────────────────────────────────────────────

@router.delete("/by-id/{listing_id}", summary="Delete listing by short ID (e.g. L101)")
async def delete_by_id(listing_id: str, db: AsyncIOMotorDatabase = Depends(get_db)):
    try:
        return await delete_listing(db, listing_id=listing_id)
    except ListingNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.delete("/{name}", summary="Delete listing by name")
async def delete(name: str, db: AsyncIOMotorDatabase = Depends(get_db)):
    try:
        return await delete_listing(db, name=name)
    except ListingNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
