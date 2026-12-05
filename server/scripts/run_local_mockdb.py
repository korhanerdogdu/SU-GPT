"""Run the API against an in-memory MongoDB for local UI work.

Use when the configured MongoDB is unreachable (offline, expired cluster) and you only need the
application to behave end-to-end on this machine. Nothing is persisted: every restart begins
with an empty database seeded from the committed catalogue.

    pip install mongomock-motor          # development-only, not in requirements.txt
    python server/scripts/run_local_mockdb.py

Never use this for evaluation artifacts or anything that must reflect the real datastore.
"""

from __future__ import annotations

import sys
from pathlib import Path

SERVER_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SERVER_DIR))


def main() -> None:
    try:
        import mongomock
        from mongomock_motor import AsyncMongoMockClient
    except ImportError as exc:  # pragma: no cover - developer guidance only
        raise SystemExit("Install the development dependency first: pip install mongomock-motor") from exc

    import motor.motor_asyncio
    import pymongo

    # Patch the client classes before any application module constructs one.
    motor.motor_asyncio.AsyncIOMotorClient = lambda *args, **kwargs: AsyncMongoMockClient()
    pymongo.MongoClient = lambda *args, **kwargs: mongomock.MongoClient()

    # mongomock predates PyMongo's per-operation `sort` argument on bulk updates; drop it.
    from mongomock import collection as mock_collection

    def _without_sort(method):
        def call(self, *args, sort=None, **kwargs):
            return method(self, *args, **kwargs)
        return call

    for name in ("add_update", "add_replace"):
        builder = mock_collection.BulkOperationBuilder
        setattr(builder, name, _without_sort(getattr(builder, name)))

    import uvicorn

    uvicorn.run("main:app", app_dir=str(SERVER_DIR), host="127.0.0.1", port=8000)


if __name__ == "__main__":
    main()
