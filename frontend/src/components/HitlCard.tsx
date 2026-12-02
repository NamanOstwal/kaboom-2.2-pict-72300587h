"use client";

import React, { useState } from "react";
import {
  AlertOctagon,
  Building2,
  Check,
  GitFork,
  Mail,
  MessageSquareText,
  Phone,
  ShieldAlert,
  XCircle,
} from "lucide-react";
import type { HitlReviewItem } from "@/lib/types";

interface HitlCardProps {
  item: HitlReviewItem;
  onResolve: (
    reviewId: string,
    action: "APPROVE_MERGE" | "KEEP_SEPARATE" | "IGNORE",
    note?: string
  ) => Promise<void>;
}

const STATUS_STYLES: Record<HitlReviewItem["status"], string> = {
  PENDING: "bg-amber-100 text-amber-800 border-amber-200",
  APPROVED_MERGE: "bg-emerald-100 text-emerald-800 border-emerald-200",
  KEPT_SEPARATE: "bg-sky-100 text-sky-800 border-sky-200",
  IGNORED: "bg-slate-100 text-slate-600 border-slate-200",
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
    <div className="rounded-xl border border-slate-200 bg-white shadow-sm overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 bg-slate-50 px-5 py-3">
        <div className="flex flex-wrap items-center gap-2.5">
          <span
            className={`rounded-md border px-2.5 py-0.5 text-xs font-semibold ${STATUS_STYLES[item.status]}`}
          >
            {item.status}
          </span>
          <span className="font-mono text-xs text-slate-500">{item.review_id}</span>
          <span className="font-mono text-xs text-slate-400">({item.cluster_id})</span>
        </div>
        <span className="rounded-md bg-rose-50 border border-rose-200 px-2.5 py-0.5 text-xs font-medium text-rose-700">
          AI Confidence: {(item.proposed_decision.confidence_score * 100).toFixed(0)}%
        </span>
      </div>

      <div className="p-5 space-y-4">
        <div className="flex items-start gap-3 rounded-lg border border-amber-200 bg-amber-50 p-3.5 text-sm text-amber-950">
          <AlertOctagon className="h-5 w-5 text-amber-600 shrink-0 mt-0.5" />
          <div>
            <div className="font-semibold text-amber-900">Why this was flagged for human review</div>
            <p className="mt-0.5 text-amber-800">
              {item.proposed_decision.ambiguity_reason || item.proposed_decision.summary_reasoning}
            </p>
          </div>
        </div>

        <div>
          <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-500 mb-2.5">
            Candidate CRM Records ({item.candidate_records.length})
          </h4>
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
            {item.candidate_records.map((cand, idx) => (
              <div
                key={`${cand.contact_id}-${idx}`}
                className="rounded-lg border border-slate-200 bg-slate-50/70 p-3.5 text-xs space-y-2"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-semibold text-sm text-slate-900">{cand.full_name}</span>
                  <div className="flex gap-1">
                    {Object.entries(cand.source_links).map(([sys, id]) => (
                      <span
                        key={`${sys}-${id}`}
                        className="rounded bg-slate-200 px-1.5 py-0.5 font-mono text-[10px] text-slate-700"
                      >
                        {sys}:{id}
                      </span>
                    ))}
                  </div>
                </div>

                <div className="space-y-1 text-slate-700">
                  <div className="flex items-center gap-1.5">
                    <Mail className="h-3.5 w-3.5 text-slate-400" />
                    <span className="font-mono break-all">
                      {cand.primary_email || "No email"}
                    </span>
                    {cand.is_shared_inbox && (
                      <span className="inline-flex items-center gap-0.5 rounded bg-rose-100 px-1.5 py-0.5 text-[10px] font-semibold text-rose-700">
                        <ShieldAlert className="h-3 w-3" />
                        SHARED
                      </span>
                    )}
                  </div>
                  <div className="flex items-center gap-1.5">
                    <Phone className="h-3.5 w-3.5 text-slate-400" />
                    <span className="font-mono">{cand.phone_e164 || "Missing / truncated"}</span>
                  </div>
                  <div className="flex items-center gap-1.5">
                    <Building2 className="h-3.5 w-3.5 text-slate-400" />
                    <span>
                      {cand.company_name || "Unknown"} ({cand.raw_title || "No title"})
                    </span>
                  </div>
                </div>
              </div>
            ))}
          </div>
        </div>

        {item.evidence.length > 0 && (
          <div>
            <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-500 mb-2">
              Supporting Activity Evidence ({item.evidence.length})
            </h4>
            <div className="space-y-2">
              {item.evidence.map((ev) => (
                <div
                  key={ev.activity_id}
                  className="rounded-lg border border-indigo-100 bg-indigo-50/40 p-3 text-xs"
                >
                  <div className="flex flex-wrap items-center gap-2 mb-1">
                    <MessageSquareText className="h-3.5 w-3.5 text-indigo-600" />
                    <span className="font-mono font-semibold text-indigo-800">
                      {ev.activity_id}
                    </span>
                    <span className="rounded bg-indigo-100 px-1.5 py-0.5 text-[10px] font-medium uppercase text-indigo-700">
                      {ev.type}
                    </span>
                    <span className="text-slate-400">
                      {new Date(ev.timestamp).toLocaleDateString()}
                    </span>
                  </div>
                  <p className="text-slate-700">{ev.snippet}</p>
                </div>
              ))}
            </div>
          </div>
        )}

        {item.status === "PENDING" ? (
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pt-2 border-t border-slate-100">
            <input
              type="text"
              value={note}
              onChange={(e) => setNote(e.target.value)}
              placeholder="Optional reviewer rationale note..."
              className="flex-1 rounded-lg border border-slate-300 px-3 py-2 text-xs focus:border-indigo-500 focus:outline-none"
            />
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                disabled={submitting !== null}
                onClick={() => handleAction("APPROVE_MERGE")}
                className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-emerald-700 disabled:opacity-50"
              >
                <Check className="h-3.5 w-3.5" />
                {submitting === "APPROVE_MERGE" ? "Merging..." : "Approve Merge"}
              </button>
              <button
                type="button"
                disabled={submitting !== null}
                onClick={() => handleAction("KEEP_SEPARATE")}
                className="inline-flex items-center gap-1.5 rounded-lg bg-sky-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-sky-700 disabled:opacity-50"
              >
                <GitFork className="h-3.5 w-3.5" />
                {submitting === "KEEP_SEPARATE" ? "Saving..." : "Keep Separate"}
              </button>
              <button
                type="button"
                disabled={submitting !== null}
                onClick={() => handleAction("IGNORE")}
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50"
              >
                <XCircle className="h-3.5 w-3.5" />
                Ignore
              </button>
            </div>
          </div>
        ) : (
          item.reviewer_note && (
            <div className="rounded-lg bg-slate-100 px-3 py-2 text-xs text-slate-700">
              <span className="font-semibold">Reviewer note:</span> {item.reviewer_note}
            </div>
          )
        )}
      </div>
    </div>
  );
}
