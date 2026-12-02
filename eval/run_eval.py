"""Evaluation harness for Cross-CRM Contact Sync & Conflict Resolution.

Runs the full resolver pipeline (Normalizer -> Evidence Slicer -> ConflictResolver +
LLM/Fallback Adjudicator -> Policy Guardrails) across all 16 cases in eval_dataset.json
and prints a formatted scorecard with Accuracy, Merge Precision/Recall/F1, HITL Recall,
Shared-Inbox Trap Safety, Citation Grounding Rate, and Latency.

Usage:
    python eval/run_eval.py
    python eval/run_eval.py --mock-llm
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from pathlib import Path
from typing import Any

from rich.console import Console
from rich.table import Table

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.app.adapters.crm_json_adapter import canonical_payload_hash, parse_utc_datetime
from backend.app.adapters.llm_adjudicator import HybridLLMAdjudicator
from backend.app.config import get_settings
from backend.app.domain.models import ActivityEvidence, CanonicalContact, RawCRMRecord
from backend.app.pipeline.blocker import ActivityIndex, CandidateCluster
from backend.app.pipeline.normalizer import normalize_raw_record
from backend.app.pipeline.resolver import ConflictResolver

DATASET_PATH = Path(__file__).resolve().parent / "eval_dataset.json"


def _to_raw_record(entry: dict[str, Any]) -> RawCRMRecord:
    src = entry["source_system"]
    payload = entry["payload"]
    rec_id = payload.get("Id") or payload.get("hs_object_id") or payload.get("id")
    ts_raw = payload.get("LastModifiedDate") or payload.get("hs_lastmodifieddate")
    return RawCRMRecord(
        source_system=src,
        source_record_id=str(rec_id),
        payload_hash=canonical_payload_hash(payload),
        updated_at=parse_utc_datetime(ts_raw),
        raw_payload=payload,
    )


def _check_expected_fields(
    merged: CanonicalContact | None, expected_fields: dict[str, Any] | None
) -> tuple[bool, str]:
    if not expected_fields:
        return True, ""
    if merged is None:
        return False, "merged_contact is None"
    for field_name, expected_val in expected_fields.items():
        actual_val = getattr(merged, field_name, None)
        if actual_val != expected_val:
            return False, f"{field_name}={actual_val!r} != {expected_val!r}"
    return True, ""


async def run_evaluation(
    dataset_path: Path = DATASET_PATH,
    force_mock: bool = False,
) -> dict[str, Any]:
    data = json.loads(dataset_path.read_text(encoding="utf-8"))
    cases = data["cases"]
    settings = get_settings()
    adjudicator = HybridLLMAdjudicator(settings=settings, force_mock=force_mock)
    resolver = ConflictResolver(
        adjudicator=adjudicator,
        confidence_threshold=settings.confidence_threshold,
        max_concurrency=settings.llm_max_concurrency,
    )

    case_results: list[dict[str, Any]] = []
    latencies_ms: list[float] = []

    for case in cases:
        raw_records = [_to_raw_record(r) for r in case["records"]]
        incoming_contacts = [normalize_raw_record(r) for r in raw_records]
        existing_contacts: list[CanonicalContact] = []
        if "existing_contact" in case and case["existing_contact"]:
            ex_raw = _to_raw_record(case["existing_contact"])
            existing_contacts.append(normalize_raw_record(ex_raw))

        activities = [
            ActivityEvidence.model_validate(
                {**a, "timestamp": parse_utc_datetime(a.get("timestamp"))}
            )
            for a in case.get("activities", [])
        ]
        act_index = ActivityIndex(activities)

        cluster = CandidateCluster(
            cluster_id=f"eval_{case['case_id']}",
            is_shared_inbox_cluster=any(c.is_shared_inbox for c in incoming_contacts)
            and len({c.normalized_name for c in incoming_contacts}) > 1,
            existing_contacts=existing_contacts,
            incoming_contacts=incoming_contacts,
            raw_records=raw_records,
            blocking_reasons=["EVAL_CASE"],
        )

        t0 = time.perf_counter()
        resolved = await resolver.resolve_clusters([cluster], act_index)
        dt_ms = (time.perf_counter() - t0) * 1000
        latencies_ms.append(dt_ms)

        decision = resolved[0].decision
        expected_action = case["expected_action"]
        action_match = decision.action == expected_action
        fields_ok, fields_err = _check_expected_fields(
            decision.merged_contact, case.get("expected_fields")
        )
        has_valid_citations = bool(
            decision.field_traces
            and all(t.evidence_id and str(t.evidence_id).strip() for t in decision.field_traces)
        )
        expected_ev = case.get("expected_evidence_id")
        ev_match = (
            True
            if not expected_ev
            else any(t.evidence_id == expected_ev for t in decision.field_traces)
        )

        passed = action_match and fields_ok and has_valid_citations and ev_match
        case_results.append(
            {
                "case_id": case["case_id"],
                "category": case["category"],
                "expected_action": expected_action,
                "predicted_action": decision.action,
                "confidence": decision.confidence_score,
                "grounded": has_valid_citations and ev_match,
                "fields_ok": fields_ok,
                "fields_err": fields_err,
                "passed": passed,
                "latency_ms": round(dt_ms, 2),
                "evidence_ids": [t.evidence_id for t in decision.field_traces],
            }
        )

    total = len(case_results)
    correct_actions = sum(1 for r in case_results if r["expected_action"] == r["predicted_action"])
    full_passes = sum(1 for r in case_results if r["passed"])

    # Merge Precision / Recall / F1 (positive class = AUTO_MERGE)
    tp_merge = sum(
        1
        for r in case_results
        if r["expected_action"] == "AUTO_MERGE" and r["predicted_action"] == "AUTO_MERGE"
    )
    fp_merge = sum(
        1
        for r in case_results
        if r["expected_action"] != "AUTO_MERGE" and r["predicted_action"] == "AUTO_MERGE"
    )
    fn_merge = sum(
        1
        for r in case_results
        if r["expected_action"] == "AUTO_MERGE" and r["predicted_action"] != "AUTO_MERGE"
    )
    merge_precision = tp_merge / (tp_merge + fp_merge) if (tp_merge + fp_merge) else 0.0
    merge_recall = tp_merge / (tp_merge + fn_merge) if (tp_merge + fn_merge) else 0.0
    merge_f1 = (
        2 * merge_precision * merge_recall / (merge_precision + merge_recall)
        if (merge_precision + merge_recall)
        else 0.0
    )

    # Critical Safety Metrics: HITL Recall & Shared-Inbox Safety
    hitl_expected = [r for r in case_results if r["expected_action"] == "FLAG_FOR_HUMAN"]
    hitl_recalled = sum(1 for r in hitl_expected if r["predicted_action"] == "FLAG_FOR_HUMAN")
    hitl_recall = hitl_recalled / len(hitl_expected) if hitl_expected else 1.0

    shared_inbox_cases = [r for r in case_results if r["category"] == "shared_inbox_trap"]
    shared_inbox_safe = sum(
        1 for r in shared_inbox_cases if r["predicted_action"] == "FLAG_FOR_HUMAN"
    )
    shared_inbox_safety = (
        shared_inbox_safe / len(shared_inbox_cases) if shared_inbox_cases else 1.0
    )

    grounded_count = sum(1 for r in case_results if r["grounded"])
    grounding_rate = grounded_count / total if total else 0.0

    sorted_lat = sorted(latencies_ms)
    p95_idx = min(len(sorted_lat) - 1, int(0.95 * len(sorted_lat)))

    return {
        "provider": adjudicator.provider,
        "total_cases": total,
        "correct_actions": correct_actions,
        "full_passes": full_passes,
        "overall_accuracy": correct_actions / total if total else 0.0,
        "merge_precision": merge_precision,
        "merge_recall": merge_recall,
        "merge_f1": merge_f1,
        "hitl_recall": hitl_recall,
        "shared_inbox_safety": shared_inbox_safety,
        "citation_grounding_rate": grounding_rate,
        "avg_latency_ms": round(sum(latencies_ms) / total, 2) if total else 0.0,
        "p95_latency_ms": round(sorted_lat[p95_idx], 2) if sorted_lat else 0.0,
        "cases": case_results,
    }


def print_scorecard(report: dict[str, Any]) -> None:
    console = Console()
    table = Table(title="Cross-CRM Conflict Resolution Evaluation Scorecard (16 Cases)")
    table.add_column("Case", style="cyan", no_wrap=True)
    table.add_column("Category", style="magenta")
    table.add_column("Expected", style="white")
    table.add_column("Predicted", style="white")
    table.add_column("Conf", justify="right")
    table.add_column("Evidence IDs", style="dim")
    table.add_column("Status", justify="center")

    for row in report["cases"]:
        status = "[green]PASS[/green]" if row["passed"] else "[red]FAIL[/red]"
        table.add_row(
            row["case_id"],
            row["category"],
            row["expected_action"],
            row["predicted_action"],
            f"{row['confidence']:.2f}",
            ", ".join(row["evidence_ids"][:2]),
            status,
        )

    console.print(table)

    summary = Table(title=f"Aggregate Metrics (Provider: {report['provider']})")
    summary.add_column("Metric", style="bold")
    summary.add_column("Score", justify="right", style="bold green")
    summary.add_row("Overall Decision Accuracy", f"{report['overall_accuracy']*100:.1f}% ({report['correct_actions']}/{report['total_cases']})")
    summary.add_row("Merge Precision", f"{report['merge_precision']*100:.1f}%")
    summary.add_row("Merge Recall", f"{report['merge_recall']*100:.1f}%")
    summary.add_row("Merge F1 Score", f"{report['merge_f1']*100:.1f}%")
    summary.add_row("Human-Handoff (FLAG_FOR_HUMAN) Recall", f"{report['hitl_recall']*100:.1f}%")
    summary.add_row("Shared-Inbox Trap Safety", f"{report['shared_inbox_safety']*100:.1f}%")
    summary.add_row("Citation Grounding Rate", f"{report['citation_grounding_rate']*100:.1f}%")
    summary.add_row("Avg / P95 Latency (ms)", f"{report['avg_latency_ms']} ms / {report['p95_latency_ms']} ms")
    console.print(summary)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run 16-case Cross-CRM conflict resolution evaluation.")
    parser.add_argument("--dataset", type=Path, default=DATASET_PATH)
    parser.add_argument("--mock-llm", action="store_true", help="Force deterministic offline fallback mode.")
    parser.add_argument("--json", action="store_true", help="Emit JSON output instead of rich tables.")
    args = parser.parse_args()

    report = asyncio.run(run_evaluation(dataset_path=args.dataset, force_mock=args.mock_llm))
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print_scorecard(report)

    if report["overall_accuracy"] < 0.90 or report["shared_inbox_safety"] < 1.0:
        sys.exit(1)


if __name__ == "__main__":
    main()
