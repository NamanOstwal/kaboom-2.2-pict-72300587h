"""Initial pipeline scaffold for the Transactional Outbox & Scatter-Gather Sync Engine.

Full cursor ingestion, idempotency filtering, batched BEGIN IMMEDIATE persistence,
and asyncio outbox worker execution are wired across Milestones 2 and 3.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field


@dataclass
class SyncRunSummary:
    """Summary metrics emitted at the end of a sync or dry-run execution."""

    sync_run_id: str
    dry_run: bool
    fetched_records: int = 0
    skipped_idempotent: int = 0
    clusters_evaluated: int = 0
    created: int = 0
    merged: int = 0
    kept_separate: int = 0
    flagged_for_human: int = 0
    no_ops: int = 0
    outbox_events_queued: int = 0
    duration_ms: float = 0.0
    diffs: list[dict] = field(default_factory=list)


class OutboxWorkerScaffold:
    """Asynchronous background worker scaffold that tails pending outbox_events."""

    def __init__(self, poll_interval_seconds: float = 1.0) -> None:
        self.poll_interval_seconds = poll_interval_seconds
        self._stop_event = asyncio.Event()

    def stop(self) -> None:
        self._stop_event.set()
