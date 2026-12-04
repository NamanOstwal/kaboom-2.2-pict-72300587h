"use client";

import React, { useState } from "react";
import {
  AlertOctagon,
  Building2,
  Check,
  Clock,
  GitFork,
  Mail,
  MessageSquareText,
  Phone,
  ShieldAlert,
  XCircle,
} from "lucide-react";
import type { HitlReviewItem } from "@/lib/types";
import { CrmBadge } from "@/components/CrmBadge";

interface HitlCardProps {
  item: HitlReviewItem;
  onResolve: (
    reviewId: string,
    action: "APPROVE_MERGE" | "KEEP_SEPARATE" | "IGNORE",
    note?: string
  ) => Promise<void>;
}

const STATUS_STYLES: Record<HitlReviewItem["status"], string> = {
  PENDING: "border-[#ad30a542] bg-[#ad30a514] text-[#83247d]",
  APPROVED_MERGE: "border-[#0e9e5438] bg-[#0e9e5412] text-[#0e9e54]",
  KEPT_SEPARATE: "border-[#2a6fdb38] bg-[#2a6fdb12] text-[#2a6fdb]",
  IGNORED: "border-black/10 bg-[#f6f6f6] text-[#16121a80]",
};

export function HitlCard({ item, onResolve }: HitlCardProps) {
  const [note, setNote] = useState("");
  const [submitting, setSubmitting] = useState<string | null>(null);

  const handleAction = async (action: "APPROVE_MERGE" | "KEEP_SEPARATE" | "IGNORE") => {
    setSubmitting(action);
    try {
      await onResolve(item.review_id, action, note.trim() || undefined);
    } finally {
      setSubmitting(null);
    }
  };

  return (
    <div className="rounded-2xl border border-black/10 bg-white shadow-[0_1px_3px_rgba(22,18,26,0.04)] overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-black/[0.06] bg-[#f8f8f8] px-6 py-3.5">
        <div className="flex flex-wrap items-center gap-2.5">
          <span
            className={`rounded-full border px-3 py-0.5 font-mono text-[11px] font-semibold ${STATUS_STYLES[item.status]}`}
          >
            {item.status}
          </span>
          <span className="font-mono text-xs font-medium text-[#16121a]">
            {item.review_id}
          </span>
          <span className="font-mono text-xs text-[#16121a57]">{item.cluster_id}</span>
        </div>
        <span className="rounded-full border border-[#b3261e33] bg-[#b3261e0d] px-3 py-0.5 font-mono text-[11px] font-medium text-[#b3261e]">
          AI Confidence {(item.proposed_decision.confidence_score * 100).toFixed(0)}%
        </span>
      </div>

      <div className="p-6 space-y-5">
        <div className="flex items-start gap-3 rounded-xl border border-[#ad30a538] bg-[#ad30a50a] p-4 text-sm text-[#16121a]">
          <AlertOctagon className="h-5 w-5 text-[#ad30a5] shrink-0 mt-0.5" />
          <div>
            <div className="font-display text-sm font-medium text-[#6f1f6a]">
              AI Escalated to Human Governance
            </div>
            <p className="mt-0.5 text-sm text-[#16121aa8]">
              {item.proposed_decision.ambiguity_reason ||
                item.proposed_decision.summary_reasoning}
            </p>
          </div>
        </div>

        <div>
          <h4 className="kaboom-eyebrow mb-3">
            Candidate CRM Records ({item.candidate_records.length})
          </h4>
          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3.5">
            {item.candidate_records.map((cand, idx) => {
              const primarySource = Object.keys(cand.source_links)[0] || "crm";
              const isSf = primarySource === "salesforce";
              const isHs = primarySource === "hubspot";

              return (
                <div
                  key={`${cand.contact_id}-${idx}`}
                  className="min-w-0 rounded-xl border border-black/10 bg-[#fdfdfd] overflow-hidden text-xs"
                >
                  <div
                    className={`h-1 w-full ${
                      isSf ? "bg-[#00A1E0]" : isHs ? "bg-[#FF7A59]" : "bg-[#ad30a5]"
                    }`}
                  />
                  <div className="p-4 space-y-2.5 min-w-0">
                    <div className="flex flex-wrap items-start justify-between gap-2 min-w-0">
                      <div className="min-w-0">
                        <div className="font-display text-base font-medium text-[#16121a] break-words">
                          {cand.full_name}
                        </div>
                        <div className="text-[11px] text-[#16121a80] break-words">
                          {cand.raw_title || cand.canonical_title || "No Title"}
                        </div>
                      </div>
                      <div className="flex flex-wrap gap-1 justify-end shrink-0">
                        {Object.entries(cand.source_links).map(([sys, id]) => (
                          <CrmBadge key={`${sys}-${id}`} system={sys} recordId={id} />
                        ))}
                      </div>
                    </div>

                    <div className="space-y-1.5 pt-1 text-[#16121aa8]">
                      <div className="flex items-center gap-2 flex-wrap">
                        <Mail className="h-3.5 w-3.5 text-[#16121a57]" />
                        <span className="font-mono break-all text-[#16121a]">
                          {cand.primary_email || "Missing email"}
                        </span>
                        {cand.is_shared_inbox && (
                          <span className="inline-flex items-center gap-1 rounded-full border border-[#b3261e33] bg-[#b3261e0f] px-2 py-0.5 font-mono text-[10px] font-semibold text-[#b3261e]">
                            <ShieldAlert className="h-3 w-3" />
                            SHARED INBOX
                          </span>
                        )}
                      </div>
                      <div className="flex items-center gap-2">
                        <Phone className="h-3.5 w-3.5 text-[#16121a57]" />
                        <span className="font-mono">
                          {cand.phone_e164 || "Missing / truncated"}
                        </span>
                      </div>
                      <div className="flex items-center gap-2">
                        <Building2 className="h-3.5 w-3.5 text-[#16121a57]" />
                        <span>{cand.company_name || "Unknown Account"}</span>
                      </div>
                      <div className="flex items-center gap-2 text-[11px] text-[#16121a57]">
                        <Clock className="h-3 w-3" />
                        <span>Updated {new Date(cand.last_updated_at).toLocaleDateString()}</span>
                      </div>
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        </div>

        {item.evidence.length > 0 && (
          <div>
            <h4 className="kaboom-eyebrow mb-2.5">
              Unstructured Activity Evidence ({item.evidence.length})
            </h4>
            <div className="space-y-2">
              {item.evidence.map((ev) => (
                <div
                  key={ev.activity_id}
                  className="rounded-xl border border-black/[0.08] bg-[#f8f8f8] p-3.5 text-xs"
                >
                  <div className="flex flex-wrap items-center gap-2 mb-1.5">
                    <MessageSquareText className="h-3.5 w-3.5 text-[#ad30a5]" />
                    <span className="font-mono font-semibold text-[#83247d]">
                      {ev.activity_id}
                    </span>
                    <span className="rounded-full border border-[#ad30a533] bg-[#ad30a512] px-2 py-0.5 font-mono text-[10px] font-medium uppercase text-[#83247d]">
                      {ev.type}
                    </span>
                    <span className="text-[#16121a57]">
                      {new Date(ev.timestamp).toLocaleDateString()}
                    </span>
                  </div>
                  <p className="text-[#16121aa8] leading-relaxed">{ev.snippet}</p>
                </div>
              ))}
            </div>
          </div>
        )}

        {item.status === "PENDING" ? (
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pt-3 border-t border-black/[0.07]">
            <input
              type="text"
              value={note}
              onChange={(e) => setNote(e.target.value)}
              placeholder="Add reviewer audit note (optional)..."
              className="flex-1 rounded-full border border-black/15 bg-[#fdfdfd] px-4 py-2 text-xs text-[#16121a] placeholder:text-[#16121a57] focus:border-[#ad30a5] focus:outline-none"
            />
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                disabled={submitting !== null}
                onClick={() => handleAction("APPROVE_MERGE")}
                className="inline-flex items-center gap-1.5 rounded-full bg-[#0e9e54] px-4 py-2 text-xs font-medium text-white hover:bg-[#12a65b] transition disabled:opacity-50"
              >
                <Check className="h-3.5 w-3.5" />
                {submitting === "APPROVE_MERGE" ? "Merging..." : "Approve & Merge"}
              </button>
              <button
                type="button"
                disabled={submitting !== null}
                onClick={() => handleAction("KEEP_SEPARATE")}
                className="inline-flex items-center gap-1.5 rounded-full bg-[#2a6fdb] px-4 py-2 text-xs font-medium text-white hover:opacity-90 transition disabled:opacity-50"
              >
                <GitFork className="h-3.5 w-3.5" />
                {submitting === "KEEP_SEPARATE" ? "Saving..." : "Keep Separate"}
              </button>
              <button
                type="button"
                disabled={submitting !== null}
                onClick={() => handleAction("IGNORE")}
                className="inline-flex items-center gap-1.5 rounded-full border border-black/15 bg-white px-4 py-2 text-xs font-medium text-[#16121a] hover:bg-[#f6f6f6] transition disabled:opacity-50"
              >
                <XCircle className="h-3.5 w-3.5" />
                Ignore
              </button>
            </div>
          </div>
        ) : (
          item.reviewer_note && (
            <div className="rounded-xl border border-black/[0.07] bg-[#f8f8f8] px-4 py-2.5 text-xs text-[#16121aa8]">
              <span className="font-semibold text-[#16121a]">Reviewer note:</span>{" "}
              {item.reviewer_note}
            </div>
          )
        )}
      </div>
    </div>
  );
}
