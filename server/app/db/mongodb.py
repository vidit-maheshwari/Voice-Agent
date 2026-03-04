"""
mongodb.py — Async Motor client lifecycle + index management.

Design decisions:
- Motor client is created once at app startup via FastAPI lifespan.
- Database handle is stored on app.state so all routers share one connection pool.
- Unique index on `name` enforces deduplication at the DB layer (guard against
  race conditions that bypass application-level checks).
"""
from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase
from pymongo import IndexModel, ASCENDING
from app.config import settings
import structlog

log = structlog.get_logger()


class MongoDB:
    client: AsyncIOMotorClient = None
    db: AsyncIOMotorDatabase = None


mongodb = MongoDB()


async def connect_db() -> None:
    """Called during FastAPI lifespan startup."""
    log.info("Connecting to MongoDB", uri=settings.MONGO_URI)
    mongodb.client = AsyncIOMotorClient(
        settings.MONGO_URI,
        serverSelectionTimeoutMS=5000,
        connectTimeoutMS=5000,
        socketTimeoutMS=10000,
        maxPoolSize=20,          # per container instance
        minPoolSize=2,
    )
    mongodb.db = mongodb.client[settings.MONGO_DB_NAME]

    # Verify connectivity eagerly — crash fast on misconfiguration
    await mongodb.client.admin.command("ping")
    log.info("MongoDB connected", db=settings.MONGO_DB_NAME)

    # Enforce unique index on listing name.
    # `unique=True` + sparse=False means every document MUST have a unique name.
    await mongodb.db.listings.create_indexes([
        IndexModel([("name", ASCENDING)], unique=True, name="unique_listing_name"),
        IndexModel([("listing_id", ASCENDING)], unique=True, sparse=True, name="unique_listing_id"),
        IndexModel([("created_at", ASCENDING)], name="created_at_idx"),
        IndexModel([("status", ASCENDING)], name="status_idx"),
    ])
    log.info("MongoDB indexes ensured")

    # Ensure the counter document for sequential listing IDs exists.
    # upsert=True creates it only if it doesn't exist yet (idempotent).
    await mongodb.db.counters.update_one(
        {"_id": "listing_id"},
        {"$setOnInsert": {"seq": 0}},
        upsert=True,
    )
    log.info("Counter collection initialized")


async def close_db() -> None:
    """Called during FastAPI lifespan shutdown."""
    if mongodb.client:
        mongodb.client.close()
        log.info("MongoDB connection closed")


def get_db() -> AsyncIOMotorDatabase:
    """Dependency injector — provides the shared DB handle to route handlers."""
    return mongodb.db
