"""Strict Pydantic v2 domain schemas for Cross-CRM Sync & Conflict Resolution."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator


def utc_now() -> datetime:
    """Return timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


class RawCRMRecord(BaseModel):
    """Normalized envelope around a raw Salesforce or HubSpot record."""

    source_system: Literal["salesforce", "hubspot"]
    source_record_id: str
    payload_hash: str
    updated_at: datetime
    raw_payload: dict[str, Any]

    @property
    def composite_key(self) -> str:
        return f"{self.source_system}:{self.source_record_id}"


class Account(BaseModel):
    """B2B customer account record."""

    account_id: str
    name: str
    domain: str | None = None
    industry: str | None = None
    tier: str | None = None
    owner_rep: str | None = None
    annual_revenue: float | None = None
    source_links: dict[str, str] = Field(default_factory=dict)


class Opportunity(BaseModel):
    """B2B sales opportunity / deal associated with an account and contact."""

    opportunity_id: str
    name: str
    account_name: str
    primary_contact_source_id: str | None = None
    stage: str
    amount: float | None = None
    close_date: str | None = None
    source_system: Literal["salesforce", "hubspot"]


class CanonicalContact(BaseModel):
    """Unified, normalized representation of a B2B CRM contact."""

    contact_id: str
    full_name: str
    normalized_name: str
    primary_email: str | None = None
    secondary_emails: list[str] = Field(default_factory=list)
    is_shared_inbox: bool = False
    phone_e164: str | None = None
    raw_title: str | None = None
    canonical_title: str | None = None
    seniority: Literal["IC", "Manager", "Director", "VP", "C-Level", "Unknown"] = "Unknown"
    company_name: str | None = None
    company_domain: str | None = None
    source_links: dict[str, str] = Field(default_factory=dict)
    last_updated_at: datetime


class ActivityEvidence(BaseModel):
    """Unstructured sales activity context used to ground conflict resolutions."""

    activity_id: str
    type: Literal["email", "call_transcript", "meeting_note", "badge_scan"]
    timestamp: datetime
    participants: list[str] = Field(default_factory=list)
    snippet: str
    account_name: str | None = None
    subject: str | None = None


class FieldResolutionTrace(BaseModel):
    """Evidence-grounded provenance entry for a single resolved field or decision."""

    field_name: str
    chosen_value: Any
    rejected_value: Any = None
    winning_source: str
    rule_applied: str
    evidence_id: str
    rationale: str


class ConflictResolutionDecision(BaseModel):
    """Structured output enforced on LLM adjudication and deterministic resolution."""

    cluster_id: str
    action: Literal["AUTO_MERGE", "KEEP_SEPARATE", "NO_OP", "FLAG_FOR_HUMAN"]
    confidence_score: float = Field(ge=0.0, le=1.0)
    merged_contact: CanonicalContact | None = None
    separate_contacts: list[CanonicalContact] = Field(default_factory=list)
    field_traces: list[FieldResolutionTrace] = Field(default_factory=list)
    summary_reasoning: str
    ambiguity_reason: str | None = None

    @model_validator(mode="after")
    def validate_ambiguity_reason_when_flagged(self) -> ConflictResolutionDecision:
        if self.action == "FLAG_FOR_HUMAN" and (
            not self.ambiguity_reason or not self.ambiguity_reason.strip()
        ):
            raise ValueError("ambiguity_reason is required whenever action == 'FLAG_FOR_HUMAN'")
        return self


class SyncDiffItem(BaseModel):
    """Diff representation for Dry-Run previews and Outbox event construction."""

    operation: Literal["CREATE", "UPDATE", "NO_OP", "FLAG_FOR_HUMAN"]
    target_contact_id: str
    source_ids: dict[str, str] = Field(default_factory=dict)
    before_state: dict[str, Any] | None = None
    after_state: dict[str, Any] | None = None
    field_diffs: list[FieldResolutionTrace] = Field(default_factory=list)
    action: str = ""
    confidence_score: float = 1.0
    summary_reasoning: str = ""


class OutboxEvent(BaseModel):
    """Transactional outbox message queued for asynchronous downstream CRM egress."""

    event_id: str
    aggregate_id: str
    event_type: str
    payload_json: dict[str, Any]
    status: Literal["PENDING", "DISPATCHED", "FAILED"] = "PENDING"
    created_at: datetime = Field(default_factory=utc_now)


class AuditProvenanceRecord(BaseModel):
    """Immutable audit trail entry persisted per cluster resolution."""

    audit_id: str
    sync_run_id: str
    contact_id: str
    action: str
    confidence: float
    traces: list[FieldResolutionTrace] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=utc_now)


class HitlReviewItem(BaseModel):
    """Human-in-the-Loop review queue entry for ambiguous or shared-inbox clusters."""

    review_id: str
    cluster_id: str
    candidate_records: list[CanonicalContact]
    evidence: list[ActivityEvidence] = Field(default_factory=list)
    proposed_decision: ConflictResolutionDecision
    status: Literal["PENDING", "APPROVED_MERGE", "KEPT_SEPARATE", "IGNORED"] = "PENDING"
    reviewer_note: str | None = None
    created_at: datetime = Field(default_factory=utc_now)


class IdempotencyEntry(BaseModel):
    """Processed record hash stored to drop duplicate sync payloads in O(1)."""

    idempotency_key: str
    source_system: Literal["salesforce", "hubspot"]
    source_record_id: str
    processed_at: datetime = Field(default_factory=utc_now)


class CursorAdvance(BaseModel):
    """Cursor water-mark update per CRM source."""

    source_system: Literal["salesforce", "hubspot"]
    last_synced_at: datetime
    records_processed: int


class SyncBatchPayload(BaseModel):
    """In-memory accumulation unit committed in one atomic BEGIN IMMEDIATE transaction."""

    contacts_to_upsert: list[CanonicalContact] = Field(default_factory=list)
    audit_records: list[AuditProvenanceRecord] = Field(default_factory=list)
    hitl_items: list[HitlReviewItem] = Field(default_factory=list)
    outbox_events: list[OutboxEvent] = Field(default_factory=list)
    idempotency_entries: list[IdempotencyEntry] = Field(default_factory=list)
    cursor_advances: list[CursorAdvance] = Field(default_factory=list)
