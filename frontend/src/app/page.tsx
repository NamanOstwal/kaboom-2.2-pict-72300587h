"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  Activity,
  Database,
  Eye,
  GitPullRequest,
  Play,
  RefreshCw,
  Search,
  ShieldCheck,
  Users,
} from "lucide-react";
import {
  fetchAuditLog,
  fetchContactDetail,
  fetchContacts,
  fetchHitlQueue,
  fetchMetrics,
  resolveHitlItem,
  triggerDryRun,
  triggerLiveSync,
} from "@/lib/api";
import type {
  AuditProvenanceRecord,
  CanonicalContact,
  HitlReviewItem,
  MetricsResponse,
  SyncRunResult,
} from "@/lib/types";
import { AuditDrawer } from "@/components/AuditDrawer";
import { DiffViewer } from "@/components/DiffViewer";
import { HitlCard } from "@/components/HitlCard";

type ActiveTab = "sync" | "hitl" | "contacts";

export default function HomePage() {
  const [activeTab, setActiveTab] = useState<ActiveTab>("sync");
  const [mockLlm, setMockLlm] = useState<boolean>(false);
  const [runningAction, setRunningAction] = useState<"dry" | "sync" | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [lastRun, setLastRun] = useState<SyncRunResult | null>(null);
  const [diffFilter, setDiffFilter] = useState<string>("ALL");

  const [metrics, setMetrics] = useState<MetricsResponse | null>(null);
  const [hitlItems, setHitlItems] = useState<HitlReviewItem[]>([]);
  const [hitlFilter, setHitlFilter] = useState<"PENDING" | "ALL">("PENDING");

  const [contacts, setContacts] = useState<CanonicalContact[]>([]);
  const [searchQuery, setSearchQuery] = useState<string>("");
  const [recentAudits, setRecentAudits] = useState<AuditProvenanceRecord[]>([]);

  const [selectedContact, setSelectedContact] = useState<CanonicalContact | null>(null);
  const [drawerAudits, setDrawerAudits] = useState<AuditProvenanceRecord[]>([]);
  const [drawerLoading, setDrawerLoading] = useState<boolean>(false);

  const refreshState = useCallback(async () => {
    try {
      const [mRes, hRes, cRes, aRes] = await Promise.all([
        fetchMetrics(),
        fetchHitlQueue(hitlFilter),
        fetchContacts(searchQuery),
        fetchAuditLog(),
      ]);
      setMetrics(mRes);
      setHitlItems(hRes.items);
      setContacts(cRes.contacts);
      setRecentAudits(aRes.records.slice(0, 12));
      setErrorMsg(null);
    } catch (err) {
      setErrorMsg(
        err instanceof Error
          ? err.message
          : "Unable to connect to FastAPI backend at http://localhost:8000"
      );
    }
  }, [hitlFilter, searchQuery]);

  useEffect(() => {
    void refreshState();
  }, [refreshState]);

  const handleDryRun = async () => {
    setRunningAction("dry");
    setErrorMsg(null);
    try {
      const res = await triggerDryRun(mockLlm);
      setLastRun(res);
      setDiffFilter("ALL");
      await refreshState();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Dry-run failed");
    } finally {
      setRunningAction(null);
    }
  };

  const handleLiveSync = async () => {
    setRunningAction("sync");
    setErrorMsg(null);
    try {
      const res = await triggerLiveSync(mockLlm);
      setLastRun(res);
      setDiffFilter("ALL");
      await refreshState();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Live sync failed");
    } finally {
      setRunningAction(null);
    }
  };

  const handleResolveHitl = async (
    reviewId: string,
    action: "APPROVE_MERGE" | "KEEP_SEPARATE" | "IGNORE",
    note?: string
  ) => {
    setErrorMsg(null);
    try {
      await resolveHitlItem(reviewId, action, note);
      await refreshState();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to resolve HITL review");
    }
  };

  const handleOpenContact = async (contact: CanonicalContact) => {
    setSelectedContact(contact);
    setDrawerLoading(true);
    try {
      const detail = await fetchContactDetail(contact.contact_id);
      setSelectedContact(detail.contact);
      setDrawerAudits(detail.audit_history);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to load provenance");
    } finally {
      setDrawerLoading(false);
    }
  };

  const pendingHitlCount = metrics?.hitl_queue?.PENDING ?? 0;

  return (
    <div className="min-h-screen flex flex-col">
      {/* Header */}
      <header className="bg-slate-950 text-white border-b border-slate-800">
        <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8 py-4">
          <div className="flex flex-col md:flex-row md:items-center md:justify-between gap-4">
            <div>
              <div className="flex items-center gap-2.5">
                <span className="inline-flex h-8 w-8 items-center justify-center rounded-lg bg-indigo-500 font-bold text-white">
                  K
                </span>
                <h1 className="text-lg font-bold tracking-tight">
                  Cross-CRM Contact Sync &amp; Conflict Resolution
                </h1>
              </div>
              <p className="mt-1 text-xs text-slate-400">
                Hexagonal Ports &amp; Adapters · SQLite WAL Transactional Outbox · Evidence-Grounded AI
              </p>
            </div>

            <div className="flex flex-wrap items-center gap-2 text-xs">
              <span className="inline-flex items-center gap-1.5 rounded-full bg-slate-900 border border-slate-700 px-3 py-1 text-slate-200">
                <Database className="h-3.5 w-3.5 text-emerald-400" />
                SQLite: {metrics?.sqlite_journal_mode?.toUpperCase() || "..."}
              </span>
              <span className="inline-flex items-center gap-1.5 rounded-full bg-slate-900 border border-slate-700 px-3 py-1 text-slate-200">
                <ShieldCheck className="h-3.5 w-3.5 text-indigo-400" />
                Provider: {metrics?.llm_provider || "mock"}
              </span>
              <span className="inline-flex items-center gap-1.5 rounded-full bg-slate-900 border border-slate-700 px-3 py-1 text-slate-200">
                <Users className="h-3.5 w-3.5 text-sky-400" />
                Golden Contacts: {metrics?.unified_contacts ?? 0}
              </span>
              <span className="inline-flex items-center gap-1.5 rounded-full bg-slate-900 border border-slate-700 px-3 py-1 text-slate-200">
                <Activity className="h-3.5 w-3.5 text-violet-400" />
                Outbox Dispatched: {metrics?.outbox_events?.DISPATCHED ?? 0}
              </span>
              <button
                type="button"
                onClick={() => void refreshState()}
                className="inline-flex items-center gap-1 rounded-full bg-slate-800 hover:bg-slate-700 px-3 py-1 text-slate-200"
              >
                <RefreshCw className="h-3.5 w-3.5" />
                Refresh
              </button>
            </div>
          </div>

          {/* Tabs */}
          <nav className="mt-5 flex flex-wrap gap-2">
            <button
              type="button"
              onClick={() => setActiveTab("sync")}
              className={`inline-flex items-center gap-2 rounded-lg px-4 py-2 text-sm font-medium transition ${
                activeTab === "sync"
                  ? "bg-indigo-600 text-white"
                  : "text-slate-300 hover:bg-slate-900 hover:text-white"
              }`}
            >
              <GitPullRequest className="h-4 w-4" />
              Sync &amp; Dry-Run Diffs
            </button>
            <button
              type="button"
              onClick={() => setActiveTab("hitl")}
              className={`inline-flex items-center gap-2 rounded-lg px-4 py-2 text-sm font-medium transition ${
                activeTab === "hitl"
                  ? "bg-indigo-600 text-white"
                  : "text-slate-300 hover:bg-slate-900 hover:text-white"
              }`}
            >
              <ShieldCheck className="h-4 w-4" />
              HITL Review Queue
              {pendingHitlCount > 0 && (
                <span className="rounded-full bg-amber-400 px-2 py-0.5 text-xs font-bold text-slate-950">
                  {pendingHitlCount}
                </span>
              )}
            </button>
            <button
              type="button"
              onClick={() => setActiveTab("contacts")}
              className={`inline-flex items-center gap-2 rounded-lg px-4 py-2 text-sm font-medium transition ${
                activeTab === "contacts"
                  ? "bg-indigo-600 text-white"
                  : "text-slate-300 hover:bg-slate-900 hover:text-white"
              }`}
            >
              <Users className="h-4 w-4" />
              Unified Contacts &amp; Provenance ({metrics?.unified_contacts ?? 0})
            </button>
          </nav>
        </div>
      </header>

      {/* Main Content */}
      <main className="mx-auto w-full max-w-7xl flex-1 px-4 sm:px-6 lg:px-8 py-6 space-y-6">
        {errorMsg && (
          <div className="rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-800">
            <span className="font-semibold">Backend Error:</span> {errorMsg}
          </div>
        )}

        {/* TAB 1: SYNC & DRY-RUN DIFFS */}
        {activeTab === "sync" && (
          <section className="space-y-6">
            <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm flex flex-col lg:flex-row lg:items-center lg:justify-between gap-4">
              <div className="space-y-1">
                <h2 className="text-base font-bold text-slate-900">
                  Incremental Sync Control &amp; Diff Preview
                </h2>
                <p className="text-xs text-slate-600">
                  Dry-Run previews all merges, creations, and HITL flags with zero SQLite mutations.
                  Live Sync commits atomically in one <code className="font-mono">BEGIN IMMEDIATE</code> transaction.
                </p>
                {metrics?.cursors && metrics.cursors.length > 0 && (
                  <div className="flex flex-wrap gap-2 pt-1">
                    {metrics.cursors.map((c) => (
                      <span
                        key={c.source_system}
                        className="rounded bg-slate-100 px-2 py-0.5 font-mono text-[11px] text-slate-700"
                      >
                        cursor[{c.source_system}]: {c.last_synced_at} ({c.records_processed} recs)
                      </span>
                    ))}
                  </div>
                )}
              </div>

              <div className="flex flex-wrap items-center gap-3">
                <label className="inline-flex items-center gap-2 text-xs text-slate-700 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={mockLlm}
                    onChange={(e) => setMockLlm(e.target.checked)}
                    className="rounded border-slate-300 text-indigo-600 focus:ring-indigo-500"
                  />
                  Force Deterministic Fallback (--mock-llm)
                </label>

                <button
                  type="button"
                  disabled={runningAction !== null}
                  onClick={() => void handleDryRun()}
                  className="inline-flex items-center gap-2 rounded-lg border border-indigo-300 bg-indigo-50 px-4 py-2.5 text-sm font-semibold text-indigo-700 hover:bg-indigo-100 disabled:opacity-50"
                >
                  <Eye className="h-4 w-4" />
                  {runningAction === "dry" ? "Previewing..." : "Run Dry-Run Preview"}
                </button>

                <button
                  type="button"
                  disabled={runningAction !== null}
                  onClick={() => void handleLiveSync()}
                  className="inline-flex items-center gap-2 rounded-lg bg-indigo-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-indigo-700 disabled:opacity-50"
                >
                  <Play className="h-4 w-4" />
                  {runningAction === "sync" ? "Syncing..." : "Execute Live Sync"}
                </button>
              </div>
            </div>

            {lastRun && (
              <div className="space-y-4">
                <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-8 gap-3">
                  {[
                    { label: "Mode", value: lastRun.dry_run ? "DRY-RUN" : "LIVE COMMIT" },
                    { label: "Fetched", value: lastRun.fetched_records },
                    { label: "Skipped Idemp.", value: lastRun.skipped_idempotent },
                    { label: "Created", value: lastRun.created },
                    { label: "Updated", value: lastRun.updated },
                    { label: "Auto-Merged", value: lastRun.merged },
                    { label: "Flagged HITL", value: lastRun.flagged_for_human },
                    { label: "Latency", value: `${lastRun.duration_ms} ms` },
                  ].map((kpi) => (
                    <div
                      key={kpi.label}
                      className="rounded-xl border border-slate-200 bg-white p-3.5 shadow-sm"
                    >
                      <div className="text-[11px] font-medium uppercase tracking-wide text-slate-500">
                        {kpi.label}
                      </div>
                      <div className="mt-1 text-lg font-bold text-slate-900">{kpi.value}</div>
                    </div>
                  ))}
                </div>

                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h3 className="text-sm font-bold text-slate-900">
                    Field-Level Diffs ({lastRun.diffs.length})
                  </h3>
                  <div className="flex flex-wrap gap-1.5">
                    {["ALL", "CREATE", "UPDATE", "FLAG_FOR_HUMAN", "NO_OP"].map((op) => (
                      <button
                        key={op}
                        type="button"
                        onClick={() => setDiffFilter(op)}
                        className={`rounded-md px-2.5 py-1 text-xs font-semibold ${
                          diffFilter === op
                            ? "bg-slate-900 text-white"
                            : "bg-white border border-slate-200 text-slate-600 hover:bg-slate-100"
                        }`}
                      >
                        {op}
                      </button>
                    ))}
                  </div>
                </div>

                <DiffViewer diffs={lastRun.diffs} filterOp={diffFilter} />
              </div>
            )}
          </section>
        )}

        {/* TAB 2: HITL REVIEW QUEUE */}
        {activeTab === "hitl" && (
          <section className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="text-base font-bold text-slate-900">
                  Human-in-the-Loop (HITL) Review Queue
                </h2>
                <p className="text-xs text-slate-600">
                  Shared-inbox traps, uncorroborated company transitions, and low-confidence matches
                  require explicit human sign-off before updating golden records.
                </p>
              </div>
              <div className="flex gap-2">
                {(["PENDING", "ALL"] as const).map((status) => (
                  <button
                    key={status}
                    type="button"
                    onClick={() => setHitlFilter(status)}
                    className={`rounded-lg px-3 py-1.5 text-xs font-semibold ${
                      hitlFilter === status
                        ? "bg-indigo-600 text-white"
                        : "bg-white border border-slate-200 text-slate-700 hover:bg-slate-100"
                    }`}
                  >
                    {status === "PENDING" ? `Pending (${pendingHitlCount})` : "All History"}
                  </button>
                ))}
              </div>
            </div>

            {hitlItems.length === 0 ? (
              <div className="rounded-xl border border-dashed border-slate-300 bg-white p-10 text-center text-sm text-slate-500">
                No {hitlFilter === "PENDING" ? "pending " : ""}HITL reviews in queue.
              </div>
            ) : (
              <div className="space-y-4">
                {hitlItems.map((item) => (
                  <HitlCard
                    key={item.review_id}
                    item={item}
                    onResolve={handleResolveHitl}
                  />
                ))}
              </div>
            )}
          </section>
        )}

        {/* TAB 3: UNIFIED CONTACTS & PROVENANCE INSPECTOR */}
        {activeTab === "contacts" && (
          <section className="space-y-6">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
              <div>
                <h2 className="text-base font-bold text-slate-900">
                  Unified Contacts &amp; Provenance Audit Log
                </h2>
                <p className="text-xs text-slate-600">
                  Click any golden contact row to inspect its field-by-field evidence provenance.
                </p>
              </div>
              <div className="relative w-full sm:w-80">
                <Search className="absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
                <input
                  type="text"
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  placeholder="Search name, email, company, source ID..."
                  className="w-full rounded-lg border border-slate-300 bg-white pl-9 pr-3 py-2 text-sm focus:border-indigo-500 focus:outline-none"
                />
              </div>
            </div>

            <div className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
              <div className="overflow-x-auto">
                <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
                  <thead className="bg-slate-50 text-slate-600 uppercase tracking-wider">
                    <tr>
                      <th className="px-4 py-3 font-semibold">Contact</th>
                      <th className="px-4 py-3 font-semibold">Email(s)</th>
                      <th className="px-4 py-3 font-semibold">Phone (E.164)</th>
                      <th className="px-4 py-3 font-semibold">Canonical Title</th>
                      <th className="px-4 py-3 font-semibold">Company</th>
                      <th className="px-4 py-3 font-semibold">Source Links</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {contacts.length === 0 ? (
                      <tr>
                        <td colSpan={6} className="px-4 py-8 text-center text-slate-500">
                          No unified contacts synced yet. Run a Live Sync from Tab 1.
                        </td>
                      </tr>
                    ) : (
                      contacts.map((c) => (
                        <tr
                          key={c.contact_id}
                          onClick={() => void handleOpenContact(c)}
                          className="cursor-pointer hover:bg-indigo-50/50 transition"
                        >
                          <td className="px-4 py-3 font-semibold text-slate-900">
                            {c.full_name}
                          </td>
                          <td className="px-4 py-3 font-mono text-slate-700">
                            <div>{c.primary_email || "—"}</div>
                            {c.secondary_emails.length > 0 && (
                              <div className="text-[10px] text-slate-400">
                                +{c.secondary_emails.join(", ")}
                              </div>
                            )}
                          </td>
                          <td className="px-4 py-3 font-mono text-slate-700">
                            {c.phone_e164 || "—"}
                          </td>
                          <td className="px-4 py-3 text-slate-700">
                            <span>{c.canonical_title || c.raw_title || "—"}</span>
                            <span className="ml-1.5 rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-medium text-slate-600">
                              {c.seniority}
                            </span>
                          </td>
                          <td className="px-4 py-3 text-slate-700">{c.company_name || "—"}</td>
                          <td className="px-4 py-3">
                            <div className="flex flex-wrap gap-1">
                              {Object.entries(c.source_links).map(([sys, id]) => (
                                <span
                                  key={`${sys}-${id}`}
                                  className="rounded border border-slate-200 bg-slate-50 px-1.5 py-0.5 font-mono text-[10px] text-slate-700"
                                >
                                  {sys === "salesforce" ? "SF" : "HS"}:{id}
                                </span>
                              ))}
                            </div>
                          </td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>
            </div>

            {recentAudits.length > 0 && (
              <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm space-y-3">
                <h3 className="text-sm font-bold text-slate-900">
                  Recent Global Audit Provenance Events
                </h3>
                <div className="divide-y divide-slate-100 text-xs">
                  {recentAudits.map((a) => (
                    <div
                      key={a.audit_id}
                      className="py-2.5 flex flex-wrap items-center justify-between gap-2"
                    >
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="rounded bg-slate-900 px-2 py-0.5 font-semibold text-white">
                          {a.action}
                        </span>
                        <span className="font-mono text-slate-700">{a.contact_id}</span>
                        <span className="text-slate-500">
                          ({a.traces.map((t) => `${t.rule_applied}[${t.evidence_id}]`).join(", ")})
                        </span>
                      </div>
                      <span className="text-slate-400">
                        {new Date(a.created_at).toLocaleString()}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </section>
        )}
      </main>

      <AuditDrawer
        contact={selectedContact}
        auditHistory={drawerAudits}
        loading={drawerLoading}
        onClose={() => setSelectedContact(null)}
      />
    </div>
  );
}
