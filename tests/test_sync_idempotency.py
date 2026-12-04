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
from backend.app.domain.exceptions import InvalidReviewActionError
from backend.app.domain.models import (
    ActivityEvidence,
    AuditProvenanceRecord,
    CanonicalContact,
    ConflictResolutionDecision,
    CursorAdvance,
    FieldResolutionTrace,
    IdempotencyEntry,
    OutboxEvent,
    RawCRMRecord,
    SyncBatchPayload,
)
from backend.app.domain.policies import enforce_decision_guardrails
from backend.app.pipeline.normalizer import normalize_raw_record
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

    # Same-second boundary record (updated_at == since) MUST be included so idempotency_log deduplicates
    same_second = datetime(2026, 11, 16, 10, 0, 0, tzinfo=timezone.utc)
    boundary_records = adapter.fetch_records(since=same_second)
    assert [r.source_record_id for r in boundary_records] == ["003B"]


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

    # 3. Re-running with zero new changes re-checks exact boundary records via updated_at < since_utc
    # and drops them deterministically via idempotency_log (0 records processed)
    repeat_res = await engine.run_sync(dry_run=False)
    assert repeat_res.fetched_records == 2
    assert repeat_res.skipped_idempotent == 2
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


@pytest.mark.asyncio
async def test_intra_batch_duplicates_and_concurrent_sync_lock(tmp_path: Path) -> None:
    import asyncio

    sf_path = tmp_path / "sf.json"
    hs_path = tmp_path / "hs.json"
    act_path = tmp_path / "act.json"

    dup_payload = {
        "Id": "003DUP1",
        "FirstName": "Maya",
        "LastName": "Lin",
        "Email": "maya.lin@northwindlogistics.io",
        "Title": "Account Executive",
        "AccountName": "Northwind Logistics",
        "LastModifiedDate": "2026-11-10T10:00:00Z",
    }
    sf_path.write_text(json.dumps({"contacts": [dup_payload, dup_payload]}), encoding="utf-8")
    hs_path.write_text(json.dumps({"contacts": []}), encoding="utf-8")
    act_path.write_text(json.dumps([]), encoding="utf-8")

    repo = SQLiteStateRepository(tmp_path / "concurrent.db")
    engine = CrossCRMSyncEngine(
        connectors=[
            FileCRMConnectorAdapter("salesforce", sf_path),
            FileCRMConnectorAdapter("hubspot", hs_path),
        ],
        activity_source=JsonActivityAdapter(act_path),
        repository=repo,
        resolver=ConflictResolver(adjudicator=HybridLLMAdjudicator(force_mock=True)),
    )

    res_a, res_b = await asyncio.gather(engine.run_sync(), engine.run_sync())
    total_processed = res_a.records_processed + res_b.records_processed
    total_skipped = res_a.skipped_idempotent + res_b.skipped_idempotent
    assert total_processed == 1
    assert total_skipped == 3  # 1 intra-batch dup in first run + 2 boundary replays in second run
    assert len(repo.list_unified_contacts()) == 1


def test_guardrail_rejects_hallucinated_evidence_and_unrelated_fyi_bypass(tmp_path: Path) -> None:
    ts = datetime(2026, 11, 10, 10, 0, tzinfo=timezone.utc)
    rec_a = RawCRMRecord(
        source_system="salesforce",
        source_record_id="003A",
        payload_hash="h1",
        updated_at=ts,
        raw_payload={
            "Id": "003A",
            "FirstName": "Chris",
            "LastName": "Morgan",
            "Email": "c.morgan@stratoscloud.io",
            "Title": "Account Executive",
            "Phone": "+1-650-555-0130",
            "AccountName": "Stratos Cloud",
            "AccountDomain": "stratoscloud.io",
            "LastModifiedDate": "2026-11-10T10:00:00Z",
        },
    )
    rec_b = RawCRMRecord(
        source_system="hubspot",
        source_record_id="hs-B",
        payload_hash="h2",
        updated_at=ts,
        raw_payload={
            "hs_object_id": "hs-B",
            "firstname": "Chris",
            "lastname": "Morgan",
            "email": "c.morgan@stratoscloud.io",
            "jobtitle": "VP of Engineering",
            "phone": "+1-650-555-0130",
            "company": "Stratos Cloud",
            "company_domain": "stratoscloud.io",
            "hs_lastmodifieddate": "2026-11-12T10:00:00Z",
        },
    )
    cand_a = normalize_raw_record(rec_a)
    cand_b = normalize_raw_record(rec_b)

    # 1. Hallucinated evidence_id MUST be caught and overridden to FLAG_FOR_HUMAN
    hallucinated = ConflictResolutionDecision(
        cluster_id="clu_test",
        action="AUTO_MERGE",
        confidence_score=0.95,
        merged_contact=cand_a,
        field_traces=[
            FieldResolutionTrace(
                field_name="canonical_title",
                chosen_value="VP of Engineering",
                winning_source="hubspot",
                rule_applied="LLM_INFERRED",
                evidence_id="act-hallucinated-999",
                rationale="Fake citation.",
            )
        ],
        summary_reasoning="Merged with fake citation.",
    )
    guarded = enforce_decision_guardrails(
        hallucinated,
        [cand_a, cand_b],
        valid_evidence_ids={"003A", "hs-B"},
    )
    assert guarded.action == "FLAG_FOR_HUMAN"
    assert guarded.merged_contact is None

    # 2. Unrelated FYI email must NOT bypass SENIORITY_CONFLICT_HITL
    adjudicator = HybridLLMAdjudicator(force_mock=True)
    fyi_act = ActivityEvidence(
        activity_id="act-fyi",
        type="email",
        timestamp=ts,
        participants=["Chris Morgan"],
        snippet="FYI: Chris Morgan attended our quarterly webinar.",
    )
    seniority_decision = adjudicator.heuristic_adjudicate(
        cluster_id="clu_sen",
        candidates=[cand_a, cand_b],
        raw_records=[rec_a, rec_b],
        evidence=[fyi_act],
    )
    assert seniority_decision.action == "FLAG_FOR_HUMAN"

    # 3. HITL double-resolve raises InvalidReviewActionError
    repo = SQLiteStateRepository(tmp_path / "hitl_state.db")
    from backend.app.domain.models import HitlReviewItem

    review = HitlReviewItem(
        review_id="rev_001",
        cluster_id="clu_sen",
        candidate_records=[cand_a, cand_b],
        evidence=[fyi_act],
        proposed_decision=seniority_decision,
        status="PENDING",
    )
    repo.commit_sync_batch(SyncBatchPayload(hitl_items=[review]))
    audit_rec = AuditProvenanceRecord(
        audit_id="aud_1",
        sync_run_id="hitl_rev_001",
        contact_id="rev_001",
        action="IGNORED",
        confidence=1.0,
        traces=[],
    )
    repo.resolve_hitl_review(
        review_id="rev_001",
        resolution_status="IGNORED",
        reviewer_note="First pass",
        contacts_to_upsert=[],
        audit_records=[audit_rec],
        outbox_events=[],
    )
    with pytest.raises(InvalidReviewActionError):
        repo.resolve_hitl_review(
            review_id="rev_001",
            resolution_status="IGNORED",
            reviewer_note="Replay",
            contacts_to_upsert=[],
            audit_records=[audit_rec],
            outbox_events=[],
        )
