"""Abstract AI conflict adjudicator port."""

from __future__ import annotations

from abc import ABC, abstractmethod

from backend.app.domain.models import (
    ActivityEvidence,
    CanonicalContact,
    ConflictResolutionDecision,
    RawCRMRecord,
)


class ConflictAdjudicatorPort(ABC):
    """Port for evidence-grounded conflict adjudication across CRM records."""

    @abstractmethod
    async def adjudicate(
        self,
        cluster_id: str,
        candidates: list[CanonicalContact],
        raw_records: list[RawCRMRecord],
        evidence: list[ActivityEvidence],
    ) -> ConflictResolutionDecision:
        """Evaluate conflicting candidate contacts using structured CRM fields and activity snippets."""
