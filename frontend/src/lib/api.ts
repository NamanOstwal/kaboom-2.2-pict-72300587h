import type {
  AuditProvenanceRecord,
  CanonicalContact,
  HitlReviewItem,
  MetricsResponse,
  OutboxEvent,
  SyncRunResult,
} from "./types";

const API_BASE =
  process.env.NEXT_PUBLIC_API_URL?.replace(/\/$/, "") || "http://localhost:8000";

async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers || {}),
    },
    cache: "no-store",
  });
  if (!res.ok) {
    const detail = await res.text();
    throw new Error(`API error (${res.status}): ${detail}`);
  }
  return res.json() as Promise<T>;
}

export function triggerDryRun(mockLlm: boolean): Promise<SyncRunResult> {
  return apiFetch<SyncRunResult>("/dry-run", {
    method: "POST",
    body: JSON.stringify({ mock_llm: mockLlm }),
  });
}

export function triggerLiveSync(mockLlm: boolean): Promise<SyncRunResult> {
  return apiFetch<SyncRunResult>("/sync", {
    method: "POST",
    body: JSON.stringify({ mock_llm: mockLlm }),
  });
}

export function fetchContacts(
  search?: string
): Promise<{ total: number; contacts: CanonicalContact[] }> {
  const qs = search && search.trim() ? `?search=${encodeURIComponent(search.trim())}` : "";
  return apiFetch(`/contacts${qs}`);
}

export function fetchContactDetail(contactId: string): Promise<{
  contact: CanonicalContact;
  audit_history: AuditProvenanceRecord[];
}> {
  return apiFetch(`/contacts/${encodeURIComponent(contactId)}`);
}

export function fetchHitlQueue(
  status: string = "PENDING"
): Promise<{ total: number; items: HitlReviewItem[] }> {
  return apiFetch(`/hitl?status=${encodeURIComponent(status)}`);
}

export function resolveHitlItem(
  reviewId: string,
  action: "APPROVE_MERGE" | "KEEP_SEPARATE" | "IGNORE",
  reviewerNote?: string
): Promise<{ review: HitlReviewItem; contacts_upserted: number; outbox_events_queued: number }> {
  return apiFetch(`/hitl/${encodeURIComponent(reviewId)}/resolve`, {
    method: "POST",
    body: JSON.stringify({
      action,
      reviewer_note: reviewerNote || null,
    }),
  });
}

export function fetchAuditLog(
  contactId?: string
): Promise<{ total: number; records: AuditProvenanceRecord[] }> {
  const qs = contactId ? `?contact_id=${encodeURIComponent(contactId)}` : "";
  return apiFetch(`/audit${qs}`);
}

export function fetchOutbox(
  status?: string
): Promise<{ total: number; events: OutboxEvent[] }> {
  const qs = status && status !== "ALL" ? `?status=${encodeURIComponent(status)}` : "";
  return apiFetch(`/outbox${qs}`);
}

export function fetchMetrics(): Promise<MetricsResponse> {
  return apiFetch("/metrics");
}
