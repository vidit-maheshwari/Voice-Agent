"""
listings.py — REST CRUD endpoints for direct programmatic access.
These complement the voice interface for admin/debug use.
"""
from fastapi import APIRouter, Depends, HTTPException
from motor.motor_asyncio import AsyncIOMotorDatabase
from typing import List

from app.db.mongodb import get_db
from app.models.listing import ListingCreate, ListingUpdate
from app.services.crud_service import (
    create_listing, update_listing, delete_listing,
    get_listing_by_name, list_listings,
    DuplicateListingError, ListingNotFoundError,
)

router = APIRouter(prefix="/listings", tags=["listings"])


@router.get("/", summary="Get all listings")
async def get_all_listings(db: AsyncIOMotorDatabase = Depends(get_db)):
    return await list_listings(db)


@router.get("/{name}", summary="Get listing by name")
async def get_listing(name: str, db: AsyncIOMotorDatabase = Depends(get_db)):
    listing = await get_listing_by_name(db, name)
    if not listing:
        raise HTTPException(status_code=404, detail=f"Listing '{name}' not found")
    return listing


@router.post("/", status_code=201, summary="Create listing")
async def create(data: ListingCreate, db: AsyncIOMotorDatabase = Depends(get_db)):
    try:
        return await create_listing(db, data)
    except DuplicateListingError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@router.patch("/{name}", summary="Update listing")
async def update(name: str, data: ListingUpdate, db: AsyncIOMotorDatabase = Depends(get_db)):
    try:
        return await update_listing(db, name, data)
    except ListingNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.delete("/{name}", summary="Delete listing")
async def delete(name: str, db: AsyncIOMotorDatabase = Depends(get_db)):
    try:
        return await delete_listing(db, name)
    except ListingNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
