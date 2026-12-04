"""JSON/CSV CRM export adapters for Salesforce, HubSpot, and unstructured activities."""

from __future__ import annotations

import csv
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from backend.app.domain.exceptions import CRMSourceError
from backend.app.domain.models import ActivityEvidence, RawCRMRecord
from backend.app.ports.crm_source import ActivitySourcePort, CRMConnectorPort


def parse_utc_datetime(value: str | datetime | None) -> datetime:
    """Parse an ISO-8601 string or datetime into a timezone-aware UTC datetime."""
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc) if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if not value or not str(value).strip():
        return datetime(1970, 1, 1, tzinfo=timezone.utc)
    raw = str(value).strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    dt = datetime.fromisoformat(raw)
    return dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def canonical_payload_hash(payload: dict[str, Any]) -> str:
    """Compute a deterministic SHA-256 hex digest of a canonicalized CRM payload."""
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class FileCRMConnectorAdapter(CRMConnectorPort):
    """Reads Salesforce-shaped or HubSpot-shaped JSON/CSV exports with cursor filtering."""

    def __init__(
        self,
        source_system: Literal["salesforce", "hubspot"],
        file_path: Path,
    ) -> None:
        self.source_system = source_system
        self.file_path = Path(file_path)

    def _load_raw_items(self) -> list[dict[str, Any]]:
        if not self.file_path.exists():
            raise CRMSourceError(f"CRM export file not found: {self.file_path}")

        suffix = self.file_path.suffix.lower()
        try:
            if suffix == ".csv":
                with self.file_path.open("r", encoding="utf-8", newline="") as handle:
                    return [dict(row) for row in csv.DictReader(handle)]
            data = json.loads(self.file_path.read_text(encoding="utf-8"))
        except Exception as exc:
            raise CRMSourceError(f"Failed to parse CRM export {self.file_path}: {exc}") from exc

        if isinstance(data, list):
            return data
        if isinstance(data, dict):
            for key in ("contacts", "records", "items"):
                if isinstance(data.get(key), list):
                    return data[key]
        raise CRMSourceError(
            f"Unsupported JSON shape in {self.file_path}; expected list or dict with 'contacts'."
        )

    def _extract_id_and_timestamp(self, item: dict[str, Any]) -> tuple[str, datetime]:
        if self.source_system == "salesforce":
            record_id = item.get("Id") or item.get("id")
            ts_val = item.get("LastModifiedDate") or item.get("updated_at")
        else:
            record_id = item.get("hs_object_id") or item.get("id")
            ts_val = item.get("hs_lastmodifieddate") or item.get("updated_at")

        if not record_id:
            raise CRMSourceError(
                f"Missing record ID in {self.source_system} payload: {list(item.keys())}"
            )
        return str(record_id), parse_utc_datetime(ts_val)

    def fetch_records(
        self,
        since: datetime | None = None,
        until: datetime | None = None,
    ) -> list[RawCRMRecord]:
        """Return RawCRMRecords modified strictly after `since` (and <= `until` if set)."""
        since_utc = parse_utc_datetime(since) if since is not None else None
        until_utc = parse_utc_datetime(until) if until is not None else None

        records: list[RawCRMRecord] = []
        for item in self._load_raw_items():
            record_id, updated_at = self._extract_id_and_timestamp(item)
            # Inclusive lower bound avoids dropping same-second updates; idempotency_log drops exact replays
            if since_utc is not None and updated_at < since_utc:
                continue
            if until_utc is not None and updated_at > until_utc:
                continue
            records.append(
                RawCRMRecord(
                    source_system=self.source_system,
                    source_record_id=record_id,
                    payload_hash=canonical_payload_hash(item),
                    updated_at=updated_at,
                    raw_payload=item,
                )
            )
        records.sort(key=lambda r: (r.updated_at, r.source_record_id))
        return records


class JsonActivityAdapter(ActivitySourcePort):
    """Loads unstructured activity evidence (emails, transcripts, notes, badge scans)."""

    def __init__(self, file_path: Path) -> None:
        self.file_path = Path(file_path)

    def load_activities(self) -> list[ActivityEvidence]:
        if not self.file_path.exists():
            return []
        try:
            raw = json.loads(self.file_path.read_text(encoding="utf-8"))
        except Exception as exc:
            raise CRMSourceError(f"Failed to parse activities file {self.file_path}: {exc}") from exc

        items = raw.get("activities", []) if isinstance(raw, dict) else raw
        activities: list[ActivityEvidence] = []
        for entry in items:
            normalized_entry = dict(entry)
            normalized_entry["timestamp"] = parse_utc_datetime(entry.get("timestamp"))
            activities.append(ActivityEvidence.model_validate(normalized_entry))
        return activities
