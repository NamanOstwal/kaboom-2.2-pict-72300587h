"""Domain-specific exceptions for Cross-CRM ingestion, storage, and adjudication."""

from __future__ import annotations


class SyncDomainError(Exception):
    """Base exception for Cross-CRM sync domain errors."""


class CRMSourceError(SyncDomainError):
    """Raised when a CRM export cannot be read or fails schema parsing."""


class StorageTransactionError(SyncDomainError):
    """Raised when a SQLite repository operation or batched transaction fails."""


class AdjudicationError(SyncDomainError):
    """Raised when an LLM adjudicator fails schema validation or exhausts retries."""


class ReviewNotFoundError(SyncDomainError):
    """Raised when a HITL review item cannot be located."""


class InvalidReviewActionError(SyncDomainError):
    """Raised when an unsupported HITL resolution action is requested."""
