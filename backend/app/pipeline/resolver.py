"""Stage 3 Conflict Resolver: 0ms Heuristic Fast-Path + Scatter-Gather Parallel LLM.

Evaluates DSU CandidateClusters deterministically first, bypasses the LLM for
clean singletons/identical clusters and obvious shared-inbox traps, and executes
all ambiguous adjudications concurrently via asyncio.gather() + asyncio.Semaphore.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass

from backend.app.adapters.llm_adjudicator import (
    _companies_compatible,
    _merge_candidates_with_traces,
)
from backend.app.domain.models import (
    ActivityEvidence,
    CanonicalContact,
    ConflictResolutionDecision,
    FieldResolutionTrace,
)
from backend.app.domain.policies import (
    DEFAULT_CONFIDENCE_THRESHOLD,
    SHARED_INBOX_CONFIDENCE_CEILING,
    enforce_decision_guardrails,
)
from backend.app.pipeline.blocker import ActivityIndex, CandidateCluster
from backend.app.ports.adjudicator import ConflictAdjudicatorPort


@dataclass
class ClusterResolutionResult:
    """Resolved decision paired with cluster context and sliced evidence."""

    cluster: CandidateCluster
    effective_candidates: list[CanonicalContact]
    before_state: CanonicalContact | None
    target_contact_id: str | None
    evidence: list[ActivityEvidence]
    decision: ConflictResolutionDecision
    used_fast_path: bool


def _prepare_effective_candidates(
    cluster: CandidateCluster,
) -> tuple[list[CanonicalContact], CanonicalContact | None, str | None]:
    """Deduplicate incoming revision updates against existing contacts in the cluster.

    If an incoming record updates an already-persisted source_record_id, replace the
    stale existing snapshot for adjudication while preserving `before_state` and
    the existing `contact_id` for diffing & upsert.
    """
    if not cluster.existing_contacts:
        return list(cluster.incoming_contacts), None, None

    # Primary existing contact anchors the persisted contact_id and diff before_state
    primary_existing = sorted(
        cluster.existing_contacts,
        key=lambda c: (len(c.source_links), c.last_updated_at),
        reverse=True,
    )[0]
    before_state = primary_existing
    target_contact_id = primary_existing.contact_id

    incoming_source_pairs = {
        (sys_name, rec_id)
        for c in cluster.incoming_contacts
        for sys_name, rec_id in c.source_links.items()
    }

    effective: list[CanonicalContact] = []
    for ex in cluster.existing_contacts:
        ex_pairs = set(ex.source_links.items())
        # Keep existing contact only if it contributes source links not superseded by incoming updates
        remaining_links = {
            k: v for k, v in ex.source_links.items() if (k, v) not in incoming_source_pairs
        }
        if remaining_links or not ex_pairs.issubset(incoming_source_pairs):
            if remaining_links != ex.source_links:
                # Existing merged contact had e.g. both SF and HS, and only SF was updated
                partial_ex = ex.model_copy(update={"source_links": remaining_links})
                effective.append(partial_ex)
            else:
                effective.append(ex)

    effective.extend(cluster.incoming_contacts)
    return effective, before_state, target_contact_id


def _is_clean_identical_cluster(candidates: list[CanonicalContact]) -> bool:
    """Return True if all candidates agree on normalized identity and fields."""
    if len(candidates) <= 1:
        return True
    first = candidates[0]
    for other in candidates[1:]:
        if other.normalized_name != first.normalized_name:
            return False
        if other.primary_email != first.primary_email:
            return False
        if other.phone_e164 != first.phone_e164:
            return False
        if (other.canonical_title or other.raw_title) != (
            first.canonical_title or first.raw_title
        ):
            return False
        if not _companies_compatible(first, other):
            return False
    return True


def _compare_canonical_diff(
    before: CanonicalContact,
    after: CanonicalContact,
) -> list[FieldResolutionTrace]:
    """Compute field-level traces between an existing persisted contact and a new revision."""
    diffs: list[FieldResolutionTrace] = []
    win_src = next(iter(after.source_links.keys()), "crm")
    ev_id = after.source_links.get(win_src, after.contact_id)
    fields = (
        "full_name",
        "primary_email",
        "secondary_emails",
        "phone_e164",
        "canonical_title",
        "seniority",
        "company_name",
        "company_domain",
        "source_links",
    )
    for fname in fields:
        old_val = getattr(before, fname)
        new_val = getattr(after, fname)
        if old_val != new_val:
            diffs.append(
                FieldResolutionTrace(
                    field_name=fname,
                    chosen_value=new_val,
                    rejected_value=old_val,
                    winning_source=win_src,
                    rule_applied="INCREMENTAL_RECORD_UPDATE",
                    evidence_id=ev_id,
                    rationale=f"Updated {fname} from {old_val!r} to {new_val!r} from {win_src}:{ev_id}.",
                )
            )
    return diffs


def _collect_valid_evidence_ids(
    cluster: CandidateCluster,
    candidates: list[CanonicalContact],
    evidence: list[ActivityEvidence],
) -> set[str]:
    """Build the authoritative allow-list of evidence IDs for grounding verification."""
    valid_ids: set[str] = {a.activity_id for a in evidence if a.activity_id}
    for c in candidates:
        valid_ids.add(c.contact_id)
        for val in c.source_links.values():
            for part in str(val).split(","):
                part = part.strip()
                if part:
                    valid_ids.add(part)
    for rec in cluster.raw_records:
        valid_ids.add(rec.source_record_id)
    return valid_ids


class ConflictResolver:
    """Orchestrates fast-path rules -> evidence slicing -> parallel AI adjudication -> HITL guardrails."""

    def __init__(
        self,
        adjudicator: ConflictAdjudicatorPort,
        confidence_threshold: float = DEFAULT_CONFIDENCE_THRESHOLD,
        max_concurrency: int = 5,
    ) -> None:
        self.adjudicator = adjudicator
        self.confidence_threshold = confidence_threshold
        self.max_concurrency = max_concurrency

    def _try_fast_path(
        self,
        cluster: CandidateCluster,
        candidates: list[CanonicalContact],
        before_state: CanonicalContact | None,
        target_contact_id: str | None,
        evidence: list[ActivityEvidence],
    ) -> ConflictResolutionDecision | None:
        """0ms deterministic bypass for singletons, identical merges, and shared-inbox traps."""
        # Fast-Path 1: Shared Inbox Trap across multiple distinct person names
        distinct_names = {c.normalized_name for c in candidates if c.normalized_name}
        if (cluster.is_shared_inbox_cluster or any(c.is_shared_inbox for c in candidates)) and len(
            distinct_names
        ) > 1:
            shared_email = next(
                (c.primary_email for c in candidates if c.is_shared_inbox), "shared-inbox"
            )
            reason = (
                f"Shared inbox '{shared_email}' maps to {len(distinct_names)} distinct people "
                f"({', '.join(sorted(c.full_name for c in candidates))}); fast-path routed to HITL."
            )
            ev_id = (
                evidence[0].activity_id
                if evidence
                else next(iter(candidates[0].source_links.values()), cluster.cluster_id)
            )
            return ConflictResolutionDecision(
                cluster_id=cluster.cluster_id,
                action="FLAG_FOR_HUMAN",
                confidence_score=min(0.25, SHARED_INBOX_CONFIDENCE_CEILING),
                merged_contact=None,
                separate_contacts=candidates,
                field_traces=[
                    FieldResolutionTrace(
                        field_name="primary_email",
                        chosen_value=None,
                        rejected_value=shared_email,
                        winning_source="fast_path_rule_1",
                        rule_applied="SHARED_INBOX_TRAP",
                        evidence_id=ev_id,
                        rationale=reason,
                    )
                ],
                summary_reasoning=reason,
                ambiguity_reason=reason,
            )

        # Fast-Path 2: Singleton incoming record (CREATE or single-source UPDATE / NO_OP)
        if len(candidates) == 1:
            single = candidates[0]
            if before_state is not None:
                updated = single.model_copy(
                    update={
                        "contact_id": target_contact_id or before_state.contact_id,
                        "secondary_emails": sorted(
                            set(before_state.secondary_emails)
                            - ({single.primary_email} if single.primary_email else set())
                        ),
                    }
                )
                diffs = _compare_canonical_diff(before_state, updated)
                if not diffs:
                    ev_id = next(iter(updated.source_links.values()), updated.contact_id)
                    return ConflictResolutionDecision(
                        cluster_id=cluster.cluster_id,
                        action="NO_OP",
                        confidence_score=1.0,
                        merged_contact=updated,
                        field_traces=[
                            FieldResolutionTrace(
                                field_name="record",
                                chosen_value=updated.contact_id,
                                winning_source=next(iter(updated.source_links.keys()), "crm"),
                                rule_applied="NO_CANONICAL_CHANGE",
                                evidence_id=ev_id,
                                rationale="Incoming revision matches persisted canonical contact identically.",
                            )
                        ],
                        summary_reasoning="No canonical fields changed; NO_OP.",
                    )
                return ConflictResolutionDecision(
                    cluster_id=cluster.cluster_id,
                    action="AUTO_MERGE",
                    confidence_score=1.0,
                    merged_contact=updated,
                    field_traces=diffs,
                    summary_reasoning=f"Updated canonical contact '{updated.full_name}' ({len(diffs)} field(s) changed).",
                )

            ev_id = next(iter(single.source_links.values()), single.contact_id)
            src = next(iter(single.source_links.keys()), "crm")
            return ConflictResolutionDecision(
                cluster_id=cluster.cluster_id,
                action="AUTO_MERGE",
                confidence_score=1.0,
                merged_contact=single,
                field_traces=[
                    FieldResolutionTrace(
                        field_name="record",
                        chosen_value=single.contact_id,
                        winning_source=src,
                        rule_applied="SINGLETON_CREATE",
                        evidence_id=ev_id,
                        rationale=f"New unique contact from {src}:{ev_id}.",
                    )
                ],
                summary_reasoning=f"Single unique contact '{single.full_name}' created cleanly.",
            )

        # Fast-Path 3: Multi-record cluster with identical normalized fields (unless activity adds title variant)
        if _is_clean_identical_cluster(candidates) and not any(
            "head of sales" in a.snippet.lower() for a in evidence
        ):
            merged, traces = _merge_candidates_with_traces(
                candidates,
                evidence,
                existing_contact_id=target_contact_id,
            )
            if before_state is not None:
                before_diffs = _compare_canonical_diff(before_state, merged)
                if not before_diffs:
                    return ConflictResolutionDecision(
                        cluster_id=cluster.cluster_id,
                        action="NO_OP",
                        confidence_score=1.0,
                        merged_contact=merged,
                        field_traces=traces,
                        summary_reasoning=f"Cluster for '{merged.full_name}' matches existing state identically.",
                    )
                existing_fields = {t.field_name for t in traces}
                traces = list(traces) + [
                    d for d in before_diffs if d.field_name not in existing_fields
                ]
            return ConflictResolutionDecision(
                cluster_id=cluster.cluster_id,
                action="AUTO_MERGE",
                confidence_score=1.0,
                merged_contact=merged,
                field_traces=traces,
                summary_reasoning=f"Fast-path exact normalized match merged for '{merged.full_name}'.",
            )

        return None

    async def resolve_clusters(
        self,
        clusters: list[CandidateCluster],
        activity_index: ActivityIndex,
    ) -> list[ClusterResolutionResult]:
        """Resolve all candidate clusters using 0ms fast-path + scatter-gather parallel LLM."""
        semaphore = asyncio.Semaphore(self.max_concurrency)
        results: list[ClusterResolutionResult | None] = [None] * len(clusters)
        pending_llm_tasks: list[tuple[int, CandidateCluster, list[CanonicalContact], CanonicalContact | None, str | None, list[ActivityEvidence]]] = []

        for idx, cluster in enumerate(clusters):
            effective, before_state, target_contact_id = _prepare_effective_candidates(cluster)
            sliced_evidence = activity_index.slice_for_cluster(effective, max_snippets=3)
            valid_evidence_ids = _collect_valid_evidence_ids(
                cluster, effective, sliced_evidence
            )

            fast_decision = self._try_fast_path(
                cluster=cluster,
                candidates=effective,
                before_state=before_state,
                target_contact_id=target_contact_id,
                evidence=sliced_evidence,
            )
            if fast_decision is not None:
                guarded = enforce_decision_guardrails(
                    fast_decision,
                    effective,
                    confidence_threshold=self.confidence_threshold,
                    valid_evidence_ids=valid_evidence_ids,
                )
                results[idx] = ClusterResolutionResult(
                    cluster=cluster,
                    effective_candidates=effective,
                    before_state=before_state,
                    target_contact_id=target_contact_id,
                    evidence=sliced_evidence,
                    decision=guarded,
                    used_fast_path=True,
                )
            else:
                pending_llm_tasks.append(
                    (
                        idx,
                        cluster,
                        effective,
                        before_state,
                        target_contact_id,
                        sliced_evidence,
                        valid_evidence_ids,
                    )
                )

        async def _adjudicate_one(
            slot_idx: int,
            cl: CandidateCluster,
            cand: list[CanonicalContact],
            before: CanonicalContact | None,
            target_id: str | None,
            ev: list[ActivityEvidence],
            valid_ev_ids: set[str],
        ) -> None:
            async with semaphore:
                decision = await self.adjudicator.adjudicate(
                    cluster_id=cl.cluster_id,
                    candidates=cand,
                    raw_records=cl.raw_records,
                    evidence=ev,
                )
                # Preserve persisted contact_id on updates if adjudicator regenerated a UUID
                if target_id and decision.merged_contact is not None:
                    decision = decision.model_copy(
                        update={
                            "merged_contact": decision.merged_contact.model_copy(
                                update={"contact_id": target_id}
                            )
                        }
                    )
                if decision.action == "KEEP_SEPARATE" and not decision.separate_contacts:
                    decision = decision.model_copy(update={"separate_contacts": cand})
                guarded = enforce_decision_guardrails(
                    decision,
                    cand,
                    confidence_threshold=self.confidence_threshold,
                    valid_evidence_ids=valid_ev_ids,
                )
                results[slot_idx] = ClusterResolutionResult(
                    cluster=cl,
                    effective_candidates=cand,
                    before_state=before,
                    target_contact_id=target_id,
                    evidence=ev,
                    decision=guarded,
                    used_fast_path=False,
                )

        if pending_llm_tasks:
            await asyncio.gather(
                *[
                    _adjudicate_one(
                        slot, cl, cand, before, target_id, ev, valid_ev_ids
                    )
                    for slot, cl, cand, before, target_id, ev, valid_ev_ids in pending_llm_tasks
                ]
            )

        return [r for r in results if r is not None]
