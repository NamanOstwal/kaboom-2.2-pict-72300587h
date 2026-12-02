"use client";

import React from "react";
import { AlertTriangle, CheckCircle2, FileDiff, GitMerge, MinusCircle } from "lucide-react";
import type { SyncDiffItem } from "@/lib/types";

interface DiffViewerProps {
  diffs: SyncDiffItem[];
  filterOp: string;
}

const OP_BADGE: Record<SyncDiffItem["operation"], string> = {
  CREATE: "bg-emerald-100 text-emerald-800 border-emerald-200",
  UPDATE: "bg-sky-100 text-sky-800 border-sky-200",
  FLAG_FOR_HUMAN: "bg-amber-100 text-amber-800 border-amber-200",
  NO_OP: "bg-slate-100 text-slate-700 border-slate-200",
};

function formatValue(val: unknown): string {
  if (val === null || val === undefined) return "null";
  if (typeof val === "string") return val;
  return JSON.stringify(val);
}

export function DiffViewer({ diffs, filterOp }: DiffViewerProps) {
  const visible =
    filterOp === "ALL" ? diffs : diffs.filter((d) => d.operation === filterOp);

  if (visible.length === 0) {
    return (
      <div className="rounded-xl border border-dashed border-slate-300 bg-white p-10 text-center text-sm text-slate-500">
        No diff items match the current filter. Trigger a Dry-Run Preview or Live Sync above.
      </div>
    );
  }

  return (
    <div className="space-y-4">
      {visible.map((item, idx) => {
        const afterName =
          (item.after_state?.full_name as string | undefined) ||
          item.target_contact_id;
        const afterEmail = item.after_state?.primary_email as string | undefined;
        const afterCompany = item.after_state?.company_name as string | undefined;

        return (
          <div
            key={`${item.target_contact_id}-${idx}`}
            className="rounded-xl border border-slate-200 bg-white shadow-sm overflow-hidden"
          >
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 bg-slate-50/70 px-4 py-3">
              <div className="flex flex-wrap items-center gap-2.5">
                <span
                  className={`inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-xs font-semibold ${OP_BADGE[item.operation]}`}
                >
                  {item.operation === "CREATE" && <CheckCircle2 className="h-3.5 w-3.5" />}
                  {item.operation === "UPDATE" && <FileDiff className="h-3.5 w-3.5" />}
                  {item.operation === "FLAG_FOR_HUMAN" && (
                    <AlertTriangle className="h-3.5 w-3.5" />
                  )}
                  {item.operation === "NO_OP" && <MinusCircle className="h-3.5 w-3.5" />}
                  {item.operation}
                </span>

                <span className="font-semibold text-slate-900">{afterName}</span>
                {afterCompany && (
                  <span className="text-xs text-slate-500">@ {afterCompany}</span>
                )}
                {afterEmail && (
                  <span className="rounded bg-slate-100 px-2 py-0.5 font-mono text-xs text-slate-700">
                    {afterEmail}
                  </span>
                )}
              </div>

              <div className="flex flex-wrap items-center gap-2 text-xs">
                {Object.entries(item.source_ids).map(([sys, id]) => (
                  <span
                    key={`${sys}-${id}`}
                    className="inline-flex items-center gap-1 rounded-md border border-slate-200 bg-white px-2 py-0.5 font-mono text-[11px] text-slate-700"
                  >
                    <GitMerge className="h-3 w-3 text-indigo-500" />
                    {sys}:{id}
                  </span>
                ))}
                <span className="rounded-md bg-indigo-50 px-2 py-0.5 font-medium text-indigo-700">
                  conf {(item.confidence_score * 100).toFixed(0)}%
                </span>
              </div>
            </div>

            <div className="p-4 space-y-3">
              <p className="text-sm text-slate-700">{item.summary_reasoning}</p>

              {item.field_diffs.length > 0 && (
                <div className="space-y-2">
                  {item.field_diffs.map((trace, tIdx) => (
                    <div
                      key={`${trace.field_name}-${tIdx}`}
                      className="rounded-lg border border-slate-200 bg-slate-50/50 p-3 text-xs"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2 mb-2">
                        <span className="font-mono font-semibold text-slate-800">
                          {trace.field_name}
                        </span>
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span className="rounded bg-violet-100 px-2 py-0.5 font-mono text-[11px] font-medium text-violet-800">
                            {trace.rule_applied}
                          </span>
                          <span className="rounded bg-emerald-100 px-2 py-0.5 font-mono text-[11px] font-medium text-emerald-800">
                            evidence: {trace.evidence_id}
                          </span>
                          <span className="rounded bg-slate-200 px-2 py-0.5 font-mono text-[11px] text-slate-700">
                            src: {trace.winning_source}
                          </span>
                        </div>
                      </div>

                      <div className="grid grid-cols-1 md:grid-cols-2 gap-2 font-mono text-[11px]">
                        <div className="rounded border border-rose-200 bg-rose-50 px-2.5 py-1.5 text-rose-900 break-all">
                          <span className="font-bold select-none mr-1">-</span>
                          {formatValue(trace.rejected_value)}
                        </div>
                        <div className="rounded border border-emerald-200 bg-emerald-50 px-2.5 py-1.5 text-emerald-900 break-all">
                          <span className="font-bold select-none mr-1">+</span>
                          {formatValue(trace.chosen_value)}
                        </div>
                      </div>
                      <p className="mt-2 text-slate-600">{trace.rationale}</p>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        );
      })}
    </div>
  );
}
