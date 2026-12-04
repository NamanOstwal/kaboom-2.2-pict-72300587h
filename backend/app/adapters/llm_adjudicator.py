"""Evidence-grounded LLM conflict adjudicator with Instructor + deterministic offline fallback.

Supports:
- Google Gemini (`google-genai` via `instructor.from_genai`)
- OpenAI & local Ollama (`openai` AsyncOpenAI via `instructor.from_openai`)
- Deterministic heuristic fallback (`--mock-llm` or missing API keys)
"""

from __future__ import annotations

import asyncio
import json
import logging
import random
import re
from typing import Any, Literal

import instructor
from google import genai
from openai import AsyncOpenAI
from pydantic import BaseModel, Field
from rapidfuzz import fuzz

from backend.app.config import Settings, get_settings
from backend.app.domain.models import (
    ActivityEvidence,
    CanonicalContact,
    ConflictResolutionDecision,
    FieldResolutionTrace,
    RawCRMRecord,
)
from backend.app.domain.policies import (
    COMPANY_FUZZY_THRESHOLD,
    NAME_FUZZY_THRESHOLD,
    SENIORITY_RANK,
    SeniorityLevel,
    is_shared_inbox_email,
)
from backend.app.pipeline.normalizer import (
    canonicalize_title,
    deterministic_contact_id,
    expand_nickname_name,
    extract_name_parts,
    normalize_company_stem,
    normalize_domain,
    normalize_email,
    normalize_person_name,
    normalize_phone_e164,
)
from backend.app.ports.adjudicator import ConflictAdjudicatorPort


class _LLMTraceOutput(BaseModel):
    """Gemini-compatible flat trace schema (avoids bare Any/additionalProperties)."""

    field_name: str
    chosen_value: str | None = None
    rejected_value: str | None = None
    winning_source: str
    rule_applied: str
    evidence_id: str
    rationale: str


class _LLMAdjudicationOutput(BaseModel):
    """Structured Instructor output schema compatible with Gemini Developer API, OpenAI, and Ollama."""

    action: Literal["AUTO_MERGE", "KEEP_SEPARATE", "NO_OP", "FLAG_FOR_HUMAN"]
    confidence_score: float = Field(ge=0.0, le=1.0)
    full_name: str | None = None
    primary_email: str | None = None
    secondary_emails: list[str] = Field(default_factory=list)
    phone_e164: str | None = None
    raw_title: str | None = None
    canonical_title: str | None = None
    seniority: SeniorityLevel = "Unknown"
    company_name: str | None = None
    company_domain: str | None = None
    field_traces: list[_LLMTraceOutput] = Field(min_length=1)
    summary_reasoning: str
    ambiguity_reason: str | None = None

logger = logging.getLogger(__name__)

TRANSITION_KEYWORDS = (
    "joined",
    "recently moved",
    "new role",
    "new company",
    "left ",
    "formerly",
    "previous",
    "new contact email",
    "new email",
    "wrapping up my",
    "transition",
)


def _companies_compatible(a: CanonicalContact, b: CanonicalContact) -> bool:
    if a.company_domain and b.company_domain:
        if a.company_domain == b.company_domain:
            return True
        # Different explicit corporate domains (unless one is missing)
        if a.company_name and b.company_name:
            if fuzz.WRatio(a.company_name.lower(), b.company_name.lower()) >= COMPANY_FUZZY_THRESHOLD:
                return True
        return False
    if a.company_name and b.company_name:
        return fuzz.WRatio(a.company_name.lower(), b.company_name.lower()) >= COMPANY_FUZZY_THRESHOLD
    return True


def _find_transition_evidence(
    candidates: list[CanonicalContact],
    evidence: list[ActivityEvidence],
) -> ActivityEvidence | None:
    """Locate an ActivityEvidence item proving a company transition across candidates."""
    companies = {
        c.company_name.lower() for c in candidates if c.company_name
    }
    stems = {
        normalize_company_stem(c.company_name) for c in candidates if c.company_name
    }
    emails = {
        e for c in candidates for e in [c.primary_email, *c.secondary_emails] if e
    }
    for act in sorted(evidence, key=lambda x: x.timestamp, reverse=True):
        text = " ".join(filter(None, [act.subject, act.snippet, act.account_name])).lower()
        participant_blob = " ".join(act.participants).lower()
        combined = f"{text} {participant_blob}"
        company_hits = sum(1 for s in stems if s and s in combined) + (
            0 if len(stems) > 1 else sum(1 for comp in companies if comp in combined)
        )
        email_hits = sum(1 for em in emails if em in combined)
        has_transition_kw = any(kw in text for kw in TRANSITION_KEYWORDS)
        if (company_hits >= 2 or email_hits >= 2) and (has_transition_kw or email_hits >= 2):
            return act
    return None


def _pick_primary_source_label(contact: CanonicalContact) -> tuple[str, str]:
    if not contact.source_links:
        return "unknown", contact.contact_id
    src = next(iter(contact.source_links.keys()))
    return src, contact.source_links[src]


def _pick_preferred_name(
    ordered: list[CanonicalContact],
    evidence: list[ActivityEvidence],
) -> tuple[str, str, str, str]:
    """Choose best full_name, preferring formal non-nickname, evidence-confirmed, complete spellings."""
    evidence_blob = " ".join(
        f"{a.snippet} {' '.join(a.participants)}" for a in evidence
    ).lower()

    def name_quality(c: CanonicalContact) -> tuple[int, int, int, int, Any]:
        first, _, _ = extract_name_parts(c.normalized_name)
        is_formal = 1 if expand_nickname_name(c.normalized_name) == c.normalized_name else 0
        is_full_first = 1 if len(first) > 2 else 0
        in_evidence = 1 if c.full_name.lower() in evidence_blob else 0
        return (is_formal, is_full_first, in_evidence, len(c.full_name), c.last_updated_at)

    winner = max(ordered, key=name_quality)
    src, eid = _pick_primary_source_label(winner)
    matching_act = next(
        (
            a.activity_id
            for a in evidence
            if winner.full_name.lower() in f"{a.snippet} {' '.join(a.participants)}".lower()
        ),
        None,
    )
    if matching_act:
        return winner.full_name, src, matching_act, "EVIDENCE_CONFIRMED_SPELLING"
    return winner.full_name, src, eid, "MORE_COMPLETE_NAME"


def _merge_candidates_with_traces(
    candidates: list[CanonicalContact],
    evidence: list[ActivityEvidence],
    existing_contact_id: str | None = None,
    transition_act: ActivityEvidence | None = None,
) -> tuple[CanonicalContact, list[FieldResolutionTrace]]:
    """Deterministically merge compatible candidate contacts and record field-level traces."""
    ordered = sorted(candidates, key=lambda c: c.last_updated_at, reverse=True)
    newest = ordered[0]
    traces: list[FieldResolutionTrace] = []

    merged_links: dict[str, str] = {}
    for c in reversed(ordered):
        for sys_name, rec_id in c.source_links.items():
            merged_links[sys_name] = rec_id

    target_id = existing_contact_id or deterministic_contact_id(merged_links)

    # 1. Name resolution
    chosen_name, name_src, name_ev, name_rule = _pick_preferred_name(ordered, evidence)
    distinct_names = list(dict.fromkeys(c.full_name for c in ordered))
    if len(distinct_names) > 1:
        rejected_names = [n for n in distinct_names if n != chosen_name]
        traces.append(
            FieldResolutionTrace(
                field_name="full_name",
                chosen_value=chosen_name,
                rejected_value=rejected_names[0] if len(rejected_names) == 1 else rejected_names,
                winning_source=name_src,
                rule_applied=name_rule,
                evidence_id=name_ev,
                rationale=f"Selected '{chosen_name}' over variant(s) {rejected_names} based on {name_rule}.",
            )
        )

    # 2. Company & Domain resolution
    company_candidates = [c for c in ordered if c.company_name]
    chosen_company_rec = company_candidates[0] if company_candidates else newest
    chosen_company = chosen_company_rec.company_name
    chosen_domain = chosen_company_rec.company_domain or next(
        (c.company_domain for c in ordered if c.company_domain), None
    )
    distinct_companies = list(dict.fromkeys(c.company_name for c in ordered if c.company_name))
    if len(distinct_companies) > 1:
        rejected_companies = [comp for comp in distinct_companies if comp != chosen_company]
        win_src, win_rec_id = _pick_primary_source_label(chosen_company_rec)
        ev_id = transition_act.activity_id if transition_act else win_rec_id
        rule = "ACTIVITY_TRANSITION_OVERRIDE" if transition_act else "RECENCY_WINS"
        traces.append(
            FieldResolutionTrace(
                field_name="company_name",
                chosen_value=chosen_company,
                rejected_value=rejected_companies[0] if len(rejected_companies) == 1 else rejected_companies,
                winning_source=win_src,
                rule_applied=rule,
                evidence_id=ev_id,
                rationale=(
                    f"Updated company from {rejected_companies} to '{chosen_company}' "
                    + (
                        f"grounded by {transition_act.type} '{transition_act.activity_id}'."
                        if transition_act
                        else f"using most recent timestamp {chosen_company_rec.last_updated_at.isoformat()}."
                    )
                ),
            )
        )

    # 3. Email resolution (newest non-null corporate email primary, others secondary)
    email_candidates = [c for c in ordered if c.primary_email]
    primary_email = email_candidates[0].primary_email if email_candidates else None
    all_emails: list[str] = []
    for c in ordered:
        for em in [c.primary_email, *c.secondary_emails]:
            if em and em not in all_emails:
                all_emails.append(em)
    secondary_emails = [em for em in all_emails if em != primary_email]
    if len(all_emails) > 1 and email_candidates:
        win_src, win_rec_id = _pick_primary_source_label(email_candidates[0])
        ev_id = transition_act.activity_id if transition_act else win_rec_id
        traces.append(
            FieldResolutionTrace(
                field_name="primary_email",
                chosen_value=primary_email,
                rejected_value=secondary_emails,
                winning_source=win_src,
                rule_applied="ACTIVITY_TRANSITION_OVERRIDE" if transition_act else "RECENCY_WINS",
                evidence_id=ev_id,
                rationale=(
                    f"Set '{primary_email}' as primary_email and preserved {secondary_emails} in secondary_emails."
                ),
            )
        )

    # 4. Phone resolution (prefer newest non-null E.164 phone)
    phone_candidates = [c for c in ordered if c.phone_e164]
    chosen_phone = phone_candidates[0].phone_e164 if phone_candidates else None
    distinct_phones = list(dict.fromkeys(c.phone_e164 for c in ordered if c.phone_e164))
    if len(distinct_phones) > 1 and phone_candidates:
        win_src, win_rec_id = _pick_primary_source_label(phone_candidates[0])
        traces.append(
            FieldResolutionTrace(
                field_name="phone_e164",
                chosen_value=chosen_phone,
                rejected_value=[p for p in distinct_phones if p != chosen_phone],
                winning_source=win_src,
                rule_applied="RECENCY_WINS",
                evidence_id=win_rec_id,
                rationale=f"Selected latest E.164 phone '{chosen_phone}'.",
            )
        )

    # 5. Title & Seniority resolution (Rule 3: canonicalize, prefer fuller formal title, cite activities)
    title_candidates = [c for c in ordered if c.canonical_title or c.raw_title]
    chosen_raw_title: str | None = None
    chosen_canonical_title: str | None = None
    chosen_seniority = "Unknown"
    if title_candidates:
        # If same canonical title, pick longest/most formal raw title; if different, pick newest
        distinct_canon = {c.canonical_title for c in title_candidates if c.canonical_title}
        if len(distinct_canon) == 1:
            title_winner = max(
                title_candidates,
                key=lambda c: (len(c.raw_title or ""), c.last_updated_at),
            )
            rule = "MORE_SPECIFIC_TITLE"
        else:
            title_winner = title_candidates[0]
            rule = "RECENCY_WINS"

        chosen_raw_title = title_winner.raw_title
        chosen_canonical_title = title_winner.canonical_title or title_winner.raw_title
        chosen_seniority = title_winner.seniority

        raw_variants = list(dict.fromkeys(c.raw_title for c in title_candidates if c.raw_title))
        # Also note any informal title variant mentioned in activity snippets (e.g., "Head of Sales")
        supporting_act = None
        for act in evidence:
            if any(
                kw in act.snippet.lower()
                for kw in ("head of", "vice president", "vp ", "title", "director")
            ):
                supporting_act = act
                break
        if len(raw_variants) > 1 or supporting_act is not None:
            win_src, win_rec_id = _pick_primary_source_label(title_winner)
            ev_id = supporting_act.activity_id if supporting_act else win_rec_id
            rejected_titles = [t for t in raw_variants if t != chosen_raw_title]
            traces.append(
                FieldResolutionTrace(
                    field_name="canonical_title",
                    chosen_value=chosen_canonical_title,
                    rejected_value=rejected_titles or raw_variants,
                    winning_source=win_src,
                    rule_applied=rule,
                    evidence_id=ev_id,
                    rationale=(
                        f"Canonicalized title to '{chosen_canonical_title}' ({chosen_seniority}) "
                        f"from variants {raw_variants}"
                        + (
                            f"; corroborated by {supporting_act.type} '{supporting_act.activity_id}'."
                            if supporting_act
                            else "."
                        )
                    ),
                )
            )

    # Guarantee at least one grounded merge trace even when fields normalized identically
    if not traces:
        win_src, win_rec_id = _pick_primary_source_label(newest)
        traces.append(
            FieldResolutionTrace(
                field_name="cluster_merge",
                chosen_value=merged_links,
                rejected_value=None,
                winning_source=win_src,
                rule_applied="CANONICAL_EQUIVALENCE",
                evidence_id=evidence[0].activity_id if evidence else win_rec_id,
                rationale="All normalized fields agree across matched source records.",
            )
        )

    merged = CanonicalContact(
        contact_id=target_id,
        full_name=chosen_name,
        normalized_name=normalize_person_name(chosen_name),
        primary_email=primary_email,
        secondary_emails=secondary_emails,
        is_shared_inbox=any(c.is_shared_inbox for c in ordered) and len({c.normalized_name for c in ordered}) == 1,
        phone_e164=chosen_phone,
        raw_title=chosen_raw_title,
        canonical_title=chosen_canonical_title,
        seniority=chosen_seniority,  # type: ignore[arg-type]
        company_name=chosen_company,
        company_domain=chosen_domain,
        source_links=merged_links,
        last_updated_at=newest.last_updated_at,
    )
    return merged, traces


class HybridLLMAdjudicator(ConflictAdjudicatorPort):
    """Instructor-enforced structured LLM adjudicator with deterministic offline fallback."""

    def __init__(
        self,
        settings: Settings | None = None,
        force_mock: bool = False,
        fallback_on_error: bool = True,
    ) -> None:
        self.settings = settings or get_settings()
        self.force_mock = force_mock
        self.fallback_on_error = fallback_on_error
        self.provider = self.settings.resolve_effective_provider(force_mock=force_mock)
        self._client: Any = None
        self._model_name: str = ""
        self._init_client()

    def _init_client(self) -> None:
        if self.provider == "gemini" and self.settings.gemini_api_key:
            raw_client = genai.Client(api_key=self.settings.gemini_api_key)
            self._model_name = self.settings.gemini_model
            self._client = instructor.from_genai(
                raw_client,
                mode=instructor.Mode.JSON,
                use_async=True,
                model=self._model_name,
            )
        elif self.provider == "openai" and self.settings.openai_api_key:
            raw_client = AsyncOpenAI(
                api_key=self.settings.openai_api_key,
                base_url=self.settings.openai_base_url or None,
            )
            self._model_name = self.settings.openai_model
            self._client = instructor.from_openai(raw_client, mode=instructor.Mode.JSON)
        elif self.provider == "ollama":
            raw_client = AsyncOpenAI(
                api_key=self.settings.openai_api_key or "ollama",
                base_url=self.settings.openai_base_url or "http://localhost:11434/v1",
            )
            self._model_name = self.settings.openai_model or "llama3.1"
            self._client = instructor.from_openai(raw_client, mode=instructor.Mode.JSON)
        else:
            self.provider = "mock"
            self._client = None

    def _build_prompt_messages(
        self,
        cluster_id: str,
        candidates: list[CanonicalContact],
        raw_records: list[RawCRMRecord],
        evidence: list[ActivityEvidence],
    ) -> list[dict[str, str]]:
        valid_ids = sorted(
            {a.activity_id for a in evidence if a.activity_id}
            | {r.source_record_id for r in raw_records}
            | {v for c in candidates for val in c.source_links.values() for v in str(val).split(",") if v}
        )
        system_prompt = (
            "You are an enterprise CRM Entity Resolution & Conflict Adjudication engine.\n"
            "You MUST never guess silently. Follow these mandatory rules:\n"
            "1. Shared Inbox Trap: If a role/shared email (sales@, info@, support@, etc.) appears across "
            "distinct people, return action='FLAG_FOR_HUMAN' with confidence_score <= 0.40.\n"
            "2. Company Change / Job Hopper: If companies differ, ONLY return AUTO_MERGE when phone/secondary "
            "email matches OR an ActivityEvidence snippet explicitly confirms a job transition; cite the exact "
            "activity_id in field_traces. Otherwise return FLAG_FOR_HUMAN.\n"
            "3. Same-Name Collision: If distinct people share a name at different companies with different "
            "emails, phones, and no linking activity, return KEEP_SEPARATE.\n"
            "4. Partial/Ambiguous Matches: If key fields are missing/truncated or initials are ambiguous "
            "(e.g. 'S. K. Patel' vs 'Sanjay Patel' with missing email), return FLAG_FOR_HUMAN.\n"
            "5. Title Variants: Canonicalize formal titles and preserve rejected variants in field_traces.\n"
            "6. Large Seniority Conflict: If seniority differs by >= 2 levels (e.g. Account Executive vs VP of Engineering) "
            "without explicit promotion/role change corroboration in activity snippets, return FLAG_FOR_HUMAN.\n"
            "7. Conflicting Email & Phone at Same Company: If BOTH emails and phones conflict with no activity confirming "
            "both addresses belong to the same person, return FLAG_FOR_HUMAN.\n"
            f"8. STRICT GROUNDING: Every decision (including KEEP_SEPARATE and FLAG_FOR_HUMAN, not just AUTO_MERGE) "
            f"MUST include at least one FieldResolutionTrace in field_traces whose evidence_id is an exact ID from: {valid_ids}. "
            "Never invent an evidence_id."
        )
        payload = {
            "cluster_id": cluster_id,
            "valid_evidence_ids": valid_ids,
            "candidates": [c.model_dump(mode="json") for c in candidates],
            "raw_records": [
                {
                    "source_system": r.source_system,
                    "source_record_id": r.source_record_id,
                    "updated_at": r.updated_at.isoformat(),
                    "raw_payload": r.raw_payload,
                }
                for r in raw_records
            ],
            "sliced_activity_evidence": [a.model_dump(mode="json") for a in evidence],
        }
        return [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": json.dumps(payload, indent=2)},
        ]

    @staticmethod
    def _to_domain_decision(
        cluster_id: str,
        llm_out: _LLMAdjudicationOutput,
        candidates: list[CanonicalContact],
        existing_contact_id: str | None = None,
    ) -> ConflictResolutionDecision:
        ordered = sorted(candidates, key=lambda c: c.last_updated_at, reverse=True)
        newest = ordered[0]
        traces = [
            FieldResolutionTrace(
                field_name=t.field_name,
                chosen_value=t.chosen_value,
                rejected_value=t.rejected_value,
                winning_source=t.winning_source,
                rule_applied=t.rule_applied,
                evidence_id=t.evidence_id,
                rationale=t.rationale,
            )
            for t in llm_out.field_traces
        ]

        merged_contact: CanonicalContact | None = None
        separate_contacts: list[CanonicalContact] = []

        if llm_out.action in ("AUTO_MERGE", "NO_OP"):
            merged_links: dict[str, str] = {}
            for c in reversed(ordered):
                for sys_name, rec_id in c.source_links.items():
                    merged_links[sys_name] = rec_id
            target_id = existing_contact_id or deterministic_contact_id(merged_links)

            full_name = (llm_out.full_name or newest.full_name).strip()
            primary_email = normalize_email(llm_out.primary_email) or next(
                (c.primary_email for c in ordered if c.primary_email), None
            )
            all_emails: list[str] = []
            for raw_em in [*llm_out.secondary_emails, *(e for c in ordered for e in [c.primary_email, *c.secondary_emails])]:
                norm_em = normalize_email(raw_em)
                if norm_em and norm_em != primary_email and norm_em not in all_emails:
                    all_emails.append(norm_em)

            raw_title = llm_out.raw_title or newest.raw_title
            canon_title = llm_out.canonical_title
            seniority = llm_out.seniority
            if not canon_title or seniority == "Unknown":
                inferred_title, inferred_sen = canonicalize_title(canon_title or raw_title)
                canon_title = canon_title or inferred_title
                if seniority == "Unknown":
                    seniority = inferred_sen

            phone_e164 = normalize_phone_e164(llm_out.phone_e164) or next(
                (c.phone_e164 for c in ordered if c.phone_e164), None
            )
            company_name = llm_out.company_name or next(
                (c.company_name for c in ordered if c.company_name), None
            )
            company_domain = normalize_domain(llm_out.company_domain, email=primary_email) or next(
                (c.company_domain for c in ordered if c.company_domain), None
            )

            merged_contact = CanonicalContact(
                contact_id=target_id,
                full_name=full_name,
                normalized_name=normalize_person_name(full_name),
                primary_email=primary_email,
                secondary_emails=all_emails,
                is_shared_inbox=is_shared_inbox_email(primary_email)
                and len({c.normalized_name for c in ordered}) == 1,
                phone_e164=phone_e164,
                raw_title=raw_title,
                canonical_title=canon_title,
                seniority=seniority,
                company_name=company_name,
                company_domain=company_domain,
                source_links=merged_links,
                last_updated_at=newest.last_updated_at,
            )
        else:
            separate_contacts = list(candidates)
            if not traces and candidates:
                src_ids = ",".join(_pick_primary_source_label(c)[1] for c in candidates[:2])
                traces = [
                    FieldResolutionTrace(
                        field_name="identity_comparison",
                        chosen_value=llm_out.action,
                        rejected_value=None,
                        winning_source="llm_adjudicator",
                        rule_applied="LLM_DISTINCT_OR_AMBIGUOUS",
                        evidence_id=src_ids.split(",")[0],
                        rationale=llm_out.summary_reasoning,
                    )
                ]

        ambiguity_reason = llm_out.ambiguity_reason
        if llm_out.action == "FLAG_FOR_HUMAN" and (not ambiguity_reason or not ambiguity_reason.strip()):
            ambiguity_reason = llm_out.summary_reasoning or "Flagged for human review by LLM adjudicator."

        return ConflictResolutionDecision(
            cluster_id=cluster_id,
            action=llm_out.action,
            confidence_score=llm_out.confidence_score,
            merged_contact=merged_contact,
            separate_contacts=separate_contacts,
            field_traces=traces,
            summary_reasoning=llm_out.summary_reasoning,
            ambiguity_reason=ambiguity_reason,
        )

    async def adjudicate(
        self,
        cluster_id: str,
        candidates: list[CanonicalContact],
        raw_records: list[RawCRMRecord],
        evidence: list[ActivityEvidence],
        existing_contact_id: str | None = None,
    ) -> ConflictResolutionDecision:
        if self._client is not None and self.provider != "mock":
            messages = self._build_prompt_messages(cluster_id, candidates, raw_records, evidence)
            kwargs: dict[str, Any] = {
                "response_model": _LLMAdjudicationOutput,
                "messages": messages,
                "max_retries": 2,
            }
            if self.provider in ("openai", "ollama"):
                kwargs["model"] = self._model_name

            max_transient_attempts = 3
            last_exc: Exception | None = None
            for attempt in range(max_transient_attempts):
                try:
                    llm_out = await self._client.chat.completions.create(**kwargs)
                    return self._to_domain_decision(
                        cluster_id=cluster_id,
                        llm_out=llm_out,
                        candidates=candidates,
                        existing_contact_id=existing_contact_id,
                    )
                except Exception as exc:
                    last_exc = exc
                    msg = str(exc)
                    is_transient = any(tok in msg for tok in ("503", "429", "UNAVAILABLE", "RESOURCE_EXHAUSTED"))
                    if is_transient and attempt < max_transient_attempts - 1:
                        await asyncio.sleep(0.5 * (2**attempt) + random.uniform(0.05, 0.25))
                        continue
                    break

            if last_exc is not None:
                if not self.fallback_on_error:
                    raise last_exc
                logger.warning(
                    "LLM adjudicator (%s) failed for cluster %s (%s); using deterministic fallback.",
                    self.provider,
                    cluster_id,
                    last_exc,
                )

        return self.heuristic_adjudicate(
            cluster_id=cluster_id,
            candidates=candidates,
            raw_records=raw_records,
            evidence=evidence,
            existing_contact_id=existing_contact_id,
        )

    def heuristic_adjudicate(
        self,
        cluster_id: str,
        candidates: list[CanonicalContact],
        raw_records: list[RawCRMRecord],
        evidence: list[ActivityEvidence],
        existing_contact_id: str | None = None,
    ) -> ConflictResolutionDecision:
        """Deterministic, evidence-grounded conflict resolution engine (0ms offline fallback)."""
        if len(candidates) == 1:
            single = candidates[0]
            src, rec_id = _pick_primary_source_label(single)
            return ConflictResolutionDecision(
                cluster_id=cluster_id,
                action="AUTO_MERGE",
                confidence_score=1.0,
                merged_contact=single,
                field_traces=[
                    FieldResolutionTrace(
                        field_name="record",
                        chosen_value=single.contact_id,
                        winning_source=src,
                        rule_applied="SINGLE_RECORD",
                        evidence_id=rec_id,
                        rationale=f"Single record {rec_id} resolved deterministically.",
                    )
                ],
                summary_reasoning="Single contact record requires no conflict resolution.",
            )

        distinct_names = {c.normalized_name for c in candidates if c.normalized_name}

        # Rule 1: Shared Inbox across multiple distinct person names
        if any(c.is_shared_inbox for c in candidates) and len(distinct_names) > 1:
            shared_email = next((c.primary_email for c in candidates if c.is_shared_inbox), "shared@")
            reason = (
                f"Shared inbox '{shared_email}' is used by {len(distinct_names)} distinct people "
                f"({', '.join(sorted(c.full_name for c in candidates))}). Cannot auto-merge."
            )
            return ConflictResolutionDecision(
                cluster_id=cluster_id,
                action="FLAG_FOR_HUMAN",
                confidence_score=0.25,
                merged_contact=None,
                separate_contacts=candidates,
                field_traces=[
                    FieldResolutionTrace(
                        field_name="primary_email",
                        chosen_value=None,
                        rejected_value=shared_email,
                        winning_source="policy_rule_1",
                        rule_applied="SHARED_INBOX_TRAP",
                        evidence_id=evidence[0].activity_id
                        if evidence
                        else _pick_primary_source_label(candidates[0])[1],
                        rationale=reason,
                    )
                ],
                summary_reasoning=reason,
                ambiguity_reason=reason,
            )

        # Pairwise / multi-record consistency inspection
        a = candidates[0]
        b = candidates[1]
        same_company = all(_companies_compatible(candidates[0], other) for other in candidates[1:])
        emails = {c.primary_email for c in candidates if c.primary_email and not c.is_shared_inbox}
        phones = {c.phone_e164 for c in candidates if c.phone_e164}

        # Check name similarity (allowing nickname expansion)
        name_sims = [
            max(
                fuzz.token_sort_ratio(a.normalized_name, other.normalized_name),
                fuzz.token_sort_ratio(
                    expand_nickname_name(a.normalized_name),
                    expand_nickname_name(other.normalized_name),
                ),
            )
            for other in candidates[1:]
        ]
        min_name_sim = min(name_sims) if name_sims else 100.0
        exact_email_match = len(emails) == 1 and all(c.primary_email is not None for c in candidates)
        exact_phone_match = len(phones) == 1 and all(c.phone_e164 is not None for c in candidates)

        # Negative Case: Same-name collision at genuinely different companies with 2 distinct emails AND 2 distinct non-null phones
        transition_act = _find_transition_evidence(candidates, evidence)
        if (
            not same_company
            and len(emails) >= 2
            and len(phones) >= 2
            and not exact_phone_match
            and transition_act is None
        ):
            src_a, id_a = _pick_primary_source_label(a)
            src_b, id_b = _pick_primary_source_label(b)
            reason = (
                f"Same name '{a.full_name}' appears at distinct companies "
                f"({a.company_name} vs {b.company_name}) with distinct emails "
                f"({a.primary_email} vs {b.primary_email}), distinct phones "
                f"({a.phone_e164} vs {b.phone_e164}), and zero linking activity evidence."
            )
            return ConflictResolutionDecision(
                cluster_id=cluster_id,
                action="KEEP_SEPARATE",
                confidence_score=0.96,
                merged_contact=None,
                separate_contacts=candidates,
                field_traces=[
                    FieldResolutionTrace(
                        field_name="company_and_email",
                        chosen_value=[a.company_name, b.company_name],
                        rejected_value="MERGE_REJECTED",
                        winning_source=f"{src_a}+{src_b}",
                        rule_applied="DISTINCT_PEOPLE_KEEP_SEPARATE",
                        evidence_id=f"{id_a},{id_b}",
                        rationale=reason,
                    )
                ],
                summary_reasoning=reason,
            )

        # Rule 2: Job Hopper / Company Change
        if not same_company:
            if transition_act is not None or (
                min_name_sim >= NAME_FUZZY_THRESHOLD and (exact_phone_match or exact_email_match)
            ):
                merged, traces = _merge_candidates_with_traces(
                    candidates,
                    evidence,
                    existing_contact_id=existing_contact_id,
                    transition_act=transition_act,
                )
                return ConflictResolutionDecision(
                    cluster_id=cluster_id,
                    action="AUTO_MERGE",
                    confidence_score=0.94 if transition_act else 0.89,
                    merged_contact=merged,
                    field_traces=traces,
                    summary_reasoning=(
                        f"Merged job-hopper contact '{merged.full_name}' into '{merged.company_name}' "
                        + (
                            f"supported by {transition_act.type} '{transition_act.activity_id}'."
                            if transition_act
                            else "supported by exact phone/email continuity."
                        )
                    ),
                )
            reason = (
                f"Conflicting companies ({a.company_name} vs {b.company_name}) with no corroborating "
                "phone/email link or activity transcript confirming a job transition."
            )
            return ConflictResolutionDecision(
                cluster_id=cluster_id,
                action="FLAG_FOR_HUMAN",
                confidence_score=0.52,
                merged_contact=None,
                separate_contacts=candidates,
                field_traces=[
                    FieldResolutionTrace(
                        field_name="company_name",
                        chosen_value=None,
                        rejected_value=[a.company_name, b.company_name],
                        winning_source="policy_rule_2",
                        rule_applied="UNCORROBORATED_COMPANY_CHANGE",
                        evidence_id=_pick_primary_source_label(a)[1],
                        rationale=reason,
                    )
                ],
                summary_reasoning=reason,
                ambiguity_reason=reason,
            )

        # Ambiguous Partial Match (e.g., S. K. Patel missing email + truncated phone vs Sanjay Patel)
        any_missing_email = any(c.primary_email is None for c in candidates)
        any_missing_phone = any(c.phone_e164 is None for c in candidates)
        if min_name_sim < NAME_FUZZY_THRESHOLD and not exact_email_match and not exact_phone_match:
            reason = (
                f"Partial/initial name similarity ({min_name_sim:.1f} < {NAME_FUZZY_THRESHOLD}) between "
                f"'{a.full_name}' and '{b.full_name}' with missing/incomplete email or phone."
            )
            ev_id = (
                evidence[0].activity_id
                if evidence
                else _pick_primary_source_label(a)[1]
            )
            return ConflictResolutionDecision(
                cluster_id=cluster_id,
                action="FLAG_FOR_HUMAN",
                confidence_score=0.54,
                merged_contact=None,
                separate_contacts=candidates,
                field_traces=[
                    FieldResolutionTrace(
                        field_name="full_name",
                        chosen_value=None,
                        rejected_value=[a.full_name, b.full_name],
                        winning_source="policy_guardrail",
                        rule_applied="AMBIGUOUS_PARTIAL_MATCH",
                        evidence_id=ev_id,
                        rationale=reason,
                    )
                ],
                summary_reasoning=reason,
                ambiguity_reason=reason,
            )

        # Missing both email and phone on one side without strong name+company certainty
        if any_missing_email and any_missing_phone and not (exact_email_match or exact_phone_match):
            if min_name_sim < 95:
                reason = (
                    f"Insufficient matching identifiers for '{a.full_name}' vs '{b.full_name}' "
                    "(missing email and E.164 phone on candidate record)."
                )
                return ConflictResolutionDecision(
                    cluster_id=cluster_id,
                    action="FLAG_FOR_HUMAN",
                    confidence_score=0.58,
                    merged_contact=None,
                    separate_contacts=candidates,
                    field_traces=[
                        FieldResolutionTrace(
                            field_name="identifiers",
                            chosen_value=None,
                            rejected_value=[a.full_name, b.full_name],
                            winning_source="policy_guardrail",
                            rule_applied="MISSING_IDENTIFIER_AMBIGUITY",
                            evidence_id=_pick_primary_source_label(a)[1],
                            rationale=reason,
                        )
                    ],
                    summary_reasoning=reason,
                    ambiguity_reason=reason,
                )

        # Different non-null phones AND different non-null emails at the same company without explicit multi-channel corroboration
        channel_corroborated = any(
            sum(1 for em in emails if em in act.snippet.lower()) >= 2
            for act in evidence
        )
        if len(emails) > 1 and len(phones) > 1 and not channel_corroborated:
            reason = (
                f"Both emails ({sorted(emails)}) and E.164 phones ({sorted(phones)}) conflict "
                f"for '{a.full_name}' at '{a.company_name}' with no corroborating activity log."
            )
            return ConflictResolutionDecision(
                cluster_id=cluster_id,
                action="FLAG_FOR_HUMAN",
                confidence_score=0.60,
                merged_contact=None,
                separate_contacts=candidates,
                field_traces=[
                    FieldResolutionTrace(
                        field_name="email_and_phone",
                        chosen_value=None,
                        rejected_value={"emails": sorted(emails), "phones": sorted(phones)},
                        winning_source="policy_guardrail",
                        rule_applied="CONFLICTING_CONTACT_CHANNELS",
                        evidence_id=_pick_primary_source_label(a)[1],
                        rationale=reason,
                    )
                ],
                summary_reasoning=reason,
                ambiguity_reason=reason,
            )

        # Rule 3: Seniority conflict check (requires explicit promotion/role corroboration)
        seniorities = [
            SENIORITY_RANK.get(c.seniority, 0)
            for c in candidates
            if c.seniority != "Unknown"
        ]
        role_corroborated = any(
            any(kw in act.snippet.lower() for kw in ("promoted", "new role", "appointed"))
            for act in evidence
        )
        if len(seniorities) >= 2 and (max(seniorities) - min(seniorities)) >= 2 and not role_corroborated:
            # e.g., Account Executive (IC=1) vs VP of Engineering (VP=4) with no corroborating activity
            titles = [c.raw_title or c.canonical_title for c in candidates]
            reason = (
                f"Large seniority conflict ({titles}) at '{a.company_name}' without corroborating "
                "activity evidence explaining a promotion or role change."
            )
            return ConflictResolutionDecision(
                cluster_id=cluster_id,
                action="FLAG_FOR_HUMAN",
                confidence_score=0.62,
                merged_contact=None,
                separate_contacts=candidates,
                field_traces=[
                    FieldResolutionTrace(
                        field_name="canonical_title",
                        chosen_value=None,
                        rejected_value=titles,
                        winning_source="policy_rule_3",
                        rule_applied="SENIORITY_CONFLICT_HITL",
                        evidence_id=_pick_primary_source_label(a)[1],
                        rationale=reason,
                    )
                ],
                summary_reasoning=reason,
                ambiguity_reason=reason,
            )

        # Clean / Messy Auto-Merge (title variants, nickname + phone, typo + email, E.164 formatting)
        merged, traces = _merge_candidates_with_traces(
            candidates,
            evidence,
            existing_contact_id=existing_contact_id,
            transition_act=transition_act,
        )
        confidence = 0.97 if (exact_email_match or exact_phone_match) else 0.91
        return ConflictResolutionDecision(
            cluster_id=cluster_id,
            action="AUTO_MERGE",
            confidence_score=confidence,
            merged_contact=merged,
            field_traces=traces,
            summary_reasoning=(
                f"Auto-merged {len(candidates)} records for '{merged.full_name}' at "
                f"'{merged.company_name}' (confidence={confidence:.2f})."
            ),
        )
