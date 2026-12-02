"""Incremental Cross-CRM Sync Demonstration Script (Run 1 -> Delta Mutation -> Run 2).

Demonstrates:
1. Run 1 (Baseline): Syncs all 29 baseline records from Unix epoch -> T1, commits
   unified contacts, HITL items, audit trails, and outbox events in one BEGIN IMMEDIATE txn.
2. Delta Mutation: Applies 4 post-T1 updates/inserts (Mateo Silva SF update + HS match,
   Clara Oswald title promotion, Victor Alvarez create).
3. Run 2 (Incremental): Advances from T1 cursor, ingests ONLY the 4 modified records,
   skips all 29 unchanged baseline records, and computes exact UPDATE/CREATE diffs.
4. Run 3 (Idempotency): Immediately re-runs with zero changes -> 0 fetched, 0 processed.

Usage:
    python scripts/demo_incremental.py
    python scripts/demo_incremental.py --apply-delta --in-place   # also updates data/raw + data/sync_state.db
"""

from __future__ import annotations

import argparse
import asyncio
import json
import shutil
import sys
from pathlib import Path

from rich.console import Console
from rich.panel import Panel
from rich.table import Table

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.app.adapters.crm_json_adapter import FileCRMConnectorAdapter, JsonActivityAdapter
from backend.app.adapters.llm_adjudicator import HybridLLMAdjudicator
from backend.app.adapters.sqlite_repository import SQLiteStateRepository
from backend.app.config import get_settings
from backend.app.pipeline.resolver import ConflictResolver
from backend.app.pipeline.sync_engine import AsyncOutboxWorker, CrossCRMSyncEngine, SyncRunResult
from scripts.generate_data import write_generated_data


def _apply_delta_mutations(raw_dir: Path) -> int:
    """Merge delta_batch.json records into salesforce_export.json and hubspot_export.json."""
    delta_path = raw_dir / "delta_batch.json"
    delta = json.loads(delta_path.read_text(encoding="utf-8"))

    sf_path = raw_dir / "salesforce_export.json"
    sf_data = json.loads(sf_path.read_text(encoding="utf-8"))
    sf_by_id = {c["Id"]: c for c in sf_data["contacts"]}
    for upd in delta["salesforce_updates"]:
        sf_by_id[upd["Id"]] = upd
    sf_data["contacts"] = list(sf_by_id.values())
    sf_path.write_text(json.dumps(sf_data, indent=2), encoding="utf-8")

    hs_path = raw_dir / "hubspot_export.json"
    hs_data = json.loads(hs_path.read_text(encoding="utf-8"))
    hs_by_id = {c["hs_object_id"]: c for c in hs_data["contacts"]}
    for upd in delta["hubspot_updates"]:
        hs_by_id[upd["hs_object_id"]] = upd
    hs_data["contacts"] = list(hs_by_id.values())
    hs_path.write_text(json.dumps(hs_data, indent=2), encoding="utf-8")

    return len(delta["salesforce_updates"]) + len(delta["hubspot_updates"])


def _render_run_summary(console: Console, label: str, res: SyncRunResult) -> None:
    table = Table(title=label, show_header=True)
    table.add_column("Metric", style="cyan")
    table.add_column("Value", style="bold white")

    table.add_row("Sync Run ID", res.sync_run_id)
    table.add_row("Duration (ms)", f"{res.duration_ms} ms")
    table.add_row("Cursors Before", json.dumps({k: v.isoformat() for k, v in res.cursors_before.items()}))
    table.add_row("Cursors After", json.dumps({k: v.isoformat() for k, v in res.cursors_after.items()}))
    table.add_row("Records Fetched (post-cursor)", str(res.fetched_records))
    table.add_row("Skipped (Idempotent)", str(res.skipped_idempotent))
    table.add_row("Records Processed", str(res.records_processed))
    table.add_row("Clusters Evaluated (Fast-Path / LLM)", f"{res.clusters_evaluated} ({res.fast_path_resolved} / {res.llm_adjudicated})")
    table.add_row(
        "Outcomes (Created / Updated / Merged / HITL / No-Op)",
        f"{res.created} / {res.updated} / {res.merged} / {res.flagged_for_human} / {res.no_ops}",
    )
    table.add_row("Outbox Events Queued", str(res.outbox_events_queued))
    console.print(table)

    if res.diffs:
        diff_table = Table(title=f"{label} — Diffs ({len(res.diffs)})")
        diff_table.add_column("Operation", style="green")
        diff_table.add_column("Target ID", style="dim")
        diff_table.add_column("Source Links", style="cyan")
        diff_table.add_column("Summary / Evidence")
        for d in res.diffs[:8]:
            ev_badges = ", ".join(t.evidence_id for t in d.field_diffs[:2])
            diff_table.add_row(
                d.operation,
                d.target_contact_id[:16],
                json.dumps(d.source_ids),
                f"{d.summary_reasoning[:70]} [{ev_badges}]",
            )
        if len(res.diffs) > 8:
            diff_table.add_row("...", f"+{len(res.diffs) - 8} more", "", "")
        console.print(diff_table)


async def run_demo(in_place: bool = False, apply_delta: bool = True, mock_llm: bool = True) -> None:
    console = Console()
    settings = get_settings()

    if in_place:
        work_raw = ROOT_DIR / "data" / "raw"
        db_path = settings.sqlite_db_path
        if db_path.exists():
            db_path.unlink()
        write_generated_data(seed=42, raw_dir=work_raw)
    else:
        work_dir = ROOT_DIR / "data" / ".demo_workspace"
        if work_dir.exists():
            shutil.rmtree(work_dir)
        work_raw = work_dir / "raw"
        db_path = work_dir / "demo_sync.db"
        write_generated_data(seed=42, raw_dir=work_raw, manifest_path=work_dir / "seed_manifest.json")

    repo = SQLiteStateRepository(db_path)
    worker = AsyncOutboxWorker(repo)

    def make_engine() -> CrossCRMSyncEngine:
        return CrossCRMSyncEngine(
            connectors=[
                FileCRMConnectorAdapter("salesforce", work_raw / "salesforce_export.json"),
                FileCRMConnectorAdapter("hubspot", work_raw / "hubspot_export.json"),
            ],
            activity_source=JsonActivityAdapter(work_raw / "activities.json"),
            repository=repo,
            resolver=ConflictResolver(
                adjudicator=HybridLLMAdjudicator(settings=settings, force_mock=mock_llm),
                confidence_threshold=settings.confidence_threshold,
                max_concurrency=settings.llm_max_concurrency,
            ),
        )

    console.print(
        Panel.fit(
            "[bold magenta]Kaboom Cross-CRM Incremental Sync Demo[/bold magenta]\n"
            f"Workspace: {work_raw}\nSQLite WAL DB: {db_path}",
            border_style="magenta",
        )
    )

    # Run 1: Baseline Sync
    engine = make_engine()
    run1 = await engine.run_sync(dry_run=False)
    drained1 = worker.process_once()
    _render_run_summary(console, "RUN 1: Baseline Initial Sync (Epoch -> T1)", run1)
    console.print(f"[green]OutboxWorker asynchronously dispatched {drained1} egress event(s).[/green]\n")

    # Apply 4 post-T1 delta mutations
    if apply_delta:
        applied = _apply_delta_mutations(work_raw)
        console.print(
            Panel(
                f"Applied [bold yellow]{applied} delta CRM mutations[/bold yellow] after T1:\n"
                "1. SF 003SF000012 (Mateo Silva): added +1-617-555-0177 & promoted to 'VP of IT'\n"
                "2. HS hs-1015 (Mateo Silva): new HubSpot lead matching Mateo Silva\n"
                "3. SF 003SF000016 (Victor Alvarez): brand-new Kestrel Bio contact\n"
                "4. HS hs-1011 (Clara Oswald): promoted to 'Principal Cloud Architect'",
                title="Delta Mutation Event (T2 > T1)",
                border_style="yellow",
            )
        )

    # Run 2: Incremental Sync
    run2 = await engine.run_sync(dry_run=False)
    drained2 = worker.process_once()
    _render_run_summary(console, "RUN 2: Incremental Delta Sync (T1 -> T2)", run2)
    console.print(f"[green]OutboxWorker asynchronously dispatched {drained2} egress event(s).[/green]\n")

    # Run 3: Zero-change Idempotency Verification
    run3 = await engine.run_sync(dry_run=False)
    _render_run_summary(console, "RUN 3: No-Op Idempotency Verification", run3)

    if not in_place and (ROOT_DIR / "data" / ".demo_workspace").exists():
        shutil.rmtree(ROOT_DIR / "data" / ".demo_workspace")


def main() -> None:
    parser = argparse.ArgumentParser(description="Demonstrate two-run incremental Cross-CRM sync.")
    parser.add_argument(
        "--apply-delta",
        action="store_true",
        default=True,
        help="Apply post-T1 delta mutations between Run 1 and Run 2 (default: True).",
    )
    parser.add_argument(
        "--in-place",
        action="store_true",
        help="Operate directly on data/raw and data/sync_state.db instead of isolated demo workspace.",
    )
    parser.add_argument(
        "--live-llm",
        action="store_true",
        help="Use configured LLM provider from .env instead of deterministic offline fallback.",
    )
    args = parser.parse_args()
    asyncio.run(
        run_demo(
            in_place=args.in_place,
            apply_delta=args.apply_delta,
            mock_llm=not args.live_llm,
        )
    )


if __name__ == "__main__":
    main()
