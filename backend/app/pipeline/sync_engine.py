"""Stage 1-4 Sync Engine & Asynchronous Transactional Outbox Worker.

Coordinates:
1. Cursor-based incremental fetching + SHA-256 idempotency filtering
2. Deterministic normalization & O(1) Inverted Hash + DSU blocking
3. Fast-path heuristics + scatter-gather parallel LLM adjudication
4. Dry-run diff construction OR single batched BEGIN IMMEDIATE SQLite commit
5. Background asyncio worker tailing `outbox_events` for async downstream egress
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import time
import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from backend.app.domain.models import (
    AuditProvenanceRecord,
    CanonicalContact,
    CursorAdvance,
    HitlReviewItem,
    IdempotencyEntry,
    OutboxEvent,
    RawCRMRecord,
    SyncBatchPayload,
    SyncDiffItem,
    utc_now,
)
from backend.app.pipeline.blocker import ActivityIndex, build_candidate_clusters
from backend.app.pipeline.normalizer import normalize_raw_record
from backend.app.pipeline.resolver import ClusterResolutionResult, ConflictResolver
from backend.app.ports.crm_source import ActivitySourcePort, CRMConnectorPort
from backend.app.ports.repository import OutboxPort, StateRepositoryPort

logger = logging.getLogger(__name__)


class SyncRunResult(BaseModel):
    """Structured result returned by SyncEngine.run_sync(...) and REST endpoints."""

    sync_run_id: str
    dry_run: bool
    started_at: datetime
    completed_at: datetime
    duration_ms: float
    cursors_before: dict[str, datetime]
    cursors_after: dict[str, datetime]
    fetched_records: int = 0
    skipped_idempotent: int = 0
    records_processed: int = 0
    clusters_evaluated: int = 0
    fast_path_resolved: int = 0
    llm_adjudicated: int = 0
    created: int = 0
    updated: int = 0
    merged: int = 0
    kept_separate: int = 0
    flagged_for_human: int = 0
    no_ops: int = 0
    outbox_events_queued: int = 0
    diffs: list[SyncDiffItem] = Field(default_factory=list)


def compute_idempotency_key(record: RawCRMRecord) -> str:
    """Compute SHA-256 idempotency key from source_system, source_record_id, and payload_hash."""
    raw = f"{record.source_system}:{record.source_record_id}:{record.payload_hash}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _deterministic_event_id(sync_run_id: str, aggregate_id: str, suffix: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"{sync_run_id}:{aggregate_id}:{suffix}"))


class CrossCRMSyncEngine:
    """Orchestrates incremental Cross-CRM synchronization with dry-run & transactional outbox."""

    def __init__(
        self,
        connectors: list[CRMConnectorPort],
        activity_source: ActivitySourcePort,
        repository: StateRepositoryPort,
        resolver: ConflictResolver,
    ) -> None:
        self.connectors = connectors
        self.activity_source = activity_source
        self.repository = repository
        self.resolver = resolver
        self._sync_lock = asyncio.Lock()

    async def run_sync(
        self,
        dry_run: bool = False,
        until: datetime | None = None,
    ) -> SyncRunResult:
        async with self._sync_lock:
            return await self._run_sync_locked(dry_run=dry_run, until=until)

    async def _run_sync_locked(
        self,
        dry_run: bool = False,
        until: datetime | None = None,
    ) -> SyncRunResult:
        started = utc_now()
        t0 = time.perf_counter()
        sync_run_id = f"run_{started.strftime('%Y%m%dT%H%M%SZ')}_{uuid.uuid4().hex[:8]}"

        # Stage 1: Cursor lookup & delta ingestion
        cursors_before: dict[str, datetime] = {}
        all_fetched: list[RawCRMRecord] = []
        max_ts_by_source: dict[Literal["salesforce", "hubspot"], datetime] = {}

        for connector in self.connectors:
            cursor = self.repository.get_cursor(connector.source_system)
            cursors_before[connector.source_system] = cursor
            fetched = connector.fetch_records(since=cursor, until=until)
            all_fetched.extend(fetched)
            if fetched:
                max_ts_by_source[connector.source_system] = max(r.updated_at for r in fetched)

        # Batched idempotency check (DB + intra-batch deduplication)
        key_by_record = [(rec, compute_idempotency_key(rec)) for rec in all_fetched]
        existing_keys = self.repository.get_existing_idempotency_keys(
            [key for _, key in key_by_record]
        )
        fresh_records: list[tuple[RawCRMRecord, str]] = []
        seen_in_batch: set[str] = set()
        count_by_source: dict[Literal["salesforce", "hubspot"], int] = {}
        skipped_idempotent = 0
        for rec, key in key_by_record:
            if key in existing_keys or key in seen_in_batch:
                skipped_idempotent += 1
            else:
                seen_in_batch.add(key)
                fresh_records.append((rec, key))
                count_by_source[rec.source_system] = count_by_source.get(rec.source_system, 0) + 1

        # Early exit if nothing new to process
        if not fresh_records:
            duration_ms = round((time.perf_counter() - t0) * 1000, 2)
            return SyncRunResult(
                sync_run_id=sync_run_id,
                dry_run=dry_run,
                started_at=started,
                completed_at=utc_now(),
                duration_ms=duration_ms,
                cursors_before=cursors_before,
                cursors_after=dict(cursors_before),
                fetched_records=len(all_fetched),
                skipped_idempotent=skipped_idempotent,
                records_processed=0,
            )

        # Stage 2: Normalization, Activity Indexing & O(1) DSU Blocking
        incoming_pairs = [(rec, normalize_raw_record(rec)) for rec, _ in fresh_records]
        existing_contacts = self.repository.list_unified_contacts()
        activities = self.activity_source.load_activities()
        activity_index = ActivityIndex(activities)

        clusters = build_candidate_clusters(
            incoming_pairs=incoming_pairs,
            existing_contacts=existing_contacts,
            activity_index=activity_index,
        )

        # Stage 3: Fast-Path + Scatter-Gather Concurrent Resolution
        resolutions = await self.resolver.resolve_clusters(clusters, activity_index)

        # Stage 4: Accumulate diffs and transactional batch in memory (ZERO per-row DB commits)
        batch = SyncBatchPayload()
        diffs: list[SyncDiffItem] = []

        created_count = 0
        updated_count = 0
        merged_count = 0
        kept_separate_count = 0
        flagged_count = 0
        no_op_count = 0
        fast_path_count = 0
        llm_count = 0

        for res in resolutions:
            if res.used_fast_path:
                fast_path_count += 1
            else:
                llm_count += 1

            decision = res.decision
            action = decision.action

            if action == "NO_OP":
                no_op_count += 1
                target = decision.merged_contact or res.effective_candidates[0]
                diffs.append(
                    SyncDiffItem(
                        operation="NO_OP",
                        target_contact_id=target.contact_id,
                        source_ids=target.source_links,
                        before_state=res.before_state.model_dump(mode="json")
                        if res.before_state
                        else None,
                        after_state=target.model_dump(mode="json"),
                        field_diffs=decision.field_traces,
                        action=action,
                        confidence_score=decision.confidence_score,
                        summary_reasoning=decision.summary_reasoning,
                    )
                )
                batch.audit_records.append(
                    AuditProvenanceRecord(
                        audit_id=_deterministic_event_id(sync_run_id, target.contact_id, "audit_noop"),
                        sync_run_id=sync_run_id,
                        contact_id=target.contact_id,
                        action="NO_OP",
                        confidence=decision.confidence_score,
                        traces=decision.field_traces,
                    )
                )

            elif action == "AUTO_MERGE" and decision.merged_contact is not None:
                merged_contact = decision.merged_contact
                is_update = res.before_state is not None
                is_cross_record_merge = len(res.effective_candidates) > 1 or len(merged_contact.source_links) > 1
                if is_update:
                    updated_count += 1
                    op: Literal["CREATE", "UPDATE", "NO_OP", "FLAG_FOR_HUMAN"] = "UPDATE"
                else:
                    created_count += 1
                    op = "CREATE"
                if is_cross_record_merge and len(res.effective_candidates) > 1:
                    merged_count += 1

                batch.contacts_to_upsert.append(merged_contact)
                batch.audit_records.append(
                    AuditProvenanceRecord(
                        audit_id=_deterministic_event_id(
                            sync_run_id, merged_contact.contact_id, f"audit_{op.lower()}"
                        ),
                        sync_run_id=sync_run_id,
                        contact_id=merged_contact.contact_id,
                        action="MERGE" if is_cross_record_merge else op,
                        confidence=decision.confidence_score,
                        traces=decision.field_traces,
                    )
                )
                batch.outbox_events.append(
                    OutboxEvent(
                        event_id=_deterministic_event_id(
                            sync_run_id, merged_contact.contact_id, f"outbox_{op.lower()}"
                        ),
                        aggregate_id=merged_contact.contact_id,
                        event_type="CONTACT_UPDATED" if is_update else "CONTACT_CREATED",
                        payload_json={
                            "contact": merged_contact.model_dump(mode="json"),
                            "source_links": merged_contact.source_links,
                            "confidence": decision.confidence_score,
                        },
                    )
                )
                diffs.append(
                    SyncDiffItem(
                        operation=op,
                        target_contact_id=merged_contact.contact_id,
                        source_ids=merged_contact.source_links,
                        before_state=res.before_state.model_dump(mode="json")
                        if res.before_state
                        else None,
                        after_state=merged_contact.model_dump(mode="json"),
                        field_diffs=decision.field_traces,
                        action=action,
                        confidence_score=decision.confidence_score,
                        summary_reasoning=decision.summary_reasoning,
                    )
                )

            elif action == "KEEP_SEPARATE":
                kept_separate_count += 1
                separate = decision.separate_contacts or res.effective_candidates
                for contact in separate:
                    is_update = (
                        res.before_state is not None
                        and contact.contact_id == res.before_state.contact_id
                    )
                    op_sep: Literal["CREATE", "UPDATE", "NO_OP", "FLAG_FOR_HUMAN"] = (
                        "UPDATE" if is_update else "CREATE"
                    )
                    if is_update:
                        updated_count += 1
                    else:
                        created_count += 1
                    batch.contacts_to_upsert.append(contact)
                    batch.audit_records.append(
                        AuditProvenanceRecord(
                            audit_id=_deterministic_event_id(
                                sync_run_id, contact.contact_id, "audit_keep_separate"
                            ),
                            sync_run_id=sync_run_id,
                            contact_id=contact.contact_id,
                            action="KEEP_SEPARATE",
                            confidence=decision.confidence_score,
                            traces=decision.field_traces,
                        )
                    )
                    batch.outbox_events.append(
                        OutboxEvent(
                            event_id=_deterministic_event_id(
                                sync_run_id, contact.contact_id, "outbox_keep_separate"
                            ),
                            aggregate_id=contact.contact_id,
                            event_type="CONTACT_CREATED" if not is_update else "CONTACT_UPDATED",
                            payload_json={
                                "contact": contact.model_dump(mode="json"),
                                "action": "KEEP_SEPARATE",
                            },
                        )
                    )
                    diffs.append(
                        SyncDiffItem(
                            operation=op_sep,
                            target_contact_id=contact.contact_id,
                            source_ids=contact.source_links,
                            before_state=res.before_state.model_dump(mode="json")
                            if is_update and res.before_state
                            else None,
                            after_state=contact.model_dump(mode="json"),
                            field_diffs=decision.field_traces,
                            action=action,
                            confidence_score=decision.confidence_score,
                            summary_reasoning=decision.summary_reasoning,
                        )
                    )

            else:
                # FLAG_FOR_HUMAN -> Queue into HITL review queue & emit audit + outbox alert
                flagged_count += 1
                review_id = f"rev_{hashlib.sha1(res.cluster.cluster_id.encode('utf-8')).hexdigest()[:12]}"
                merged_links: dict[str, str] = {}
                for c in res.effective_candidates:
                    for k, v in c.source_links.items():
                        merged_links[k] = f"{merged_links[k]},{v}" if k in merged_links else v

                batch.hitl_items.append(
                    HitlReviewItem(
                        review_id=review_id,
                        cluster_id=res.cluster.cluster_id,
                        candidate_records=res.effective_candidates,
                        evidence=res.evidence,
                        proposed_decision=decision,
                        status="PENDING",
                    )
                )
                batch.audit_records.append(
                    AuditProvenanceRecord(
                        audit_id=_deterministic_event_id(sync_run_id, review_id, "audit_hitl"),
                        sync_run_id=sync_run_id,
                        contact_id=review_id,
                        action="FLAG_FOR_HUMAN",
                        confidence=decision.confidence_score,
                        traces=decision.field_traces,
                    )
                )
                batch.outbox_events.append(
                    OutboxEvent(
                        event_id=_deterministic_event_id(sync_run_id, review_id, "outbox_hitl"),
                        aggregate_id=review_id,
                        event_type="HITL_REVIEW_REQUIRED",
                        payload_json={
                            "review_id": review_id,
                            "cluster_id": res.cluster.cluster_id,
                            "ambiguity_reason": decision.ambiguity_reason,
                            "candidate_names": [c.full_name for c in res.effective_candidates],
                        },
                    )
                )
                diffs.append(
                    SyncDiffItem(
                        operation="FLAG_FOR_HUMAN",
                        target_contact_id=review_id,
                        source_ids=merged_links,
                        before_state={
                            "candidates": [
                                c.model_dump(mode="json") for c in res.effective_candidates
                            ]
                        },
                        after_state=None,
                        field_diffs=decision.field_traces,
                        action="FLAG_FOR_HUMAN",
                        confidence_score=decision.confidence_score,
                        summary_reasoning=decision.ambiguity_reason or decision.summary_reasoning,
                    )
                )

        # Idempotency entries and cursor advancements
        now_ts = utc_now()
        for rec, key in fresh_records:
            batch.idempotency_entries.append(
                IdempotencyEntry(
                    idempotency_key=key,
                    source_system=rec.source_system,
                    source_record_id=rec.source_record_id,
                    processed_at=now_ts,
                )
            )
        for src_sys, max_ts in max_ts_by_source.items():
            batch.cursor_advances.append(
                CursorAdvance(
                    source_system=src_sys,
                    last_synced_at=max_ts,
                    records_processed=count_by_source.get(src_sys, 0),
                )
            )

        cursors_after = dict(cursors_before)
        if not dry_run:
            # Single atomic BEGIN IMMEDIATE SQLite transaction (offloaded from event loop)
            await asyncio.to_thread(self.repository.commit_sync_batch, batch)
            for src_sys, max_ts in max_ts_by_source.items():
                if max_ts > cursors_after.get(src_sys, datetime.min.replace(tzinfo=max_ts.tzinfo)):
                    cursors_after[src_sys] = max_ts

        duration_ms = round((time.perf_counter() - t0) * 1000, 2)
        return SyncRunResult(
            sync_run_id=sync_run_id,
            dry_run=dry_run,
            started_at=started,
            completed_at=utc_now(),
            duration_ms=duration_ms,
            cursors_before=cursors_before,
            cursors_after=cursors_after,
            fetched_records=len(all_fetched),
            skipped_idempotent=skipped_idempotent,
            records_processed=len(fresh_records),
            clusters_evaluated=len(clusters),
            fast_path_resolved=fast_path_count,
            llm_adjudicated=llm_count,
            created=created_count,
            updated=updated_count,
            merged=merged_count,
            kept_separate=kept_separate_count,
            flagged_for_human=flagged_count,
            no_ops=no_op_count,
            outbox_events_queued=len(batch.outbox_events) if not dry_run else 0,
            diffs=diffs,
        )


class AsyncOutboxWorker:
    """Background asyncio worker tailing `outbox_events` to simulate async CRM egress."""

    def __init__(
        self,
        outbox: OutboxPort,
        poll_interval_seconds: float = 1.0,
    ) -> None:
        self.outbox = outbox
        self.poll_interval_seconds = poll_interval_seconds
        self._stop_event = asyncio.Event()
        self._task: asyncio.Task[None] | None = None
        self.dispatched_count: int = 0

    def start(self) -> None:
        if self._task is None or self._task.done():
            self._stop_event.clear()
            self._task = asyncio.create_task(self._run_loop(), name="outbox-egress-worker")

    async def stop(self) -> None:
        self._stop_event.set()
        if self._task is not None:
            try:
                await asyncio.wait_for(self._task, timeout=3.0)
            except asyncio.TimeoutError:
                self._task.cancel()

    def process_once(self) -> int:
        """Synchronously drain one batch of PENDING outbox events (useful for CLI/tests)."""
        pending = self.outbox.fetch_pending_events(limit=100)
        if not pending:
            return 0
        # Simulate async CRM webhook / Kafka publish
        event_ids = [evt.event_id for evt in pending]
        self.outbox.mark_events_dispatched(event_ids)
        self.dispatched_count += len(event_ids)
        return len(event_ids)

    async def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                drained = self.process_once()
                if drained > 0:
                    logger.info("OutboxWorker dispatched %d egress event(s).", drained)
            except Exception as exc:
                logger.warning("OutboxWorker iteration error: %s", exc)
            try:
                await asyncio.wait_for(
                    self._stop_event.wait(),
                    timeout=self.poll_interval_seconds,
                )
            except asyncio.TimeoutError:
                continue


def build_default_sync_engine(force_mock: bool = False) -> tuple[CrossCRMSyncEngine, Any]:
    """Wire default file CRM adapters, SQLite WAL repository, and Hybrid adjudicator."""
    from backend.app.adapters.crm_json_adapter import (
        FileCRMConnectorAdapter,
        JsonActivityAdapter,
    )
    from backend.app.adapters.llm_adjudicator import HybridLLMAdjudicator
    from backend.app.adapters.sqlite_repository import SQLiteStateRepository
    from backend.app.config import get_settings

    settings = get_settings()
    repo = SQLiteStateRepository(settings.sqlite_db_path)
    connectors = [
        FileCRMConnectorAdapter("salesforce", settings.data_dir / "salesforce_export.json"),
        FileCRMConnectorAdapter("hubspot", settings.data_dir / "hubspot_export.json"),
    ]
    activities = JsonActivityAdapter(settings.data_dir / "activities.json")
    adjudicator = HybridLLMAdjudicator(settings=settings, force_mock=force_mock)
    resolver = ConflictResolver(
        adjudicator=adjudicator,
        confidence_threshold=settings.confidence_threshold,
        max_concurrency=settings.llm_max_concurrency,
    )
    return CrossCRMSyncEngine(connectors, activities, repo, resolver), repo


def main() -> None:
    import argparse
    import json

    parser = argparse.ArgumentParser(description="Run Cross-CRM Contact Sync pipeline.")
    parser.add_argument("--dry-run", action="store_true", help="Preview diffs without writing to SQLite.")
    parser.add_argument("--mock-llm", action="store_true", help="Force deterministic offline heuristic mode.")
    args = parser.parse_args()

    engine, _ = build_default_sync_engine(force_mock=args.mock_llm)
    result = asyncio.run(engine.run_sync(dry_run=args.dry_run))
    print(json.dumps(result.model_dump(mode="json"), indent=2))


if __name__ == "__main__":
    main()

