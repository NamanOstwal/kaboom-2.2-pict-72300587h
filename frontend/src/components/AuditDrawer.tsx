"use client";

import React from "react";
import { Building2, Clock, FileCheck2, Mail, Phone, X } from "lucide-react";
import type { AuditProvenanceRecord, CanonicalContact } from "@/lib/types";

interface AuditDrawerProps {
  contact: CanonicalContact | null;
  auditHistory: AuditProvenanceRecord[];
  loading: boolean;
  onClose: () => void;
}

export function AuditDrawer({
  contact,
  auditHistory,
  loading,
  onClose,
}: AuditDrawerProps) {
  if (!contact) return null;

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-slate-900/40 backdrop-blur-[1px]">
      <div className="flex h-full w-full max-w-2xl flex-col bg-white shadow-2xl">
        <div className="flex items-center justify-between border-b border-slate-200 px-6 py-4">
          <div>
            <h3 className="text-lg font-bold text-slate-900">{contact.full_name}</h3>
            <p className="font-mono text-xs text-slate-500">
              Golden ID: {contact.contact_id}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100 hover:text-slate-900"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-6 space-y-6">
          <div className="rounded-xl border border-slate-200 bg-slate-50 p-4 space-y-2 text-sm">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="font-semibold text-slate-900">
                {contact.canonical_title || contact.raw_title || "No Title"}
              </span>
              <span className="rounded-md bg-indigo-100 px-2 py-0.5 text-xs font-semibold text-indigo-800">
                Seniority: {contact.seniority}
              </span>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-xs text-slate-700 pt-1">
              <div className="flex items-center gap-1.5">
                <Building2 className="h-3.5 w-3.5 text-slate-400" />
                <span>
                  {contact.company_name || "Unknown"}{" "}
                  {contact.company_domain ? `(${contact.company_domain})` : ""}
                </span>
              </div>
              <div className="flex items-center gap-1.5">
                <Phone className="h-3.5 w-3.5 text-slate-400" />
                <span className="font-mono">{contact.phone_e164 || "None"}</span>
              </div>
              <div className="flex items-center gap-1.5 sm:col-span-2">
                <Mail className="h-3.5 w-3.5 text-slate-400" />
                <span className="font-mono">{contact.primary_email || "None"}</span>
                {contact.secondary_emails.length > 0 && (
                  <span className="text-slate-500">
                    (also: {contact.secondary_emails.join(", ")})
                  </span>
                )}
              </div>
            </div>
            <div className="flex flex-wrap gap-1.5 pt-2">
              {Object.entries(contact.source_links).map(([sys, id]) => (
                <span
                  key={`${sys}-${id}`}
                  className="rounded border border-slate-200 bg-white px-2 py-0.5 font-mono text-[11px] text-slate-700"
                >
                  {sys}:{id}
                </span>
              ))}
            </div>
          </div>

          <div>
            <h4 className="flex items-center gap-2 text-sm font-bold text-slate-900 mb-3">
              <FileCheck2 className="h-4 w-4 text-emerald-600" />
              Provenance & Resolution Audit Trail
            </h4>

            {loading ? (
              <p className="text-sm text-slate-500">Loading provenance traces...</p>
            ) : auditHistory.length === 0 ? (
              <p className="text-sm text-slate-500">No audit entries recorded yet.</p>
            ) : (
              <div className="space-y-4">
                {auditHistory.map((entry) => (
                  <div
                    key={entry.audit_id}
                    className="rounded-xl border border-slate-200 p-4 space-y-3"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <span className="rounded bg-slate-900 px-2 py-0.5 text-xs font-semibold text-white">
                          {entry.action}
                        </span>
                        <span className="font-mono text-xs text-slate-500">
                          {entry.sync_run_id}
                        </span>
                      </div>
                      <div className="flex items-center gap-2 text-xs text-slate-500">
                        <Clock className="h-3.5 w-3.5" />
                        {new Date(entry.created_at).toLocaleString()}
                        <span className="rounded bg-emerald-100 px-1.5 py-0.5 font-medium text-emerald-800">
                          {(entry.confidence * 100).toFixed(0)}%
                        </span>
                      </div>
                    </div>

                    <div className="space-y-2">
                      {entry.traces.map((t, idx) => (
                        <div
                          key={`${t.field_name}-${idx}`}
                          className="rounded-lg bg-slate-50 p-3 text-xs space-y-1.5 border border-slate-100"
                        >
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <span className="font-mono font-semibold text-slate-800">
                              {t.field_name}
                            </span>
                            <div className="flex flex-wrap gap-1.5">
                              <span className="rounded bg-violet-100 px-2 py-0.5 font-mono text-[11px] text-violet-800">
                                {t.rule_applied}
                              </span>
                              <span className="rounded bg-emerald-100 px-2 py-0.5 font-mono text-[11px] text-emerald-800">
                                evidence: {t.evidence_id}
                              </span>
                            </div>
                          </div>
                          <div className="font-mono text-[11px] text-slate-700">
                            <span className="text-emerald-700 font-semibold">
                              chosen: {JSON.stringify(t.chosen_value)}
                            </span>
                            {t.rejected_value !== null && t.rejected_value !== undefined && (
                              <span className="ml-3 text-rose-600">
                                rejected: {JSON.stringify(t.rejected_value)}
                              </span>
                            )}
                          </div>
                          <p className="text-slate-600">{t.rationale}</p>
                        </div>
                      ))}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
