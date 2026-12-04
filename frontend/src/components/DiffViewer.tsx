"use client";

import React from "react";
import { AlertTriangle, CheckCircle2, FileDiff, MinusCircle } from "lucide-react";
import type { SyncDiffItem } from "@/lib/types";
import { CrmBadge } from "@/components/CrmBadge";

interface DiffViewerProps {
  diffs: SyncDiffItem[];
  filterOp: string;
}

const OP_BADGE: Record<SyncDiffItem["operation"], string> = {
  CREATE: "border-[#0e9e5438] bg-[#0e9e5412] text-[#0e9e54]",
  UPDATE: "border-[#2a6fdb38] bg-[#2a6fdb12] text-[#2a6fdb]",
  FLAG_FOR_HUMAN: "border-[#ad30a542] bg-[#ad30a512] text-[#83247d]",
  NO_OP: "border-black/10 bg-[#f6f6f6] text-[#16121a80]",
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
      <div className="rounded-2xl border border-dashed border-black/15 bg-white p-12 text-center">
        <p className="font-display text-lg text-[#16121a]">No diff items to display</p>
        <p className="mt-1 text-sm text-[#16121a80]">
          Trigger <span className="font-medium text-[#16121a]">Run Dry-Run Preview</span> or{" "}
          <span className="font-medium text-[#ad30a5]">Execute Live Sync</span> above to inspect
          cross-CRM field resolutions.
        </p>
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
            className="rounded-2xl border border-black/10 bg-white shadow-[0_1px_2px_rgba(22,18,26,0.04)] overflow-hidden transition hover:border-black/20"
          >
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-black/[0.06] bg-[#f8f8f8] px-5 py-3.5">
              <div className="flex flex-wrap items-center gap-2.5 min-w-0">
                <span
                  className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 font-mono text-[11px] font-medium shrink-0 ${OP_BADGE[item.operation]}`}
                >
                  {item.operation === "CREATE" && <CheckCircle2 className="h-3 w-3" />}
                  {item.operation === "UPDATE" && <FileDiff className="h-3 w-3" />}
                  {item.operation === "FLAG_FOR_HUMAN" && (
                    <AlertTriangle className="h-3 w-3" />
                  )}
                  {item.operation === "NO_OP" && <MinusCircle className="h-3 w-3" />}
                  {item.operation}
                </span>

                <span className="font-display text-base font-medium text-[#16121a] break-words">
                  {afterName}
                </span>
                {afterCompany && (
                  <span className="text-xs text-[#16121a80] break-words">at {afterCompany}</span>
                )}
                {afterEmail && (
                  <span className="rounded-full border border-black/10 bg-white px-2.5 py-0.5 font-mono text-[11px] text-[#16121aa8] break-all">
                    {afterEmail}
                  </span>
                )}
              </div>

              <div className="flex flex-wrap items-center gap-2 text-xs shrink-0">
                {Object.entries(item.source_ids).map(([sys, id]) => (
                  <CrmBadge key={`${sys}-${id}`} system={sys} recordId={id} />
                ))}
                <span className="rounded-full border border-[#ad30a533] bg-[#ad30a510] px-2.5 py-0.5 font-mono text-[11px] font-medium text-[#83247d]">
                  {(item.confidence_score * 100).toFixed(0)}% conf
                </span>
              </div>
            </div>

            <div className="p-5 space-y-3">
              <p className="text-sm text-[#16121aa8] leading-relaxed">
                {item.summary_reasoning}
              </p>

              {item.field_diffs.length > 0 && (
                <div className="space-y-2.5">
                  {item.field_diffs.map((trace, tIdx) => (
                    <div
                      key={`${trace.field_name}-${tIdx}`}
                      className="rounded-xl border border-black/[0.08] bg-[#fdfdfd] p-3.5 text-xs"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2 mb-2.5">
                        <span className="font-mono font-semibold text-[#16121a]">
                          {trace.field_name}
                        </span>
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span className="rounded-full border border-[#ad30a533] bg-[#ad30a512] px-2.5 py-0.5 font-mono text-[11px] font-medium text-[#83247d]">
                            {trace.rule_applied}
                          </span>
                          <span className="rounded-full border border-[#0e9e5438] bg-[#0e9e5412] px-2.5 py-0.5 font-mono text-[11px] font-medium text-[#0e9e54]">
                            evidence: {trace.evidence_id}
                          </span>
                          <span className="rounded-full border border-black/10 bg-[#f6f6f6] px-2.5 py-0.5 font-mono text-[11px] text-[#16121a80]">
                            {trace.winning_source}
                          </span>
                        </div>
                      </div>

                      <div className="grid grid-cols-1 md:grid-cols-2 gap-2 font-mono text-[11px]">
                        <div className="min-w-0 rounded-lg border border-[#b3261e2e] bg-[#b3261e0a] px-3 py-2 text-[#b3261e] break-all">
                          <span className="font-bold select-none mr-1.5">-</span>
                          {formatValue(trace.rejected_value)}
                        </div>
                        <div className="min-w-0 rounded-lg border border-[#0e9e5433] bg-[#0e9e540d] px-3 py-2 text-[#0b7a40] break-all">
                          <span className="font-bold select-none mr-1.5">+</span>
                          {formatValue(trace.chosen_value)}
                        </div>
                      </div>
                      <p className="mt-2 text-xs text-[#16121a80]">{trace.rationale}</p>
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
