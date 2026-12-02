"""Tests for SQLite WAL repository, cursor filtering, dry-run, and end-to-end sync idempotency."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from backend.app.adapters.crm_json_adapter import (
    FileCRMConnectorAdapter,
    JsonActivityAdapter,
)
from backend.app.adapters.llm_adjudicator import HybridLLMAdjudicator
from backend.app.adapters.sqlite_repository import SQLiteStateRepository
from backend.app.domain.models import (
    AuditProvenanceRecord,
    CanonicalContact,
    CursorAdvance,
    FieldResolutionTrace,
    IdempotencyEntry,
    OutboxEvent,
    SyncBatchPayload,
)
from backend.app.pipeline.resolver import ConflictResolver
from backend.app.pipeline.sync_engine import AsyncOutboxWorker, CrossCRMSyncEngine


def test_sqlite_wal_and_batched_commit(tmp_path: Path) -> None:
    db_path = tmp_path / "test_state.db"
    repo = SQLiteStateRepository(db_path)

    metrics = repo.get_metrics()
    assert metrics["sqlite_journal_mode"].lower() == "wal"
    # PRAGMA synchronous=NORMAL corresponds to integer 1 in SQLite
    assert int(metrics["sqlite_synchronous"]) == 1

    # Initial cursor should be Unix epoch
    assert repo.get_cursor("salesforce") == datetime(1970, 1, 1, tzinfo=timezone.utc)

    t1 = datetime(2026, 11, 15, 18, 0, 0, tzinfo=timezone.utc)
    contact = CanonicalContact(
        contact_id="c-001",
        full_name="Elena Rostova",
        normalized_name="elena rostova",
        primary_email="erostova@northwindlogistics.io",
        phone_e164="+14155550142",
        raw_title="VP of Operations",
        canonical_title="Vice President of Operations",
        seniority="VP",
        company_name="Northwind Logistics",
        company_domain="northwindlogistics.io",
        source_links={"salesforce": "003SF000001"},
        last_updated_at=t1,
    )
    idem_key = hashlib.sha256(b"salesforce:003SF000001:abc").hexdigest()

    batch = SyncBatchPayload(
        contacts_to_upsert=[contact],
        audit_records=[
            AuditProvenanceRecord(
                audit_id="aud-001",
                sync_run_id="run-1",
                contact_id="c-001",
                action="CREATE",
                confidence=1.0,
                traces=[
                    FieldResolutionTrace(
                        field_name="record",
                        chosen_value="c-001",
                        winning_source="salesforce",
                        rule_applied="SINGLETON_CREATE",
                        evidence_id="003SF000001",
                        rationale="Unique record created.",
                    )
                ],
            )
        ],
        outbox_events=[
            OutboxEvent(
                event_id="evt-001",
                aggregate_id="c-001",
                event_type="CONTACT_UPSERTED",
                payload_json={"contact_id": "c-001"},
            )
        ],
        idempotency_entries=[
            IdempotencyEntry(
                idempotency_key=idem_key,
                source_system="salesforce",
                source_record_id="003SF000001",
                processed_at=t1,
            )
        ],
        cursor_advances=[
            CursorAdvance(source_system="salesforce", last_synced_at=t1, records_processed=1)
        ],
    )
    repo.commit_sync_batch(batch)

    assert repo.get_cursor("salesforce") == t1
    assert repo.get_existing_idempotency_keys([idem_key, "missing-key"]) == {idem_key}
    assert len(repo.list_unified_contacts()) == 1
    assert repo.get_unified_contact("c-001").full_name == "Elena Rostova"
    assert len(repo.list_audit_provenance("c-001")) == 1

    # Outbox worker tailing simulation
    pending = repo.fetch_pending_events()
    assert [e.event_id for e in pending] == ["evt-001"]
    repo.mark_events_dispatched(["evt-001"])
    assert repo.fetch_pending_events() == []


def test_crm_json_adapter_cursor_and_hash(tmp_path: Path) -> None:
    sf_file = tmp_path / "sf.json"
    sf_file.write_text(
        json.dumps(
            {
                "contacts": [
                    {
                        "Id": "003A",
                        "FirstName": "Liam",
                        "LastName": "O'Connor",
                        "Email": "liam@northwind.io",
                        "LastModifiedDate": "2026-11-10T10:00:00Z",
                    },
                    {
                        "Id": "003B",
                        "FirstName": "Clara",
                        "LastName": "Oswald",
                        "Email": "clara@stratos.io",
                        "LastModifiedDate": "2026-11-16T10:00:00Z",
                    },
                ]
            }
        ),
        encoding="utf-8",
    )
    adapter = FileCRMConnectorAdapter("salesforce", sf_file)

    all_records = adapter.fetch_records()
    assert len(all_records) == 2
    assert all_records[0].source_record_id == "003A"
    assert len(all_records[0].payload_hash) == 64

    cutoff = datetime(2026, 11, 15, 0, 0, 0, tzinfo=timezone.utc)
    delta_records = adapter.fetch_records(since=cutoff)
    assert [r.source_record_id for r in delta_records] == ["003B"]


def test_activity_adapter_loads_seed_activities() -> None:
    activities_path = Path("data/raw/activities.json")
    adapter = JsonActivityAdapter(activities_path)
    activities = adapter.load_activities()
    assert len(activities) == 20
    assert any(a.activity_id == "act-001" for a in activities)


@pytest.mark.asyncio
async def test_end_to_end_dry_run_live_sync_and_idempotency(tmp_path: Path) -> None:
    # Copy baseline exports into isolated tmp directory for safe delta testing
    sf_path = tmp_path / "salesforce_export.json"
    hs_path = tmp_path / "hubspot_export.json"
    act_path = tmp_path / "activities.json"
    sf_path.write_text(Path("data/raw/salesforce_export.json").read_text(encoding="utf-8"), encoding="utf-8")
    hs_path.write_text(Path("data/raw/hubspot_export.json").read_text(encoding="utf-8"), encoding="utf-8")
    act_path.write_text(Path("data/raw/activities.json").read_text(encoding="utf-8"), encoding="utf-8")

    db_path = tmp_path / "sync.db"
    repo = SQLiteStateRepository(db_path)
    engine = CrossCRMSyncEngine(
        connectors=[
            FileCRMConnectorAdapter("salesforce", sf_path),
            FileCRMConnectorAdapter("hubspot", hs_path),
        ],
        activity_source=JsonActivityAdapter(act_path),
        repository=repo,
        resolver=ConflictResolver(adjudicator=HybridLLMAdjudicator(force_mock=True)),
    )

    # 1. Dry-run preview must NOT advance cursors or write contacts/outbox
    dry_res = await engine.run_sync(dry_run=True)
    assert dry_res.dry_run is True
    assert dry_res.fetched_records == 29
    assert dry_res.records_processed == 29
    assert dry_res.flagged_for_human == 2  # Shared Inbox Trap + S. K. Patel vs Sanjay Patel
    assert dry_res.outbox_events_queued == 0
    assert repo.list_unified_contacts() == []
    assert repo.get_cursor("salesforce") == datetime(1970, 1, 1, tzinfo=timezone.utc)

    # 2. Live Run 1 commits atomically
    run1 = await engine.run_sync(dry_run=False)
    assert run1.records_processed == 29
    assert run1.flagged_for_human == 2
    assert run1.outbox_events_queued > 0
    contacts = repo.list_unified_contacts()
    # Two distinct David Chen records must exist
    davids = [c for c in contacts if c.full_name == "David Chen"]
    assert len(davids) == 2
    # Elena Rostova merged into Northwind Logistics
    elena = [c for c in contacts if c.full_name == "Elena Rostova"]
    assert len(elena) == 1
    assert elena[0].company_name == "Northwind Logistics"
    assert elena[0].primary_email == "erostova@northwindlogistics.io"
    assert "elena.rostova@vandelaysystems.com" in elena[0].secondary_emails

    # 3. Re-running with zero new changes processes 0 records (cursor + idempotency)
    repeat_res = await engine.run_sync(dry_run=False)
    assert repeat_res.fetched_records == 0
    assert repeat_res.records_processed == 0

    # 4. Resetting cursor manually while keeping idempotency_log still skips all 29 unchanged records!
    with repo._lock:
        conn = repo._connect()
        conn.execute("DELETE FROM sync_cursors;")
        conn.close()
    replay_res = await engine.run_sync(dry_run=False)
    assert replay_res.fetched_records == 29
    assert replay_res.skipped_idempotent == 29
    assert replay_res.records_processed == 0

    # 5. Outbox worker drains queued events asynchronously
    worker = AsyncOutboxWorker(repo)
    drained = worker.process_once()
    assert drained == run1.outbox_events_queued
    assert repo.fetch_pending_events() == []
