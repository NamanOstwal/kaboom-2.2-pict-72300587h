"""Explicit conflict-resolution policy rules, thresholds, and deterministic safety guardrails.

Keeping all thresholds and policy rules isolated here allows instant live updates
to matching tolerances, shared-inbox prefixes, title canonicalization, and confidence gates.
"""

from __future__ import annotations

import re
from typing import Literal

from backend.app.domain.models import (
    CanonicalContact,
    ConflictResolutionDecision,
    FieldResolutionTrace,
)

SeniorityLevel = Literal["IC", "Manager", "Director", "VP", "C-Level", "Unknown"]

# Confidence & Blocking Thresholds
DEFAULT_CONFIDENCE_THRESHOLD: float = 0.85
SHARED_INBOX_CONFIDENCE_CEILING: float = 0.40
NAME_FUZZY_THRESHOLD: int = 85
COMPANY_FUZZY_THRESHOLD: int = 85

# Rule 1: Shared / Role-Based Inbox Guard
SHARED_INBOX_PATTERN = re.compile(
    r"^(sales|info|support|contact|admin|hello|team|billing|enquiries|office)@",
    re.IGNORECASE,
)

# Common nickname mappings for fast deterministic equivalence checks
NICKNAME_CANONICAL_MAP: dict[str, str] = {
    "bob": "robert",
    "rob": "robert",
    "bobby": "robert",
    "bill": "william",
    "will": "william",
    "billy": "william",
    "mike": "michael",
    "dave": "david",
    "dan": "daniel",
    "danny": "daniel",
    "jim": "james",
    "jimmy": "james",
    "joe": "joseph",
    "kate": "katherine",
    "katie": "katherine",
    "kat": "katherine",
    "alex": "alexander",
    "sam": "samuel",
    "liz": "elizabeth",
    "beth": "elizabeth",
    "tom": "thomas",
    "chris": "christopher",
    "nick": "nicholas",
    "steve": "steven",
    "tony": "anthony",
    "matt": "matthew",
    "pat": "patrick",
    "jen": "jennifer",
    "jenny": "jennifer",
}

# Canonical Title & Seniority Mapping Table
TITLE_CANONICAL_RULES: list[tuple[re.Pattern[str], str, SeniorityLevel]] = [
    (re.compile(r"^(chief revenue officer|cro)$", re.I), "Chief Revenue Officer", "C-Level"),
    (re.compile(r"^(chief executive officer|ceo)$", re.I), "Chief Executive Officer", "C-Level"),
    (re.compile(r"^(chief technology officer|cto)$", re.I), "Chief Technology Officer", "C-Level"),
    (re.compile(r"^(chief financial officer|cfo)$", re.I), "Chief Financial Officer", "C-Level"),
    (re.compile(r"^(chief operating officer|coo)$", re.I), "Chief Operating Officer", "C-Level"),
    (re.compile(r"^(chief information officer|cio)$", re.I), "Chief Information Officer", "C-Level"),
    (
        re.compile(r"^(vp(\s+of)?\s+sales|vice president[,\s]+(of\s+)?sales|head of sales)$", re.I),
        "Vice President of Sales",
        "VP",
    ),
    (
        re.compile(
            r"^(vp(\s+of)?\s+operations|vice president[,\s]+(of\s+)?operations|vp ops)$", re.I
        ),
        "Vice President of Operations",
        "VP",
    ),
    (
        re.compile(
            r"^(vp(\s+of)?\s+engineering|vice president[,\s]+(of\s+)?engineering)$", re.I
        ),
        "Vice President of Engineering",
        "VP",
    ),
    (
        re.compile(r"^(vp(\s+of)?\s+finance|vice president[,\s]+(of\s+)?finance)$", re.I),
        "Vice President of Finance",
        "VP",
    ),
    (
        re.compile(
            r"^(vp(\s+of)?\s+(it|information technology)|vice president[,\s]+(of\s+)?(it|information technology))$",
            re.I,
        ),
        "Vice President of Information Technology",
        "VP",
    ),
    (
        re.compile(
            r"^(director[,\s]+(of\s+)?(it|information technology)|it director)$", re.I
        ),
        "Director of Information Technology",
        "Director",
    ),
    (
        re.compile(r"^(director[,\s]+(of\s+)?operations|operations director)$", re.I),
        "Director of Operations",
        "Director",
    ),
    (
        re.compile(r"^(director[,\s]+(of\s+)?supply chain|supply chain director)$", re.I),
        "Director of Supply Chain",
        "Director",
    ),
    (
        re.compile(r"^(director[,\s]+(of\s+)?procurement)$", re.I),
        "Director of Procurement",
        "Director",
    ),
    (
        re.compile(r"^(head of engineering|engineering director|director of engineering)$", re.I),
        "Head of Engineering",
        "Director",
    ),
    (
        re.compile(r"^(sr\.?\s*account executive|senior account executive|senior ae)$", re.I),
        "Senior Account Executive",
        "IC",
    ),
    (
        re.compile(r"^(account executive|ae)$", re.I),
        "Account Executive",
        "IC",
    ),
    (
        re.compile(r"^(sr\.?\s*product manager|senior product manager|senior pm)$", re.I),
        "Senior Product Manager",
        "Manager",
    ),
    (
        re.compile(r"^(principal systems architect)$", re.I),
        "Principal Systems Architect",
        "IC",
    ),
    (
        re.compile(r"^(systems architect)$", re.I),
        "Systems Architect",
        "IC",
    ),
    (
        re.compile(r"^(principal cloud architect)$", re.I),
        "Principal Cloud Architect",
        "IC",
    ),
    (
        re.compile(r"^(cloud architect)$", re.I),
        "Cloud Architect",
        "IC",
    ),
]

SENIORITY_RANK: dict[SeniorityLevel, int] = {
    "Unknown": 0,
    "IC": 1,
    "Manager": 2,
    "Director": 3,
    "VP": 4,
    "C-Level": 5,
}


def is_shared_inbox_email(email: str | None) -> bool:
    """Return True if an email matches a shared/role-based inbox prefix."""
    if not email:
        return False
    return bool(SHARED_INBOX_PATTERN.match(email.strip()))


def enforce_decision_guardrails(
    decision: ConflictResolutionDecision,
    candidates: list[CanonicalContact],
    confidence_threshold: float = DEFAULT_CONFIDENCE_THRESHOLD,
    valid_evidence_ids: set[str] | None = None,
) -> ConflictResolutionDecision:
    """Apply deterministic policy guardrails after LLM or heuristic adjudication.

    Enforces:
    - Rule 1: Shared-inbox trap across distinct person names -> FLAG_FOR_HUMAN (<=0.40)
    - Rule 4: Confidence gate (< 0.85) -> FLAG_FOR_HUMAN
    - Grounding check: AUTO_MERGE requires non-empty field_traces citing real evidence_ids
    """
    distinct_names = {c.normalized_name for c in candidates if c.normalized_name}
    has_shared_inbox = any(c.is_shared_inbox for c in candidates)

    # Rule 1: Shared inbox shared by >= 2 distinct people MUST route to HITL
    if has_shared_inbox and len(distinct_names) > 1:
        shared_emails = sorted({c.primary_email for c in candidates if c.primary_email})
        reason = (
            f"Shared inbox address ({', '.join(shared_emails)}) is associated with "
            f"{len(distinct_names)} distinct people ({', '.join(sorted(distinct_names))}). "
            "Auto-merge is prohibited by policy Rule 1."
        )
        traces = list(decision.field_traces) or [
            FieldResolutionTrace(
                field_name="primary_email",
                chosen_value=None,
                rejected_value=shared_emails,
                winning_source="policy_guardrail",
                rule_applied="SHARED_INBOX_TRAP",
                evidence_id=next(iter(candidates[0].source_links.values()), "shared-inbox-guard"),
                rationale=reason,
            )
        ]
        return ConflictResolutionDecision(
            cluster_id=decision.cluster_id,
            action="FLAG_FOR_HUMAN",
            confidence_score=min(decision.confidence_score, SHARED_INBOX_CONFIDENCE_CEILING),
            merged_contact=None,
            separate_contacts=candidates,
            field_traces=traces,
            summary_reasoning=reason,
            ambiguity_reason=reason,
        )

    # Evidence grounding check on AUTO_MERGE (verify non-empty AND non-hallucinated evidence_ids)
    if decision.action == "AUTO_MERGE":
        valid_traces = [
            t
            for t in decision.field_traces
            if t.evidence_id
            and t.evidence_id.strip()
            and (valid_evidence_ids is None or t.evidence_id in valid_evidence_ids)
        ]
        if (
            not valid_traces
            or len(valid_traces) != len(decision.field_traces)
            or decision.merged_contact is None
        ):
            reason = (
                "Adjudicator proposed AUTO_MERGE without verified evidence_id citations "
                "or missing merged_contact; routed to HITL per Evidence-Grounding Mandate."
            )
            return ConflictResolutionDecision(
                cluster_id=decision.cluster_id,
                action="FLAG_FOR_HUMAN",
                confidence_score=min(decision.confidence_score, 0.50),
                merged_contact=None,
                separate_contacts=candidates,
                field_traces=decision.field_traces,
                summary_reasoning=reason,
                ambiguity_reason=reason,
            )

    # Rule 4: Confidence Gate (< 0.85 -> FLAG_FOR_HUMAN)
    if decision.action in ("AUTO_MERGE", "KEEP_SEPARATE") and decision.confidence_score < confidence_threshold:
        reason = decision.ambiguity_reason or (
            f"Confidence score {decision.confidence_score:.2f} is below threshold "
            f"{confidence_threshold:.2f}; routing to human review."
        )
        return ConflictResolutionDecision(
            cluster_id=decision.cluster_id,
            action="FLAG_FOR_HUMAN",
            confidence_score=decision.confidence_score,
            merged_contact=None,
            separate_contacts=candidates,
            field_traces=decision.field_traces,
            summary_reasoning=decision.summary_reasoning,
            ambiguity_reason=reason,
        )

    return decision
