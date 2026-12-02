"""Abstract CRM source connector port for Hexagonal ingestion."""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime
from typing import Literal

from backend.app.domain.models import ActivityEvidence, RawCRMRecord


class CRMConnectorPort(ABC):
    """Port for reading contact records from an upstream CRM source."""

    source_system: Literal["salesforce", "hubspot"]

    @abstractmethod
    def fetch_records(
        self,
        since: datetime | None = None,
        until: datetime | None = None,
    ) -> list[RawCRMRecord]:
        """Fetch raw CRM records updated strictly after `since` (and optionally <= `until`)."""


class ActivitySourcePort(ABC):
    """Port for reading unstructured sales activities (emails, transcripts, notes)."""

    @abstractmethod
    def load_activities(self) -> list[ActivityEvidence]:
        """Return all available unstructured activity evidence items."""
