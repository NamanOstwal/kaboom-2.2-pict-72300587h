"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  Activity,
  ArrowUpRight,
  Database,
  Eye,
  GitPullRequest,
  Layers,
  Play,
  RefreshCw,
  Search,
  Send,
  ShieldCheck,
  Sparkles,
  Users,
} from "lucide-react";
import {
  fetchAuditLog,
  fetchContactDetail,
  fetchContacts,
  fetchHitlQueue,
  fetchMetrics,
  fetchOutbox,
  resolveHitlItem,
  triggerDryRun,
  triggerLiveSync,
} from "@/lib/api";
import type {
  AuditProvenanceRecord,
  CanonicalContact,
  HitlReviewItem,
  MetricsResponse,
  OutboxEvent,
  SyncRunResult,
} from "@/lib/types";
import { AuditDrawer } from "@/components/AuditDrawer";
import { CrmBadge } from "@/components/CrmBadge";
import { DiffViewer } from "@/components/DiffViewer";
import { HitlCard } from "@/components/HitlCard";

type ActiveTab = "sync" | "hitl" | "contacts" | "outbox";
type ContactFilter = "ALL" | "DUAL_CRM" | "SF_ONLY" | "HS_ONLY" | "SHARED";

function initials(name: string): string {
  const parts = name.trim().split(/\s+/);
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return `${parts[0][0] || ""}${parts[parts.length - 1][0] || ""}`.toUpperCase();
}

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
  const [contactFilter, setContactFilter] = useState<ContactFilter>("ALL");

  const [recentAudits, setRecentAudits] = useState<AuditProvenanceRecord[]>([]);
  const [outboxEvents, setOutboxEvents] = useState<OutboxEvent[]>([]);

  const [selectedContact, setSelectedContact] = useState<CanonicalContact | null>(null);
  const [drawerAudits, setDrawerAudits] = useState<AuditProvenanceRecord[]>([]);
  const [drawerLoading, setDrawerLoading] = useState<boolean>(false);

  const refreshState = useCallback(async () => {
    try {
      const [mRes, hRes, cRes, aRes, oRes] = await Promise.all([
        fetchMetrics(),
        fetchHitlQueue(hitlFilter),
        fetchContacts(searchQuery),
        fetchAuditLog(),
        fetchOutbox("ALL"),
      ]);
      setMetrics(mRes);
      setHitlItems(hRes.items);
      setContacts(cRes.contacts);
      setRecentAudits(aRes.records.slice(0, 20));
      setOutboxEvents(oRes.events);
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

  const filteredContacts = useMemo(() => {
    return contacts.filter((c) => {
      const hasSf = Boolean(c.source_links.salesforce);
      const hasHs = Boolean(c.source_links.hubspot);
      if (contactFilter === "DUAL_CRM") return hasSf && hasHs;
      if (contactFilter === "SF_ONLY") return hasSf && !hasHs;
      if (contactFilter === "HS_ONLY") return hasHs && !hasSf;
      if (contactFilter === "SHARED") return c.is_shared_inbox;
      return true;
    });
  }, [contacts, contactFilter]);

  const pendingHitlCount = metrics?.hitl_queue?.PENDING ?? 0;
  const dispatchedCount = metrics?.outbox_events?.DISPATCHED ?? 0;
  const pendingOutboxCount = metrics?.outbox_events?.PENDING ?? 0;

  return (
    <div className="min-h-screen flex flex-col bg-[#fdfdfd] text-[#16121a]">
        {/* Top Navigation Bar (No brand logo, clean CRM header) */}
      <header className="sticky top-0 z-40 border-b border-black/10 bg-[#fdfdfde8] backdrop-blur-xl">
        <div className="mx-auto flex h-16 max-w-[1440px] items-center justify-between gap-4 px-4 sm:px-6 lg:px-8">
          <div className="flex items-center gap-3 min-w-0">
            <span className="font-sans text-lg font-semibold tracking-tight text-[#16121a] whitespace-nowrap">
              ContactSync CRM
            </span>
            <span className="hidden sm:inline-block h-4 w-px bg-black/15" />
            <span className="hidden sm:inline-flex items-center rounded-full border border-black/10 bg-[#f8f8f8] px-3 py-1 font-mono text-xs font-medium text-[#16121aa8] whitespace-nowrap">
              Revenue Graph
            </span>
          </div>

          <div className="flex items-center gap-2 text-xs shrink-0">
            <span className="hidden md:inline-flex items-center gap-1.5 rounded-full border border-[#00a1e038] bg-[#00a1e00d] px-3 py-1 font-mono text-xs font-medium text-[#0277a8] whitespace-nowrap">
              <img src="/assets/salesforce.svg" alt="" className="h-3.5 w-3.5 shrink-0" />
              Salesforce
              <span className="h-1.5 w-1.5 rounded-full bg-[#0e9e54]" />
            </span>

            <span className="hidden md:inline-flex items-center gap-1.5 rounded-full border border-[#ff7a5938] bg-[#ff7a590f] px-3 py-1 font-mono text-xs font-medium text-[#c7492a] whitespace-nowrap">
              <img src="/assets/hubspot.svg" alt="" className="h-3.5 w-3.5 shrink-0" />
              HubSpot
              <span className="h-1.5 w-1.5 rounded-full bg-[#0e9e54]" />
            </span>

            <span className="inline-flex items-center gap-1.5 rounded-full border border-black/10 bg-white px-3 py-1 font-mono text-xs font-medium text-[#16121aa8] whitespace-nowrap">
              <Database className="h-3.5 w-3.5 text-[#0e9e54] shrink-0" />
              {metrics?.sqlite_journal_mode?.toUpperCase() || "WAL"}
            </span>

            <span className="inline-flex items-center gap-1.5 rounded-full border border-[#ad30a538] bg-[#ad30a510] px-3 py-1 font-mono text-xs font-medium text-[#83247d] whitespace-nowrap">
              <Sparkles className="h-3.5 w-3.5 text-[#ad30a5] shrink-0" />
              {metrics?.llm_provider || "mock"}
            </span>

            <button
              type="button"
              onClick={() => void refreshState()}
              className="inline-flex items-center gap-1.5 rounded-full border border-black/15 bg-white px-3.5 py-1 text-xs font-medium text-[#16121a] hover:bg-[#f6f6f6] transition whitespace-nowrap"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              <span className="hidden sm:inline">Refresh</span>
            </button>
          </div>
        </div>
      </header>

      {/* CRM Shell Layout */}
      <div className="mx-auto flex w-full max-w-[1440px] flex-1 flex-col lg:flex-row">
        {/* Left CRM Sidebar */}
        <aside className="lg:w-60 shrink-0 border-b lg:border-b-0 lg:border-r border-black/10 bg-[#f8f8f8] px-3.5 py-4 lg:py-6 flex flex-col justify-between gap-6">
          <div className="space-y-1.5">
            <div className="px-3 pb-2 font-mono text-[10px] font-medium uppercase tracking-[0.16em] text-[#16121a80]">
              Workspace
            </div>
            <div className="flex lg:flex-col gap-1.5 overflow-x-auto pb-1 lg:pb-0">
              <button
                type="button"
                onClick={() => setActiveTab("sync")}
                className={`flex items-center justify-between gap-2.5 rounded-xl px-3.5 py-2.5 text-sm font-medium whitespace-nowrap transition ${
                  activeTab === "sync"
                    ? "bg-[#ad30a5] text-white shadow-[0_6px_20px_rgba(173,48,165,0.28)]"
                    : "text-[#16121aa8] hover:bg-black/[0.04] hover:text-[#16121a]"
                }`}
              >
                <span className="flex items-center gap-2.5">
                  <GitPullRequest className="h-4 w-4" />
                  Sync &amp; Diffs
                </span>
              </button>

              <button
                type="button"
                onClick={() => setActiveTab("hitl")}
                className={`flex items-center justify-between gap-2.5 rounded-xl px-3.5 py-2.5 text-sm font-medium whitespace-nowrap transition ${
                  activeTab === "hitl"
                    ? "bg-[#ad30a5] text-white shadow-[0_6px_20px_rgba(173,48,165,0.28)]"
                    : "text-[#16121aa8] hover:bg-black/[0.04] hover:text-[#16121a]"
                }`}
              >
                <span className="flex items-center gap-2.5">
                  <ShieldCheck className="h-4 w-4" />
                  HITL Queue
                </span>
                {pendingHitlCount > 0 && (
                  <span
                    className={`rounded-full px-2 py-0.5 font-mono text-[11px] font-semibold ${
                      activeTab === "hitl"
                        ? "bg-white text-[#83247d]"
                        : "bg-[#ad30a518] text-[#83247d]"
                    }`}
                  >
                    {pendingHitlCount}
                  </span>
                )}
              </button>

              <button
                type="button"
                onClick={() => setActiveTab("contacts")}
                className={`flex items-center justify-between gap-2.5 rounded-xl px-3.5 py-2.5 text-sm font-medium whitespace-nowrap transition ${
                  activeTab === "contacts"
                    ? "bg-[#ad30a5] text-white shadow-[0_6px_20px_rgba(173,48,165,0.28)]"
                    : "text-[#16121aa8] hover:bg-black/[0.04] hover:text-[#16121a]"
                }`}
              >
                <span className="flex items-center gap-2.5">
                  <Users className="h-4 w-4" />
                  Contacts CRM
                </span>
                <span
                  className={`rounded-full px-2 py-0.5 font-mono text-[11px] ${
                    activeTab === "contacts"
                      ? "bg-white/20 text-white"
                      : "bg-black/[0.06] text-[#16121a80]"
                  }`}
                >
                  {metrics?.unified_contacts ?? 0}
                </span>
              </button>

              <button
                type="button"
                onClick={() => setActiveTab("outbox")}
                className={`flex items-center justify-between gap-2.5 rounded-xl px-3.5 py-2.5 text-sm font-medium whitespace-nowrap transition ${
                  activeTab === "outbox"
                    ? "bg-[#ad30a5] text-white shadow-[0_6px_20px_rgba(173,48,165,0.28)]"
                    : "text-[#16121aa8] hover:bg-black/[0.04] hover:text-[#16121a]"
                }`}
              >
                <span className="flex items-center gap-2.5">
                  <Layers className="h-4 w-4" />
                  Outbox &amp; Audit
                </span>
                <span
                  className={`rounded-full px-2 py-0.5 font-mono text-[11px] ${
                    activeTab === "outbox"
                      ? "bg-white/20 text-white"
                      : "bg-black/[0.06] text-[#16121a80]"
                  }`}
                >
                  {dispatchedCount + pendingOutboxCount}
                </span>
              </button>
            </div>
          </div>

          {/* Telemetry Card in Sidebar */}
          <div className="hidden lg:block rounded-2xl border border-black/10 bg-white p-4 space-y-3 text-xs">
            <div className="flex items-center justify-between">
              <span className="font-mono text-[10px] uppercase tracking-[0.14em] text-[#16121a80]">
                Sync Telemetry
              </span>
              <span className="h-2 w-2 rounded-full bg-[#0e9e54]" />
            </div>
            <div className="grid grid-cols-2 gap-2.5">
              <div className="min-w-0 rounded-xl bg-[#f8f8f8] p-3">
                <div className="text-[11px] font-medium text-[#16121a99] truncate">Contacts</div>
                <div className="font-sans text-xl font-semibold text-[#16121a] tabular-nums">
                  {metrics?.unified_contacts ?? 0}
                </div>
              </div>
              <div className="min-w-0 rounded-xl bg-[#f8f8f8] p-3">
                <div className="text-[11px] font-medium text-[#16121a99] truncate">Outbox Sent</div>
                <div className="font-sans text-xl font-semibold text-[#0e9e54] tabular-nums">
                  {dispatchedCount}
                </div>
              </div>
            </div>
            {metrics?.cursors && metrics.cursors.length > 0 && (
              <div className="space-y-1.5 pt-1 border-t border-black/[0.06]">
                {metrics.cursors.map((cur) => (
                  <div
                    key={cur.source_system}
                    className="flex items-center justify-between text-[11px]"
                  >
                    <span className="font-mono uppercase text-[#16121a80]">
                      {cur.source_system === "salesforce" ? "SF" : "HS"} cursor
                    </span>
                    <span className="font-mono text-[#16121a]">
                      {new Date(cur.last_synced_at).toLocaleDateString()}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>
        </aside>

        {/* Main Workspace Canvas */}
        <main className="relative flex-1 min-w-0 overflow-x-hidden px-4 sm:px-6 lg:px-7 xl:px-9 py-7 space-y-6">
          {/* Subtle Kaboom signature ambient radial glow */}
          <div
            aria-hidden="true"
            className="pointer-events-none absolute -top-24 right-0 h-72 w-72 rounded-full bg-[#ad30a5] opacity-[0.07] blur-[90px]"
          />

          {errorMsg && (
            <div className="relative rounded-2xl border border-[#b3261e33] bg-[#b3261e0a] p-4 text-sm text-[#b3261e]">
              <strong className="font-semibold">Backend Error:</strong> {errorMsg}
            </div>
          )}

          {/* TAB 1: SYNC & DRY-RUN DIFFS */}
          {activeTab === "sync" && (
            <section className="relative space-y-6">
              <div className="rounded-2xl border border-black/10 bg-white p-6 shadow-[0_1px_3px_rgba(22,18,26,0.04)] flex flex-col xl:flex-row xl:items-center xl:justify-between gap-5">
                <div className="space-y-2 max-w-2xl">
                  <span className="kaboom-eyebrow">Incremental Engine · Stage 1–4</span>
                  <h1 className="font-display text-2xl sm:text-3xl font-normal tracking-[-0.015em] text-[#16121a]">
                    Cross-CRM Contact Sync &amp; Conflict Resolution
                  </h1>
                  <p className="text-sm text-[#16121aa8]">
                    Preview every proposed merge, creation, and HITL escalation with{" "}
                    <span className="font-medium text-[#16121a]">Dry-Run Mode</span> before
                    committing atomically to SQLite WAL and the async Outbox.
                  </p>
                </div>

                <div className="flex flex-wrap items-center gap-3 shrink-0">
                  <label className="inline-flex items-center gap-2 rounded-full border border-black/10 bg-[#f8f8f8] px-3.5 py-2 text-xs text-[#16121aa8] cursor-pointer hover:border-black/20">
                    <input
                      type="checkbox"
                      checked={mockLlm}
                      onChange={(e) => setMockLlm(e.target.checked)}
                      className="rounded border-black/20 text-[#ad30a5] focus:ring-[#ad30a5]"
                    />
                    Offline Heuristic Mode
                  </label>

                  <button
                    type="button"
                    disabled={runningAction !== null}
                    onClick={() => void handleDryRun()}
                    className="inline-flex items-center gap-2 rounded-full border border-black/15 bg-white px-5 py-2.5 text-sm font-medium text-[#16121a] hover:bg-[#f6f6f6] transition disabled:opacity-50"
                  >
                    <Eye className="h-4 w-4 text-[#83247d]" />
                    {runningAction === "dry" ? "Previewing..." : "Run Dry-Run Preview"}
                  </button>

                  <button
                    type="button"
                    disabled={runningAction !== null}
                    onClick={() => void handleLiveSync()}
                    className="inline-flex items-center gap-2 rounded-full bg-[#ad30a5] px-5 py-2.5 text-sm font-medium text-white shadow-[0_8px_24px_rgba(173,48,165,0.28)] hover:bg-[#b749b0] transition disabled:opacity-50"
                  >
                    <Play className="h-4 w-4" />
                    {runningAction === "sync" ? "Syncing..." : "Execute Live Sync"}
                  </button>
                </div>
              </div>

              {lastRun ? (
                <div className="space-y-5">
                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-3.5">
                    {[
                      {
                        label: "Mode",
                        value: lastRun.dry_run ? "DRY-RUN" : "COMMITTED",
                        accent: lastRun.dry_run ? "text-[#83247d]" : "text-[#0e9e54]",
                      },
                      { label: "Fetched", value: lastRun.fetched_records },
                      { label: "Idemp. Drop", value: lastRun.skipped_idempotent },
                      { label: "Created", value: lastRun.created, accent: "text-[#0e9e54]" },
                      { label: "Updated", value: lastRun.updated, accent: "text-[#2a6fdb]" },
                      { label: "Merged", value: lastRun.merged, accent: "text-[#ad30a5]" },
                      {
                        label: "HITL Flagged",
                        value: lastRun.flagged_for_human,
                        accent: "text-[#b3261e]",
                      },
                      { label: "Latency", value: `${lastRun.duration_ms} ms` },
                    ].map((kpi) => (
                      <div
                        key={kpi.label}
                        className="min-w-0 rounded-2xl border border-black/10 bg-white px-4 py-3.5 shadow-[0_1px_2px_rgba(22,18,26,0.03)]"
                      >
                        <div className="font-mono text-[11px] font-medium uppercase tracking-[0.1em] text-[#16121a80] truncate">
                          {kpi.label}
                        </div>
                        <div
                          className={`mt-1.5 font-sans text-lg sm:text-xl font-semibold tracking-tight tabular-nums truncate ${
                            kpi.accent || "text-[#16121a]"
                          }`}
                          title={String(kpi.value)}
                        >
                          {kpi.value}
                        </div>
                      </div>
                    ))}
                  </div>

                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div className="flex items-center gap-2">
                      <span className="font-display text-lg text-[#16121a]">
                        Resolution Diffs
                      </span>
                      <span className="rounded-full bg-black/[0.06] px-2.5 py-0.5 font-mono text-xs text-[#16121aa8]">
                        {lastRun.diffs.length}
                      </span>
                    </div>
                    <div className="flex flex-wrap gap-1.5">
                      {["ALL", "CREATE", "UPDATE", "FLAG_FOR_HUMAN", "NO_OP"].map((op) => (
                        <button
                          key={op}
                          type="button"
                          onClick={() => setDiffFilter(op)}
                          className={`rounded-full px-3.5 py-1 font-mono text-[11px] font-medium transition ${
                            diffFilter === op
                              ? "bg-[#16121a] text-white"
                              : "border border-black/10 bg-white text-[#16121a80] hover:text-[#16121a]"
                          }`}
                        >
                          {op}
                        </button>
                      ))}
                    </div>
                  </div>

                  <DiffViewer diffs={lastRun.diffs} filterOp={diffFilter} />
                </div>
              ) : (
                <DiffViewer diffs={[]} filterOp="ALL" />
              )}
            </section>
          )}

          {/* TAB 2: HITL REVIEW QUEUE */}
          {activeTab === "hitl" && (
            <section className="relative space-y-5">
              <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4">
                <div className="space-y-1.5">
                  <span className="kaboom-eyebrow">Human-in-the-Loop Governance</span>
                  <h1 className="font-display text-2xl sm:text-3xl font-normal tracking-[-0.015em] text-[#16121a]">
                    Ambiguity &amp; Shared-Inbox Review Queue
                  </h1>
                  <p className="text-sm text-[#16121aa8]">
                    Every uncertain cluster or shared-inbox trap pauses here with cited snippets
                    until a reviewer signs off.
                  </p>
                </div>

                <div className="flex gap-2 shrink-0">
                  {(["PENDING", "ALL"] as const).map((status) => (
                    <button
                      key={status}
                      type="button"
                      onClick={() => setHitlFilter(status)}
                      className={`rounded-full px-4 py-1.5 font-mono text-xs font-medium transition ${
                        hitlFilter === status
                          ? "bg-[#ad30a5] text-white"
                          : "border border-black/10 bg-white text-[#16121aa8] hover:text-[#16121a]"
                      }`}
                    >
                      {status === "PENDING" ? `Pending (${pendingHitlCount})` : "All History"}
                    </button>
                  ))}
                </div>
              </div>

              {hitlItems.length === 0 ? (
                <div className="rounded-2xl border border-dashed border-black/15 bg-white p-12 text-center text-sm text-[#16121a80]">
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

          {/* TAB 3: UNIFIED CONTACTS CRM DIRECTORY */}
          {activeTab === "contacts" && (
            <section className="relative space-y-5">
              <div className="flex flex-col lg:flex-row lg:items-end justify-between gap-4">
                <div className="space-y-1.5">
                  <span className="kaboom-eyebrow">Golden Customer Graph</span>
                  <h1 className="font-display text-2xl sm:text-3xl font-normal tracking-[-0.015em] text-[#16121a]">
                    Unified Contacts Directory
                  </h1>
                  <p className="text-sm text-[#16121aa8]">
                    Select any contact row to open its full CRM profile &amp; evidence provenance
                    timeline.
                  </p>
                </div>

                <div className="relative w-full lg:w-80">
                  <Search className="absolute left-3.5 top-2.5 h-4 w-4 text-[#16121a57]" />
                  <input
                    type="text"
                    value={searchQuery}
                    onChange={(e) => setSearchQuery(e.target.value)}
                    placeholder="Search name, email, account, title..."
                    className="w-full rounded-full border border-black/15 bg-white pl-10 pr-4 py-2 text-sm text-[#16121a] placeholder:text-[#16121a57] focus:border-[#ad30a5] focus:outline-none"
                  />
                </div>
              </div>

              {/* CRM Segment Chips */}
              <div className="flex flex-wrap gap-2">
                {(
                  [
                    { id: "ALL", label: `All Contacts (${contacts.length})` },
                    { id: "DUAL_CRM", label: "Synced in Both CRMs" },
                    { id: "SF_ONLY", label: "Salesforce Only" },
                    { id: "HS_ONLY", label: "HubSpot Only" },
                    { id: "SHARED", label: "Shared Inbox Flagged" },
                  ] as const
                ).map((chip) => (
                  <button
                    key={chip.id}
                    type="button"
                    onClick={() => setContactFilter(chip.id)}
                    className={`rounded-full px-3.5 py-1 text-xs font-medium transition ${
                      contactFilter === chip.id
                        ? "bg-[#16121a] text-white"
                        : "border border-black/10 bg-white text-[#16121aa8] hover:border-black/25 hover:text-[#16121a]"
                    }`}
                  >
                    {chip.label}
                  </button>
                ))}
              </div>

              <div className="overflow-hidden rounded-2xl border border-black/10 bg-white shadow-[0_1px_3px_rgba(22,18,26,0.04)]">
                <div className="overflow-x-auto">
                  <table className="w-full divide-y divide-black/[0.06] text-left text-xs">
                    <thead className="bg-[#f8f8f8] font-mono text-[10px] uppercase tracking-[0.1em] text-[#16121a80]">
                      <tr>
                        <th className="pl-4 pr-3 py-3.5 font-medium">Contact</th>
                        <th className="px-3 py-3.5 font-medium">Account</th>
                        <th className="px-3 py-3.5 font-medium">Role &amp; Seniority</th>
                        <th className="px-3 py-3.5 font-medium">Email(s)</th>
                        <th className="px-3 py-3.5 font-medium whitespace-nowrap">Phone (E.164)</th>
                        <th className="px-3 py-3.5 font-medium whitespace-nowrap">Linked CRMs</th>
                        <th className="sticky right-0 z-10 bg-[#f8f8f8] pl-3 pr-4 py-3.5 font-medium text-right whitespace-nowrap shadow-[-8px_0_12px_-10px_rgba(22,18,26,0.12)]">
                          Audit
                        </th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-black/[0.05]">
                      {filteredContacts.length === 0 ? (
                        <tr>
                          <td colSpan={7} className="px-5 py-12 text-center text-sm text-[#16121a80]">
                            No contacts match this view. Run a Live Sync from the Sync &amp; Diffs
                            tab.
                          </td>
                        </tr>
                      ) : (
                        filteredContacts.map((c) => (
                          <tr
                            key={c.contact_id}
                            onClick={() => void handleOpenContact(c)}
                            className="group cursor-pointer hover:bg-[#fcf6fb] transition-colors"
                          >
                            <td className="pl-4 pr-3 py-3">
                              <div className="flex items-center gap-2.5 min-w-[140px]">
                                <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-gradient-to-br from-[#ad30a5] to-[#6f1f6a] font-mono text-[11px] font-semibold text-white">
                                  {initials(c.full_name)}
                                </div>
                                <div className="min-w-0">
                                  <div className="font-medium text-sm text-[#16121a] group-hover:text-[#83247d] transition leading-snug">
                                    {c.full_name}
                                  </div>
                                  <div className="font-mono text-[10px] text-[#16121a57] whitespace-nowrap">
                                    {c.contact_id.slice(0, 10)}...
                                  </div>
                                </div>
                              </div>
                            </td>
                            <td className="px-3 py-3 max-w-[155px]">
                              <div className="font-medium text-[#16121a] leading-snug">
                                {c.company_name || "—"}
                              </div>
                              {c.company_domain && (
                                <div className="font-mono text-[10px] text-[#16121a80] break-all">
                                  {c.company_domain}
                                </div>
                              )}
                            </td>
                            <td className="px-3 py-3 max-w-[150px]">
                              <div className="text-[#16121a] leading-snug">
                                {c.canonical_title || c.raw_title || "—"}
                              </div>
                              <span className="mt-1 inline-block rounded-full border border-[#ad30a533] bg-[#ad30a510] px-2 py-0.5 font-mono text-[10px] font-medium text-[#83247d]">
                                {c.seniority}
                              </span>
                            </td>
                            <td className="px-3 py-3 max-w-[190px] font-mono text-[11px] text-[#16121aa8]">
                              <div className="text-[#16121a] break-all">
                                {c.primary_email || "—"}
                              </div>
                              {c.secondary_emails.length > 0 && (
                                <div className="mt-0.5 text-[10px] text-[#16121a57] break-all">
                                  +{c.secondary_emails.join(", ")}
                                </div>
                              )}
                            </td>
                            <td className="px-3 py-3 font-mono text-[11px] text-[#16121aa8] whitespace-nowrap">
                              {c.phone_e164 || "—"}
                            </td>
                            <td className="px-3 py-3">
                              <div className="flex flex-col items-start gap-1">
                                {Object.entries(c.source_links).map(([sys, id]) => (
                                  <CrmBadge
                                    key={`${sys}-${id}`}
                                    system={sys}
                                    recordId={id}
                                    compact
                                  />
                                ))}
                              </div>
                            </td>
                            <td className="sticky right-0 z-10 bg-white group-hover:bg-[#fcf6fb] transition-colors pl-3 pr-4 py-3 text-right whitespace-nowrap shadow-[-8px_0_12px_-10px_rgba(22,18,26,0.1)]">
                              <span className="inline-flex items-center gap-1 rounded-full border border-black/15 bg-white px-2.5 py-1 font-mono text-[10px] font-medium text-[#16121aa8] group-hover:border-[#ad30a538] group-hover:text-[#83247d]">
                                Trace <ArrowUpRight className="h-3 w-3" />
                              </span>
                            </td>
                          </tr>
                        ))
                      )}
                    </tbody>
                  </table>
                </div>
              </div>
            </section>
          )}

          {/* TAB 4: TRANSACTIONAL OUTBOX & AUDIT STREAM */}
          {activeTab === "outbox" && (
            <section className="relative space-y-6">
              <div className="space-y-1.5">
                <span className="kaboom-eyebrow">Event-Driven Egress &amp; Audit Ledger</span>
                <h1 className="font-display text-2xl sm:text-3xl font-normal tracking-[-0.015em] text-[#16121a]">
                  Transactional Outbox &amp; Provenance Log
                </h1>
                <p className="text-sm text-[#16121aa8]">
                  Egress intents committed atomically alongside unified contacts and dispatched
                  asynchronously by the background asyncio worker.
                </p>
              </div>

              <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
                {/* Outbox Queue */}
                <div className="rounded-2xl border border-black/10 bg-white p-5 shadow-[0_1px_2px_rgba(22,18,26,0.04)] space-y-4">
                  <div className="flex items-center justify-between">
                    <h2 className="flex items-center gap-2 font-display text-lg text-[#16121a]">
                      <Send className="h-4 w-4 text-[#ad30a5]" />
                      Outbox Events ({outboxEvents.length})
                    </h2>
                    <span className="rounded-full border border-[#0e9e5438] bg-[#0e9e5412] px-2.5 py-0.5 font-mono text-[11px] font-medium text-[#0e9e54]">
                      {dispatchedCount} DISPATCHED
                    </span>
                  </div>

                  {outboxEvents.length === 0 ? (
                    <p className="text-sm text-[#16121a80] py-6 text-center">
                      No outbox events queued yet.
                    </p>
                  ) : (
                    <div className="divide-y divide-black/[0.06] max-h-[540px] overflow-y-auto pr-1">
                      {outboxEvents.map((evt) => (
                        <div key={evt.event_id} className="py-3 text-xs space-y-1">
                          <div className="flex items-center justify-between gap-2">
                            <span className="font-mono font-semibold text-[#16121a]">
                              {evt.event_type}
                            </span>
                            <span
                              className={`rounded-full border px-2 py-0.5 font-mono text-[10px] font-medium ${
                                evt.status === "DISPATCHED"
                                  ? "border-[#0e9e5438] bg-[#0e9e5412] text-[#0e9e54]"
                                  : "border-[#ad30a538] bg-[#ad30a512] text-[#83247d]"
                              }`}
                            >
                              {evt.status}
                            </span>
                          </div>
                          <div className="flex items-center justify-between font-mono text-[11px] text-[#16121a80]">
                            <span>aggregate: {evt.aggregate_id.slice(0, 18)}</span>
                            <span>{new Date(evt.created_at).toLocaleTimeString()}</span>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>

                {/* Global Audit Log */}
                <div className="rounded-2xl border border-black/10 bg-white p-5 shadow-[0_1px_2px_rgba(22,18,26,0.04)] space-y-4">
                  <div className="flex items-center justify-between">
                    <h2 className="flex items-center gap-2 font-display text-lg text-[#16121a]">
                      <Activity className="h-4 w-4 text-[#0e9e54]" />
                      Recent Audit Provenance ({recentAudits.length})
                    </h2>
                  </div>

                  {recentAudits.length === 0 ? (
                    <p className="text-sm text-[#16121a80] py-6 text-center">
                      No audit provenance records logged yet.
                    </p>
                  ) : (
                    <div className="divide-y divide-black/[0.06] max-h-[540px] overflow-y-auto pr-1">
                      {recentAudits.map((a) => (
                        <div key={a.audit_id} className="py-3 text-xs space-y-1.5">
                          <div className="flex items-center justify-between gap-2">
                            <div className="flex items-center gap-2">
                              <span className="rounded-full bg-[#16121a] px-2.5 py-0.5 font-mono text-[10px] font-medium text-white">
                                {a.action}
                              </span>
                              <span className="font-mono text-[11px] text-[#16121a]">
                                {a.contact_id.slice(0, 16)}
                              </span>
                            </div>
                            <span className="font-mono text-[11px] text-[#16121a57]">
                              {(a.confidence * 100).toFixed(0)}% conf
                            </span>
                          </div>
                          <div className="flex flex-wrap gap-1">
                            {a.traces.map((t, idx) => (
                              <span
                                key={`${t.field_name}-${idx}`}
                                className="rounded-full border border-black/10 bg-[#f8f8f8] px-2 py-0.5 font-mono text-[10px] text-[#16121aa8]"
                              >
                                {t.rule_applied} [{t.evidence_id}]
                              </span>
                            ))}
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            </section>
          )}
        </main>
      </div>

      <AuditDrawer
        contact={selectedContact}
        auditHistory={drawerAudits}
        loading={drawerLoading}
        onClose={() => setSelectedContact(null)}
      />
    </div>
  );
}
