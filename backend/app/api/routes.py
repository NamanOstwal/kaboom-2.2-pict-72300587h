"""FastAPI REST endpoints for Sync, Dry-Run, Unified Contacts, HITL Queue, Audit, and Metrics."""

from __future__ import annotations

import uuid
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel

from backend.app.adapters.llm_adjudicator import _merge_candidates_with_traces
from backend.app.domain.exceptions import InvalidReviewActionError, ReviewNotFoundError
from backend.app.domain.models import (
    AuditProvenanceRecord,
    CanonicalContact,
    FieldResolutionTrace,
    OutboxEvent,
    utc_now,
)
from backend.app.pipeline.normalizer import deterministic_contact_id
from backend.app.pipeline.sync_engine import SyncRunResult

router = APIRouter()


class SyncRequest(BaseModel):
    """Optional parameters for triggering a live sync or dry-run preview."""

    mock_llm: bool = False


class HitlResolveRequest(BaseModel):
    """Human reviewer decision payload for a flagged HITL cluster."""

    action: Literal["APPROVE_MERGE", "KEEP_SEPARATE", "IGNORE"]
    reviewer_note: str | None = None


@router.get("/health")
async def health_check(request: Request) -> dict[str, Any]:
    repo = request.app.state.repository
    settings = request.app.state.settings
    metrics = repo.get_metrics()
    return {
        "status": "ok",
        "llm_provider": settings.resolve_effective_provider(),
        "sqlite_journal_mode": metrics["sqlite_journal_mode"],
        "outbox_worker_dispatched": request.app.state.outbox_worker.dispatched_count,
    }


@router.post("/sync", response_model=SyncRunResult)
async def execute_live_sync(
    request: Request,
    payload: SyncRequest | None = None,
) -> SyncRunResult:
    """Execute an incremental live sync and persist atomically via SQLite WAL outbox."""
    engine = (
        request.app.state.mock_sync_engine
        if (payload and payload.mock_llm)
        else request.app.state.sync_engine
    )
    return await engine.run_sync(dry_run=False)


@router.post("/dry-run", response_model=SyncRunResult)
async def execute_dry_run(
    request: Request,
    payload: SyncRequest | None = None,
) -> SyncRunResult:
    """Compute a complete diff preview without mutating SQLite or advancing cursors."""
    engine = (
        request.app.state.mock_sync_engine
        if (payload and payload.mock_llm)
        else request.app.state.sync_engine
    )
    return await engine.run_sync(dry_run=True)


@router.get("/contacts")
async def list_contacts(
    request: Request,
    search: str | None = Query(default=None, description="Filter by name, email, company, or title"),
) -> dict[str, Any]:
    repo = request.app.state.repository
    contacts = repo.list_unified_contacts(search=search)
    return {"total": len(contacts), "contacts": contacts}


@router.get("/contacts/{contact_id}")
async def get_contact_detail(request: Request, contact_id: str) -> dict[str, Any]:
    repo = request.app.state.repository
    contact = repo.get_unified_contact(contact_id)
    if not contact:
        raise HTTPException(status_code=404, detail=f"Contact {contact_id} not found")
    audit = repo.list_audit_provenance(contact_id=contact_id, limit=50)
    return {"contact": contact, "audit_history": audit}


@router.get("/hitl")
async def list_hitl_queue(
    request: Request,
    status: str | None = Query(default="PENDING"),
) -> dict[str, Any]:
    repo = request.app.state.repository
    items = repo.list_hitl_reviews(status=status)
    return {"total": len(items), "items": items}


@router.post("/hitl/{review_id}/resolve")
async def resolve_hitl_item(
    request: Request,
    review_id: str,
    body: HitlResolveRequest,
) -> dict[str, Any]:
    repo = request.app.state.repository
    review = repo.get_hitl_review(review_id)
    if not review:
        raise HTTPException(status_code=404, detail=f"HITL review {review_id} not found")

    now = utc_now()
    note = body.reviewer_note or f"Resolved via UI ({body.action})"
    contacts_to_upsert: list[CanonicalContact] = []
    outbox_events: list[OutboxEvent] = []

    if body.action == "APPROVE_MERGE":
        merged, traces = _merge_candidates_with_traces(
            review.candidate_records,
            review.evidence,
        )
        traces.append(
            FieldResolutionTrace(
                field_name="hitl_decision",
                chosen_value="APPROVED_MERGE",
                rejected_value=None,
                winning_source="human_reviewer",
                rule_applied="HUMAN_APPROVED_MERGE",
                evidence_id=review_id,
                rationale=note,
            )
        )
        contacts_to_upsert.append(merged)
        resolution_status = "APPROVED_MERGE"
        outbox_events.append(
            OutboxEvent(
                event_id=f"evt_{uuid.uuid4().hex[:12]}",
                aggregate_id=merged.contact_id,
                event_type="HITL_MERGE_APPROVED",
                payload_json={
                    "review_id": review_id,
                    "contact": merged.model_dump(mode="json"),
                    "reviewer_note": note,
                },
                created_at=now,
            )
        )

    elif body.action == "KEEP_SEPARATE":
        for idx, cand in enumerate(review.candidate_records):
            unique_contact = cand.model_copy(
                update={
                    "contact_id": cand.contact_id or deterministic_contact_id(cand.source_links),
                    "last_updated_at": now,
                }
            )
            contacts_to_upsert.append(unique_contact)
            outbox_events.append(
                OutboxEvent(
                    event_id=f"evt_{uuid.uuid4().hex[:12]}",
                    aggregate_id=unique_contact.contact_id,
                    event_type="HITL_KEPT_SEPARATE",
                    payload_json={
                        "review_id": review_id,
                        "candidate_index": idx,
                        "contact": unique_contact.model_dump(mode="json"),
                        "reviewer_note": note,
                    },
                    created_at=now,
                )
            )
        traces = [
            FieldResolutionTrace(
                field_name="hitl_decision",
                chosen_value=[c.contact_id for c in contacts_to_upsert],
                rejected_value="MERGE",
                winning_source="human_reviewer",
                rule_applied="HUMAN_KEPT_SEPARATE",
                evidence_id=review_id,
                rationale=note,
            )
        ]
        resolution_status = "KEPT_SEPARATE"

    else:  # IGNORE
        traces = [
            FieldResolutionTrace(
                field_name="hitl_decision",
                chosen_value="IGNORED",
                rejected_value=None,
                winning_source="human_reviewer",
                rule_applied="HUMAN_IGNORED",
                evidence_id=review_id,
                rationale=note,
            )
        ]
        resolution_status = "IGNORED"
        outbox_events.append(
            OutboxEvent(
                event_id=f"evt_{uuid.uuid4().hex[:12]}",
                aggregate_id=review_id,
                event_type="HITL_REVIEW_IGNORED",
                payload_json={"review_id": review_id, "reviewer_note": note},
                created_at=now,
            )
        )

    audit_targets = [c.contact_id for c in contacts_to_upsert] if contacts_to_upsert else [review_id]
    audit_records = [
        AuditProvenanceRecord(
            audit_id=f"aud_{uuid.uuid4().hex[:12]}",
            sync_run_id=f"hitl_{review_id}",
            contact_id=target_id,
            action=resolution_status,
            confidence=1.0,
            traces=traces,
            created_at=now,
        )
        for target_id in audit_targets
    ]

    try:
        updated = repo.resolve_hitl_review(
            review_id=review_id,
            resolution_status=resolution_status,
            reviewer_note=note,
            contacts_to_upsert=contacts_to_upsert,
            audit_records=audit_records,
            outbox_events=outbox_events,
        )
    except ReviewNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except InvalidReviewActionError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return {
        "review": updated,
        "contacts_upserted": len(contacts_to_upsert),
        "outbox_events_queued": len(outbox_events),
    }


@router.get("/audit")
async def list_audit_log(
    request: Request,
    contact_id: str | None = Query(default=None),
    limit: int = Query(default=200, ge=1, le=1000),
) -> dict[str, Any]:
    repo = request.app.state.repository
    records = repo.list_audit_provenance(contact_id=contact_id, limit=limit)
    return {"total": len(records), "records": records}


@router.get("/metrics")
async def get_metrics(request: Request) -> dict[str, Any]:
    repo = request.app.state.repository
    settings = request.app.state.settings
    metrics = repo.get_metrics()
    metrics["llm_provider"] = settings.resolve_effective_provider()
    metrics["confidence_threshold"] = settings.confidence_threshold
    metrics["outbox_worker_dispatched"] = request.app.state.outbox_worker.dispatched_count
    return metrics


@router.get("/outbox")
async def list_outbox(
    request: Request,
    status: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
) -> dict[str, Any]:
    repo = request.app.state.repository
    events = repo.list_events(status=status, limit=limit)
    return {"total": len(events), "events": events}
