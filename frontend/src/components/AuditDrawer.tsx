"use client";

import React from "react";
import { Building2, Clock, FileCheck2, Mail, Phone, ShieldAlert, X } from "lucide-react";
import type { AuditProvenanceRecord, CanonicalContact } from "@/lib/types";
import { CrmBadge } from "@/components/CrmBadge";

interface AuditDrawerProps {
  contact: CanonicalContact | null;
  auditHistory: AuditProvenanceRecord[];
  loading: boolean;
  onClose: () => void;
}

function initials(name: string): string {
  const parts = name.trim().split(/\s+/);
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return `${parts[0][0] || ""}${parts[parts.length - 1][0] || ""}`.toUpperCase();
}

export function AuditDrawer({
  contact,
  auditHistory,
  loading,
  onClose,
}: AuditDrawerProps) {
  if (!contact) return null;

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-[#16121a]/35 backdrop-blur-[2px]">
      <div className="flex h-full w-full max-w-2xl flex-col bg-[#fdfdfd] shadow-2xl border-l border-black/10">
        {/* Drawer Header */}
        <div className="flex items-start justify-between border-b border-black/10 bg-white px-6 py-5">
          <div className="flex items-center gap-3.5">
            <div className="flex h-12 w-12 items-center justify-center rounded-full bg-gradient-to-br from-[#ad30a5] to-[#6f1f6a] font-display text-lg font-medium text-white shadow-sm">
              {initials(contact.full_name)}
            </div>
            <div>
              <h3 className="font-display text-2xl font-normal tracking-tight text-[#16121a]">
                {contact.full_name}
              </h3>
              <p className="font-mono text-[11px] text-[#16121a80]">
                GOLDEN ID · {contact.contact_id}
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-full border border-black/10 p-2 text-[#16121a80] hover:bg-[#f6f6f6] hover:text-[#16121a] transition"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Drawer Body */}
        <div className="flex-1 overflow-y-auto p-6 space-y-6">
          <div className="rounded-2xl border border-black/10 bg-white p-5 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <div className="text-sm font-semibold text-[#16121a]">
                  {contact.canonical_title || contact.raw_title || "No Title"}
                </div>
                {contact.raw_title &&
                  contact.canonical_title &&
                  contact.raw_title !== contact.canonical_title && (
                    <div className="text-xs text-[#16121a80]">
                      Raw CRM title: {contact.raw_title}
                    </div>
                  )}
              </div>
              <span className="rounded-full border border-[#ad30a538] bg-[#ad30a512] px-3 py-0.5 font-mono text-[11px] font-medium text-[#83247d]">
                {contact.seniority}
              </span>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs text-[#16121aa8] pt-1">
              <div className="flex items-center gap-2">
                <Building2 className="h-4 w-4 text-[#ad30a5]" />
                <span>
                  <strong className="font-medium text-[#16121a]">
                    {contact.company_name || "Unknown"}
                  </strong>
                  {contact.company_domain ? ` · ${contact.company_domain}` : ""}
                </span>
              </div>
              <div className="flex items-center gap-2">
                <Phone className="h-4 w-4 text-[#ad30a5]" />
                <span className="font-mono text-[#16121a]">
                  {contact.phone_e164 || "None"}
                </span>
              </div>
              <div className="flex items-center gap-2 sm:col-span-2 flex-wrap">
                <Mail className="h-4 w-4 text-[#ad30a5]" />
                <span className="font-mono text-[#16121a]">
                  {contact.primary_email || "None"}
                </span>
                {contact.is_shared_inbox && (
                  <span className="inline-flex items-center gap-1 rounded-full border border-[#b3261e33] bg-[#b3261e0f] px-2 py-0.5 font-mono text-[10px] font-semibold text-[#b3261e]">
                    <ShieldAlert className="h-3 w-3" />
                    SHARED INBOX
                  </span>
                )}
                {contact.secondary_emails.length > 0 && (
                  <span className="font-mono text-[11px] text-[#16121a80]">
                    (secondary: {contact.secondary_emails.join(", ")})
                  </span>
                )}
              </div>
            </div>

            <div className="flex flex-wrap gap-1.5 pt-2 border-t border-black/[0.06]">
              {Object.entries(contact.source_links).map(([sys, id]) => (
                <CrmBadge key={`${sys}-${id}`} system={sys} recordId={id} />
              ))}
            </div>
          </div>

          <div>
            <h4 className="kaboom-eyebrow mb-4">
              <FileCheck2 className="h-3.5 w-3.5 text-[#0e9e54]" />
              Field Provenance &amp; Decision Audit Trail
            </h4>

            {loading ? (
              <p className="text-sm text-[#16121a80]">Loading provenance traces...</p>
            ) : auditHistory.length === 0 ? (
              <p className="text-sm text-[#16121a80]">No audit entries recorded yet.</p>
            ) : (
              <div className="relative space-y-4 before:absolute before:left-3 before:top-2 before:bottom-2 before:w-px before:bg-black/10">
                {auditHistory.map((entry) => (
                  <div key={entry.audit_id} className="relative pl-8">
                    <span className="absolute left-1.5 top-4 h-3 w-3 rounded-full border-2 border-white bg-[#ad30a5] ring-2 ring-[#ad30a533]" />
                    <div className="rounded-2xl border border-black/10 bg-white p-4 space-y-3">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2">
                          <span className="rounded-full bg-[#16121a] px-2.5 py-0.5 font-mono text-[11px] font-medium text-white">
                            {entry.action}
                          </span>
                          <span className="font-mono text-[11px] text-[#16121a80]">
                            {entry.sync_run_id}
                          </span>
                        </div>
                        <div className="flex items-center gap-2 text-xs text-[#16121a80]">
                          <Clock className="h-3.5 w-3.5" />
                          {new Date(entry.created_at).toLocaleString()}
                          <span className="rounded-full border border-[#0e9e5438] bg-[#0e9e5412] px-2 py-0.5 font-mono text-[11px] font-medium text-[#0e9e54]">
                            {(entry.confidence * 100).toFixed(0)}%
                          </span>
                        </div>
                      </div>

                      <div className="space-y-2">
                        {entry.traces.map((t, idx) => (
                          <div
                            key={`${t.field_name}-${idx}`}
                            className="rounded-xl border border-black/[0.07] bg-[#f8f8f8] p-3 text-xs space-y-1.5"
                          >
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <span className="font-mono font-semibold text-[#16121a]">
                                {t.field_name}
                              </span>
                              <div className="flex flex-wrap gap-1.5">
                                <span className="rounded-full border border-[#ad30a533] bg-[#ad30a512] px-2 py-0.5 font-mono text-[10px] font-medium text-[#83247d]">
                                  {t.rule_applied}
                                </span>
                                <span className="rounded-full border border-[#0e9e5438] bg-[#0e9e5412] px-2 py-0.5 font-mono text-[10px] font-medium text-[#0e9e54]">
                                  evidence: {t.evidence_id}
                                </span>
                              </div>
                            </div>
                            <div className="font-mono text-[11px] flex flex-wrap gap-x-4 gap-y-1">
                              <span className="text-[#0e9e54] font-medium">
                                + chosen: {JSON.stringify(t.chosen_value)}
                              </span>
                              {t.rejected_value !== null && t.rejected_value !== undefined && (
                                <span className="text-[#b3261e]">
                                  - rejected: {JSON.stringify(t.rejected_value)}
                                </span>
                              )}
                            </div>
                            <p className="text-[#16121a80]">{t.rationale}</p>
                          </div>
                        ))}
                      </div>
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
