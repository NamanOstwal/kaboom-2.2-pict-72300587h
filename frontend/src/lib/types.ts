export interface FieldResolutionTrace {
  field_name: string;
  chosen_value: unknown;
  rejected_value?: unknown;
  winning_source: string;
  rule_applied: string;
  evidence_id: string;
  rationale: string;
}

export interface CanonicalContact {
  contact_id: string;
  full_name: string;
  normalized_name: string;
  primary_email: string | null;
  secondary_emails: string[];
  is_shared_inbox: boolean;
  phone_e164: string | null;
  raw_title: string | null;
  canonical_title: string | null;
  seniority: "IC" | "Manager" | "Director" | "VP" | "C-Level" | "Unknown";
  company_name: string | null;
  company_domain: string | null;
  source_links: Record<string, string>;
  last_updated_at: string;
}

export interface ActivityEvidence {
  activity_id: string;
  type: "email" | "call_transcript" | "meeting_note" | "badge_scan";
  timestamp: string;
  participants: string[];
  snippet: string;
  account_name?: string | null;
  subject?: string | null;
}

export interface ConflictResolutionDecision {
  cluster_id: string;
  action: "AUTO_MERGE" | "KEEP_SEPARATE" | "NO_OP" | "FLAG_FOR_HUMAN";
  confidence_score: number;
  merged_contact: CanonicalContact | null;
  separate_contacts: CanonicalContact[];
  field_traces: FieldResolutionTrace[];
  summary_reasoning: string;
  ambiguity_reason: string | null;
}

export interface SyncDiffItem {
  operation: "CREATE" | "UPDATE" | "NO_OP" | "FLAG_FOR_HUMAN";
  target_contact_id: string;
  source_ids: Record<string, string>;
  before_state: Record<string, unknown> | null;
  after_state: Record<string, unknown> | null;
  field_diffs: FieldResolutionTrace[];
  action: string;
  confidence_score: number;
  summary_reasoning: string;
}

export interface SyncRunResult {
  sync_run_id: string;
  dry_run: boolean;
  started_at: string;
  completed_at: string;
  duration_ms: number;
  cursors_before: Record<string, string>;
  cursors_after: Record<string, string>;
  fetched_records: number;
  skipped_idempotent: number;
  records_processed: number;
  clusters_evaluated: number;
  fast_path_resolved: number;
  llm_adjudicated: number;
  created: number;
  updated: number;
  merged: number;
  kept_separate: number;
  flagged_for_human: number;
  no_ops: number;
  outbox_events_queued: number;
  diffs: SyncDiffItem[];
}

export interface HitlReviewItem {
  review_id: string;
  cluster_id: string;
  candidate_records: CanonicalContact[];
  evidence: ActivityEvidence[];
  proposed_decision: ConflictResolutionDecision;
  status: "PENDING" | "APPROVED_MERGE" | "KEPT_SEPARATE" | "IGNORED";
  reviewer_note: string | null;
  created_at: string;
}

export interface AuditProvenanceRecord {
  audit_id: string;
  sync_run_id: string;
  contact_id: string;
  action: string;
  confidence: number;
  traces: FieldResolutionTrace[];
  created_at: string;
}

export interface OutboxEvent {
  event_id: string;
  aggregate_id: string;
  event_type: string;
  payload_json: Record<string, unknown>;
  status: "PENDING" | "DISPATCHED" | "FAILED";
  created_at: string;
}

export interface MetricsResponse {
  sqlite_journal_mode: string;
  sqlite_synchronous: number;
  cursors: Array<{
    source_system: string;
    last_synced_at: string;
    records_processed: number;
  }>;
  unified_contacts: number;
  idempotency_keys: number;
  audit_entries: number;
  hitl_queue: Record<string, number>;
  outbox_events: Record<string, number>;
  llm_provider: string;
  confidence_threshold: number;
  outbox_worker_dispatched: number;
}
