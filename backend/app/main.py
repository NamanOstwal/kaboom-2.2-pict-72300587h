"""FastAPI application entrypoint and CLI runner hooks."""

from __future__ import annotations

import argparse
import asyncio
import json
from contextlib import asynccontextmanager
from typing import AsyncIterator

import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.app.adapters.crm_json_adapter import FileCRMConnectorAdapter, JsonActivityAdapter
from backend.app.adapters.llm_adjudicator import HybridLLMAdjudicator
from backend.app.adapters.sqlite_repository import SQLiteStateRepository
from backend.app.api.routes import router
from backend.app.config import get_settings
from backend.app.pipeline.resolver import ConflictResolver
from backend.app.pipeline.sync_engine import AsyncOutboxWorker, CrossCRMSyncEngine


def create_app() -> FastAPI:
    """Create and configure the FastAPI application with Hexagonal dependencies."""
    settings = get_settings()
    repository = SQLiteStateRepository(settings.sqlite_db_path)
    connectors = [
        FileCRMConnectorAdapter("salesforce", settings.data_dir / "salesforce_export.json"),
        FileCRMConnectorAdapter("hubspot", settings.data_dir / "hubspot_export.json"),
    ]
    activity_source = JsonActivityAdapter(settings.data_dir / "activities.json")

    live_resolver = ConflictResolver(
        adjudicator=HybridLLMAdjudicator(settings=settings, force_mock=False),
        confidence_threshold=settings.confidence_threshold,
        max_concurrency=settings.llm_max_concurrency,
    )
    mock_resolver = ConflictResolver(
        adjudicator=HybridLLMAdjudicator(settings=settings, force_mock=True),
        confidence_threshold=settings.confidence_threshold,
        max_concurrency=settings.llm_max_concurrency,
    )

    sync_engine = CrossCRMSyncEngine(connectors, activity_source, repository, live_resolver)
    mock_sync_engine = CrossCRMSyncEngine(connectors, activity_source, repository, mock_resolver)
    outbox_worker = AsyncOutboxWorker(
        outbox=repository,
        poll_interval_seconds=settings.outbox_poll_interval_seconds,
    )

    @asynccontextmanager
    async def lifespan(fastapi_app: FastAPI) -> AsyncIterator[None]:
        fastapi_app.state.outbox_worker.start()
        try:
            yield
        finally:
            await fastapi_app.state.outbox_worker.stop()

    app = FastAPI(
        title="Kaboom Cross-CRM Contact Sync & Conflict Resolution Engine",
        version="1.0.0",
        description="Event-driven Hexagonal CRM sync engine with evidence-grounded AI & HITL queue.",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:3000",
            "http://127.0.0.1:3000",
            "http://localhost:3001",
            "http://127.0.0.1:3001",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.state.settings = settings
    app.state.repository = repository
    app.state.sync_engine = sync_engine
    app.state.mock_sync_engine = mock_sync_engine
    app.state.outbox_worker = outbox_worker

    app.include_router(router)
    return app


app = create_app()


def main() -> None:
    parser = argparse.ArgumentParser(description="Cross-CRM Contact Sync Backend CLI & Server")
    sub = parser.add_mutually_exclusive_group()
    sub.add_argument("--serve", action="store_true", help="Start FastAPI server (default)")
    sub.add_argument("--sync", action="store_true", help="Run live incremental sync via CLI")
    sub.add_argument("--dry-run", action="store_true", help="Run dry-run diff preview via CLI")
    parser.add_argument("--mock-llm", action="store_true", help="Force deterministic offline fallback")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()

    if args.sync or args.dry_run:
        engine = app.state.mock_sync_engine if args.mock_llm else app.state.sync_engine
        result = asyncio.run(engine.run_sync(dry_run=args.dry_run))
        print(json.dumps(result.model_dump(mode="json"), indent=2))
    else:
        uvicorn.run("backend.app.main:app", host=args.host, port=args.port, reload=False)


if __name__ == "__main__":
    main()
