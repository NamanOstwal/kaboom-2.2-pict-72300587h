"""Abstract storage and transactional outbox ports."""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime
from typing import Any

from backend.app.domain.models import (
    AuditProvenanceRecord,
    CanonicalContact,
    FieldResolutionTrace,
    HitlReviewItem,
    OutboxEvent,
    SyncBatchPayload,
)


class StateRepositoryPort(ABC):
    """Port for persistent sync state, contacts, idempotency, HITL queue, and provenance."""

    @abstractmethod
    def init_schema(self) -> None:
        """Initialize backing tables and pragmas."""

    @abstractmethod
    def get_cursor(self, source_system: str) -> datetime:
        """Return the last synced UTC timestamp for `source_system` (epoch if never synced)."""

    @abstractmethod
    def get_existing_idempotency_keys(self, keys: list[str]) -> set[str]:
        """Return the subset of `keys` already processed in idempotency_log."""

    @abstractmethod
    def list_unified_contacts(self, search: str | None = None) -> list[CanonicalContact]:
        """Return persisted canonical contacts, optionally filtered by query string."""

    @abstractmethod
    def get_unified_contact(self, contact_id: str) -> CanonicalContact | None:
        """Return a single canonical contact by deterministic contact_id."""

    @abstractmethod
    def commit_sync_batch(self, batch: SyncBatchPayload) -> None:
        """Persist contacts, audit entries, HITL items, outbox, idempotency, and cursors atomically."""

    @abstractmethod
    def list_hitl_reviews(self, status: str | None = "PENDING") -> list[HitlReviewItem]:
        """List HITL review queue items filtered by status (or all if status is None)."""

    @abstractmethod
    def get_hitl_review(self, review_id: str) -> HitlReviewItem | None:
        """Fetch a single HITL review item."""

    @abstractmethod
    def resolve_hitl_review(
        self,
        review_id: str,
        resolution_status: str,
        reviewer_note: str | None,
        contacts_to_upsert: list[CanonicalContact],
        audit_records: list[AuditProvenanceRecord],
        outbox_events: list[OutboxEvent],
    ) -> HitlReviewItem:
        """Atomically update a HITL item, upsert contacts, write audit log, and enqueue outbox."""

    @abstractmethod
    def list_audit_provenance(
        self, contact_id: str | None = None, limit: int = 200
    ) -> list[AuditProvenanceRecord]:
        """List audit provenance entries, optionally filtered by contact_id."""

    @abstractmethod
    def get_metrics(self) -> dict[str, Any]:
        """Return operational metrics (cursors, contacts count, HITL queue counts, outbox stats)."""


class OutboxPort(ABC):
    """Port for transactional outbox event queueing and asynchronous worker dispatch."""

    @abstractmethod
    def fetch_pending_events(self, limit: int = 50) -> list[OutboxEvent]:
        """Fetch pending outbox events ordered by creation time."""

    @abstractmethod
    def mark_events_dispatched(self, event_ids: list[str]) -> None:
        """Mark processed outbox events as DISPATCHED."""

    @abstractmethod
    def list_events(self, status: str | None = None, limit: int = 100) -> list[OutboxEvent]:
        """Inspect outbox events for observability."""
