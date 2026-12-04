"""SQLite WAL state repository and transactional outbox adapter.

Implements single-transaction batched writes using BEGIN IMMEDIATE with zero
per-row commits inside pipeline loops.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from backend.app.domain.exceptions import (
    InvalidReviewActionError,
    ReviewNotFoundError,
    StorageTransactionError,
)
from backend.app.domain.models import (
    ActivityEvidence,
    AuditProvenanceRecord,
    CanonicalContact,
    ConflictResolutionDecision,
    HitlReviewItem,
    OutboxEvent,
    SyncBatchPayload,
)
from backend.app.ports.repository import OutboxPort, StateRepositoryPort

EPOCH_UTC = datetime(1970, 1, 1, tzinfo=timezone.utc)


def _fmt_utc(dt: datetime) -> str:
    utc = dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    return utc.strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _parse_utc(value: str) -> datetime:
    if value.endswith("Z"):
        value = value[:-1] + "+00:00"
    dt = datetime.fromisoformat(value)
    return dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


class SQLiteStateRepository(StateRepositoryPort, OutboxPort):
    """Thread-safe SQLite WAL repository implementing StateRepositoryPort and OutboxPort."""

    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self.init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(
            str(self.db_path),
            timeout=30.0,
            isolation_level=None,
            check_same_thread=False,
        )
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        return conn

    def init_schema(self) -> None:
        """Create required tables and indexes if absent."""
        statements = [
            """
            CREATE TABLE IF NOT EXISTS sync_cursors (
                source_system TEXT PRIMARY KEY,
                last_synced_at TEXT NOT NULL,
                records_processed INTEGER DEFAULT 0
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS idempotency_log (
                idempotency_key TEXT PRIMARY KEY,
                source_system TEXT,
                source_record_id TEXT,
                processed_at TEXT
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS unified_contacts (
                contact_id TEXT PRIMARY KEY,
                payload_json TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS audit_provenance (
                audit_id TEXT PRIMARY KEY,
                sync_run_id TEXT,
                contact_id TEXT,
                action TEXT,
                confidence REAL,
                traces_json TEXT NOT NULL,
                created_at TEXT
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS hitl_review_queue (
                review_id TEXT PRIMARY KEY,
                cluster_id TEXT,
                candidate_records_json TEXT,
                evidence_json TEXT,
                proposed_decision_json TEXT,
                status TEXT DEFAULT 'PENDING',
                reviewer_note TEXT,
                created_at TEXT
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS outbox_events (
                event_id TEXT PRIMARY KEY,
                aggregate_id TEXT,
                event_type TEXT,
                payload_json TEXT,
                status TEXT DEFAULT 'PENDING',
                created_at TEXT
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_audit_contact_id ON audit_provenance(contact_id)",
            "CREATE INDEX IF NOT EXISTS idx_hitl_status ON hitl_review_queue(status)",
            "CREATE INDEX IF NOT EXISTS idx_outbox_status_created ON outbox_events(status, created_at)",
        ]
        with self._lock:
            conn = self._connect()
            try:
                conn.execute("BEGIN IMMEDIATE;")
                for stmt in statements:
                    conn.execute(stmt)
                conn.execute("COMMIT;")
            except Exception as exc:
                if conn.in_transaction:
                    conn.execute("ROLLBACK;")
                raise StorageTransactionError(f"Failed to initialize SQLite schema: {exc}") from exc
            finally:
                conn.close()

    def get_cursor(self, source_system: str) -> datetime:
        with self._lock:
            conn = self._connect()
            try:
                row = conn.execute(
                    "SELECT last_synced_at FROM sync_cursors WHERE source_system = ?",
                    (source_system,),
                ).fetchone()
                if not row:
                    return EPOCH_UTC
                return _parse_utc(row["last_synced_at"])
            finally:
                conn.close()

    def get_existing_idempotency_keys(self, keys: list[str]) -> set[str]:
        if not keys:
            return set()
        found: set[str] = set()
        with self._lock:
            conn = self._connect()
            try:
                chunk_size = 500
                for start in range(0, len(keys), chunk_size):
                    chunk = keys[start : start + chunk_size]
                    placeholders = ",".join("?" for _ in chunk)
                    rows = conn.execute(
                        f"SELECT idempotency_key FROM idempotency_log WHERE idempotency_key IN ({placeholders})",
                        chunk,
                    ).fetchall()
                    found.update(row["idempotency_key"] for row in rows)
                return found
            finally:
                conn.close()

    def list_unified_contacts(self, search: str | None = None) -> list[CanonicalContact]:
        with self._lock:
            conn = self._connect()
            try:
                rows = conn.execute(
                    "SELECT payload_json FROM unified_contacts ORDER BY updated_at DESC"
                ).fetchall()
                contacts = [
                    CanonicalContact.model_validate_json(row["payload_json"]) for row in rows
                ]
                if search and search.strip():
                    q = search.strip().lower()
                    contacts = [
                        c
                        for c in contacts
                        if q in c.full_name.lower()
                        or (c.primary_email and q in c.primary_email.lower())
                        or (c.company_name and q in c.company_name.lower())
                        or (c.canonical_title and q in c.canonical_title.lower())
                        or any(q in v.lower() for v in c.source_links.values())
                    ]
                return contacts
            finally:
                conn.close()

    def get_unified_contact(self, contact_id: str) -> CanonicalContact | None:
        with self._lock:
            conn = self._connect()
            try:
                row = conn.execute(
                    "SELECT payload_json FROM unified_contacts WHERE contact_id = ?",
                    (contact_id,),
                ).fetchone()
                if not row:
                    return None
                return CanonicalContact.model_validate_json(row["payload_json"])
            finally:
                conn.close()

    def commit_sync_batch(self, batch: SyncBatchPayload) -> None:
        """Persist the entire sync run output in ONE atomic BEGIN IMMEDIATE transaction."""
        with self._lock:
            conn = self._connect()
            try:
                conn.execute("BEGIN IMMEDIATE;")

                if batch.contacts_to_upsert:
                    conn.executemany(
                        """
                        INSERT INTO unified_contacts (contact_id, payload_json, updated_at)
                        VALUES (?, ?, ?)
                        ON CONFLICT(contact_id) DO UPDATE SET
                            payload_json = excluded.payload_json,
                            updated_at = excluded.updated_at
                        """,
                        [
                            (c.contact_id, c.model_dump_json(), _fmt_utc(c.last_updated_at))
                            for c in batch.contacts_to_upsert
                        ],
                    )

                if batch.audit_records:
                    conn.executemany(
                        """
                        INSERT OR REPLACE INTO audit_provenance
                            (audit_id, sync_run_id, contact_id, action, confidence, traces_json, created_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                        """,
                        [
                            (
                                a.audit_id,
                                a.sync_run_id,
                                a.contact_id,
                                a.action,
                                a.confidence,
                                json.dumps([t.model_dump(mode="json") for t in a.traces]),
                                _fmt_utc(a.created_at),
                            )
                            for a in batch.audit_records
                        ],
                    )

                if batch.hitl_items:
                    conn.executemany(
                        """
                        INSERT INTO hitl_review_queue
                            (review_id, cluster_id, candidate_records_json, evidence_json,
                             proposed_decision_json, status, reviewer_note, created_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT(review_id) DO UPDATE SET
                            candidate_records_json = excluded.candidate_records_json,
                            evidence_json = excluded.evidence_json,
                            proposed_decision_json = excluded.proposed_decision_json
                        WHERE hitl_review_queue.status = 'PENDING'
                        """,
                        [
                            (
                                h.review_id,
                                h.cluster_id,
                                json.dumps(
                                    [c.model_dump(mode="json") for c in h.candidate_records]
                                ),
                                json.dumps([e.model_dump(mode="json") for e in h.evidence]),
                                h.proposed_decision.model_dump_json(),
                                h.status,
                                h.reviewer_note,
                                _fmt_utc(h.created_at),
                            )
                            for h in batch.hitl_items
                        ],
                    )

                if batch.outbox_events:
                    conn.executemany(
                        """
                        INSERT OR IGNORE INTO outbox_events
                            (event_id, aggregate_id, event_type, payload_json, status, created_at)
                        VALUES (?, ?, ?, ?, ?, ?)
                        """,
                        [
                            (
                                e.event_id,
                                e.aggregate_id,
                                e.event_type,
                                json.dumps(e.payload_json),
                                e.status,
                                _fmt_utc(e.created_at),
                            )
                            for e in batch.outbox_events
                        ],
                    )

                if batch.idempotency_entries:
                    conn.executemany(
                        """
                        INSERT OR IGNORE INTO idempotency_log
                            (idempotency_key, source_system, source_record_id, processed_at)
                        VALUES (?, ?, ?, ?)
                        """,
                        [
                            (
                                i.idempotency_key,
                                i.source_system,
                                i.source_record_id,
                                _fmt_utc(i.processed_at),
                            )
                            for i in batch.idempotency_entries
                        ],
                    )

                if batch.cursor_advances:
                    conn.executemany(
                        """
                        INSERT INTO sync_cursors (source_system, last_synced_at, records_processed)
                        VALUES (?, ?, ?)
                        ON CONFLICT(source_system) DO UPDATE SET
                            last_synced_at = CASE
                                WHEN excluded.last_synced_at > sync_cursors.last_synced_at
                                THEN excluded.last_synced_at
                                ELSE sync_cursors.last_synced_at
                            END,
                            records_processed = COALESCE(sync_cursors.records_processed, 0) + excluded.records_processed
                        """,
                        [
                            (
                                cur.source_system,
                                _fmt_utc(cur.last_synced_at),
                                cur.records_processed,
                            )
                            for cur in batch.cursor_advances
                        ],
                    )

                conn.execute("COMMIT;")
            except Exception as exc:
                if conn.in_transaction:
                    conn.execute("ROLLBACK;")
                raise StorageTransactionError(f"Batched SQLite commit failed: {exc}") from exc
            finally:
                conn.close()

    def _row_to_hitl_item(self, row: sqlite3.Row) -> HitlReviewItem:
        candidates = [
            CanonicalContact.model_validate(item)
            for item in json.loads(row["candidate_records_json"])
        ]
        evidence = [
            ActivityEvidence.model_validate(item)
            for item in json.loads(row["evidence_json"])
        ]
        proposed = ConflictResolutionDecision.model_validate_json(row["proposed_decision_json"])
        return HitlReviewItem(
            review_id=row["review_id"],
            cluster_id=row["cluster_id"],
            candidate_records=candidates,
            evidence=evidence,
            proposed_decision=proposed,
            status=row["status"],
            reviewer_note=row["reviewer_note"],
            created_at=_parse_utc(row["created_at"]),
        )

    def list_hitl_reviews(self, status: str | None = "PENDING") -> list[HitlReviewItem]:
        with self._lock:
            conn = self._connect()
            try:
                if status is None or status == "ALL":
                    rows = conn.execute(
                        "SELECT * FROM hitl_review_queue ORDER BY created_at DESC"
                    ).fetchall()
                else:
                    rows = conn.execute(
                        "SELECT * FROM hitl_review_queue WHERE status = ? ORDER BY created_at DESC",
                        (status,),
                    ).fetchall()
                return [self._row_to_hitl_item(row) for row in rows]
            finally:
                conn.close()

    def get_hitl_review(self, review_id: str) -> HitlReviewItem | None:
        with self._lock:
            conn = self._connect()
            try:
                row = conn.execute(
                    "SELECT * FROM hitl_review_queue WHERE review_id = ?",
                    (review_id,),
                ).fetchone()
                return self._row_to_hitl_item(row) if row else None
            finally:
                conn.close()

    def resolve_hitl_review(
        self,
        review_id: str,
        resolution_status: str,
        reviewer_note: str | None,
        contacts_to_upsert: list[CanonicalContact],
        audit_records: list[AuditProvenanceRecord],
        outbox_events: list[OutboxEvent],
    ) -> HitlReviewItem:
        allowed = {"APPROVED_MERGE", "KEPT_SEPARATE", "IGNORED"}
        if resolution_status not in allowed:
            raise InvalidReviewActionError(
                f"Invalid HITL resolution status {resolution_status}; expected one of {allowed}"
            )
        with self._lock:
            conn = self._connect()
            try:
                conn.execute("BEGIN IMMEDIATE;")
                existing = conn.execute(
                    "SELECT * FROM hitl_review_queue WHERE review_id = ?",
                    (review_id,),
                ).fetchone()
                if not existing:
                    conn.execute("ROLLBACK;")
                    raise ReviewNotFoundError(f"HITL review not found: {review_id}")
                if existing["status"] != "PENDING":
                    conn.execute("ROLLBACK;")
                    raise InvalidReviewActionError(
                        f"HITL review {review_id} is already resolved ({existing['status']})."
                    )

                conn.execute(
                    """
                    UPDATE hitl_review_queue
                    SET status = ?, reviewer_note = ?
                    WHERE review_id = ?
                    """,
                    (resolution_status, reviewer_note, review_id),
                )

                if contacts_to_upsert:
                    conn.executemany(
                        """
                        INSERT INTO unified_contacts (contact_id, payload_json, updated_at)
                        VALUES (?, ?, ?)
                        ON CONFLICT(contact_id) DO UPDATE SET
                            payload_json = excluded.payload_json,
                            updated_at = excluded.updated_at
                        """,
                        [
                            (c.contact_id, c.model_dump_json(), _fmt_utc(c.last_updated_at))
                            for c in contacts_to_upsert
                        ],
                    )

                if audit_records:
                    conn.executemany(
                        """
                        INSERT OR REPLACE INTO audit_provenance
                            (audit_id, sync_run_id, contact_id, action, confidence, traces_json, created_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                        """,
                        [
                            (
                                rec.audit_id,
                                rec.sync_run_id,
                                rec.contact_id,
                                rec.action,
                                rec.confidence,
                                json.dumps([t.model_dump(mode="json") for t in rec.traces]),
                                _fmt_utc(rec.created_at),
                            )
                            for rec in audit_records
                        ],
                    )

                if outbox_events:
                    conn.executemany(
                        """
                        INSERT OR IGNORE INTO outbox_events
                            (event_id, aggregate_id, event_type, payload_json, status, created_at)
                        VALUES (?, ?, ?, ?, ?, ?)
                        """,
                        [
                            (
                                e.event_id,
                                e.aggregate_id,
                                e.event_type,
                                json.dumps(e.payload_json),
                                e.status,
                                _fmt_utc(e.created_at),
                            )
                            for e in outbox_events
                        ],
                    )

                updated_row = conn.execute(
                    "SELECT * FROM hitl_review_queue WHERE review_id = ?",
                    (review_id,),
                ).fetchone()
                conn.execute("COMMIT;")
                return self._row_to_hitl_item(updated_row)
            except (ReviewNotFoundError, InvalidReviewActionError):
                raise
            except Exception as exc:
                if conn.in_transaction:
                    conn.execute("ROLLBACK;")
                raise StorageTransactionError(f"Failed to resolve HITL item {review_id}: {exc}") from exc
            finally:
                conn.close()

    def list_audit_provenance(
        self, contact_id: str | None = None, limit: int = 200
    ) -> list[AuditProvenanceRecord]:
        with self._lock:
            conn = self._connect()
            try:
                if contact_id:
                    rows = conn.execute(
                        """
                        SELECT * FROM audit_provenance
                        WHERE contact_id = ?
                        ORDER BY created_at DESC
                        LIMIT ?
                        """,
                        (contact_id, limit),
                    ).fetchall()
                else:
                    rows = conn.execute(
                        """
                        SELECT * FROM audit_provenance
                        ORDER BY created_at DESC
                        LIMIT ?
                        """,
                        (limit,),
                    ).fetchall()
                return [
                    AuditProvenanceRecord(
                        audit_id=r["audit_id"],
                        sync_run_id=r["sync_run_id"],
                        contact_id=r["contact_id"],
                        action=r["action"],
                        confidence=r["confidence"],
                        traces=json.loads(r["traces_json"]),
                        created_at=_parse_utc(r["created_at"]),
                    )
                    for r in rows
                ]
            finally:
                conn.close()

    def fetch_pending_events(self, limit: int = 50) -> list[OutboxEvent]:
        with self._lock:
            conn = self._connect()
            try:
                rows = conn.execute(
                    """
                    SELECT * FROM outbox_events
                    WHERE status = 'PENDING'
                    ORDER BY created_at ASC
                    LIMIT ?
                    """,
                    (limit,),
                ).fetchall()
                return [
                    OutboxEvent(
                        event_id=r["event_id"],
                        aggregate_id=r["aggregate_id"],
                        event_type=r["event_type"],
                        payload_json=json.loads(r["payload_json"]),
                        status=r["status"],
                        created_at=_parse_utc(r["created_at"]),
                    )
                    for r in rows
                ]
            finally:
                conn.close()

    def mark_events_dispatched(self, event_ids: list[str]) -> None:
        if not event_ids:
            return
        with self._lock:
            conn = self._connect()
            try:
                conn.execute("BEGIN IMMEDIATE;")
                placeholders = ",".join("?" for _ in event_ids)
                conn.execute(
                    f"UPDATE outbox_events SET status = 'DISPATCHED' WHERE event_id IN ({placeholders})",
                    event_ids,
                )
                conn.execute("COMMIT;")
            except Exception as exc:
                if conn.in_transaction:
                    conn.execute("ROLLBACK;")
                raise StorageTransactionError(f"Failed to mark outbox events dispatched: {exc}") from exc
            finally:
                conn.close()

    def list_events(self, status: str | None = None, limit: int = 100) -> list[OutboxEvent]:
        with self._lock:
            conn = self._connect()
            try:
                if status:
                    rows = conn.execute(
                        "SELECT * FROM outbox_events WHERE status = ? ORDER BY created_at DESC LIMIT ?",
                        (status, limit),
                    ).fetchall()
                else:
                    rows = conn.execute(
                        "SELECT * FROM outbox_events ORDER BY created_at DESC LIMIT ?",
                        (limit,),
                    ).fetchall()
                return [
                    OutboxEvent(
                        event_id=r["event_id"],
                        aggregate_id=r["aggregate_id"],
                        event_type=r["event_type"],
                        payload_json=json.loads(r["payload_json"]),
                        status=r["status"],
                        created_at=_parse_utc(r["created_at"]),
                    )
                    for r in rows
                ]
            finally:
                conn.close()

    def get_metrics(self) -> dict[str, Any]:
        with self._lock:
            conn = self._connect()
            try:
                journal_mode = conn.execute("PRAGMA journal_mode;").fetchone()[0]
                synchronous_mode = conn.execute("PRAGMA synchronous;").fetchone()[0]
                cursors = [
                    dict(r)
                    for r in conn.execute("SELECT * FROM sync_cursors ORDER BY source_system").fetchall()
                ]
                contacts_count = conn.execute("SELECT COUNT(*) FROM unified_contacts").fetchone()[0]
                idempotency_count = conn.execute("SELECT COUNT(*) FROM idempotency_log").fetchone()[0]
                audit_count = conn.execute("SELECT COUNT(*) FROM audit_provenance").fetchone()[0]
                hitl_counts = {
                    r["status"]: r["cnt"]
                    for r in conn.execute(
                        "SELECT status, COUNT(*) AS cnt FROM hitl_review_queue GROUP BY status"
                    ).fetchall()
                }
                outbox_counts = {
                    r["status"]: r["cnt"]
                    for r in conn.execute(
                        "SELECT status, COUNT(*) AS cnt FROM outbox_events GROUP BY status"
                    ).fetchall()
                }
                return {
                    "sqlite_journal_mode": journal_mode,
                    "sqlite_synchronous": synchronous_mode,
                    "cursors": cursors,
                    "unified_contacts": contacts_count,
                    "idempotency_keys": idempotency_count,
                    "audit_entries": audit_count,
                    "hitl_queue": hitl_counts,
                    "outbox_events": outbox_counts,
                }
            finally:
                conn.close()
