"""O(1) Inverted Hash Indexing, Disjoint Set Union (DSU), and Evidence Slicing.

Avoids O(N^2) pairwise matching across the entire database by indexing contacts
into hash buckets keyed by source_key, normalized_email, phone_e164, company_domain,
company_stem, and shared_inbox, then computing transitive closures with path-compressed DSU.
"""

from __future__ import annotations

import hashlib
import re
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Literal

from rapidfuzz import fuzz

from backend.app.domain.models import ActivityEvidence, CanonicalContact, RawCRMRecord
from backend.app.domain.policies import COMPANY_FUZZY_THRESHOLD, NAME_FUZZY_THRESHOLD
from backend.app.pipeline.normalizer import (
    expand_nickname_name,
    extract_name_parts,
    normalize_company_stem,
    normalize_person_name,
)


class DisjointSetUnion:
    """Disjoint Set Union (Union-Find) with path compression and union by rank."""

    def __init__(self) -> None:
        self.parent: dict[str, str] = {}
        self.rank: dict[str, int] = {}

    def add(self, item: str) -> None:
        if item not in self.parent:
            self.parent[item] = item
            self.rank[item] = 0

    def find(self, item: str) -> str:
        self.add(item)
        if self.parent[item] != item:
            self.parent[item] = self.find(self.parent[item])
        return self.parent[item]

    def union(self, a: str, b: str) -> str:
        root_a = self.find(a)
        root_b = self.find(b)
        if root_a == root_b:
            return root_a
        if self.rank[root_a] < self.rank[root_b]:
            root_a, root_b = root_b, root_a
        self.parent[root_b] = root_a
        if self.rank[root_a] == self.rank[root_b]:
            self.rank[root_a] += 1
        return root_a

    def groups(self) -> dict[str, list[str]]:
        buckets: dict[str, list[str]] = defaultdict(list)
        for item in self.parent:
            buckets[self.find(item)].append(item)
        return dict(buckets)


@dataclass
class ClusterMember:
    """Single node in the blocking graph representing an incoming record or existing contact."""

    node_id: str
    kind: Literal["incoming", "existing"]
    contact: CanonicalContact
    raw_record: RawCRMRecord | None = None


@dataclass
class CandidateCluster:
    """Connected component from DSU blocking ready for fast-path or LLM resolution."""

    cluster_id: str
    is_shared_inbox_cluster: bool
    existing_contacts: list[CanonicalContact]
    incoming_contacts: list[CanonicalContact]
    raw_records: list[RawCRMRecord]
    blocking_reasons: list[str] = field(default_factory=list)


class ActivityIndex:
    """O(1) pre-indexed unstructured activities for token-efficient evidence slicing."""

    def __init__(self, activities: list[ActivityEvidence]) -> None:
        self.by_id: dict[str, ActivityEvidence] = {}
        self.by_email: dict[str, list[str]] = defaultdict(list)
        self.by_name: dict[str, list[str]] = defaultdict(list)
        self.by_company: dict[str, list[str]] = defaultdict(list)
        self._text_cache: dict[str, str] = {}

        for act in activities:
            self.by_id[act.activity_id] = act
            combined_text = " ".join(
                filter(None, [act.subject, act.snippet, act.account_name, " ".join(act.participants)])
            ).lower()
            self._text_cache[act.activity_id] = combined_text

            if act.account_name:
                stem = normalize_company_stem(act.account_name)
                if stem:
                    self.by_company[stem].append(act.activity_id)

            for participant in act.participants:
                p_clean = participant.strip().lower()
                if "@" in p_clean:
                    self.by_email[p_clean].append(act.activity_id)
                else:
                    norm_p = normalize_person_name(p_clean)
                    if norm_p:
                        self.by_name[norm_p].append(act.activity_id)
                        expanded = expand_nickname_name(norm_p)
                        if expanded != norm_p:
                            self.by_name[expanded].append(act.activity_id)

    def slice_for_cluster(
        self,
        candidates: list[CanonicalContact],
        max_snippets: int = 3,
    ) -> list[ActivityEvidence]:
        """Retrieve only the 1-3 most relevant ActivityEvidence items for a cluster in O(1)."""
        scores: dict[str, int] = defaultdict(int)

        for c in candidates:
            emails = [e for e in [c.primary_email, *c.secondary_emails] if e]
            for email in emails:
                for act_id in self.by_email.get(email, []):
                    scores[act_id] += 4

            if c.normalized_name:
                for act_id in self.by_name.get(c.normalized_name, []):
                    scores[act_id] += 3
                expanded = expand_nickname_name(c.normalized_name)
                if expanded != c.normalized_name:
                    for act_id in self.by_name.get(expanded, []):
                        scores[act_id] += 2

            if c.company_name:
                stem = normalize_company_stem(c.company_name)
                for act_id in self.by_company.get(stem, []):
                    # Only award company match if the person or email also appears in text
                    text = self._text_cache.get(act_id, "")
                    first, _, last = extract_name_parts(c.normalized_name)
                    if (last and last in text) or any(e in text for e in emails):
                        scores[act_id] += 2

        ranked = sorted(
            scores.keys(),
            key=lambda aid: (scores[aid], self.by_id[aid].timestamp),
            reverse=True,
        )
        return [self.by_id[aid] for aid in ranked[:max_snippets]]

    def has_transition_bridge(self, a: CanonicalContact, b: CanonicalContact) -> bool:
        """Return True if an activity references both records (e.g., job-hopper email)."""
        candidate_acts: set[str] = set()
        for c in (a, b):
            if c.normalized_name:
                candidate_acts.update(self.by_name.get(c.normalized_name, []))
            for email in [c.primary_email, *c.secondary_emails]:
                if email:
                    candidate_acts.update(self.by_email.get(email, []))

        for act_id in candidate_acts:
            text = self._text_cache.get(act_id, "")
            a_hits = self._contact_company_or_email_in_text(a, text)
            b_hits = self._contact_company_or_email_in_text(b, text)
            if a_hits and b_hits:
                return True
        return False

    @staticmethod
    def _contact_company_or_email_in_text(c: CanonicalContact, text: str) -> bool:
        if c.primary_email and c.primary_email in text:
            return True
        if c.company_name and c.company_name.lower() in text:
            return True
        stem = normalize_company_stem(c.company_name)
        return bool(stem and stem in text)


@dataclass
class InvertedContactIndex:
    """O(1) hash buckets keyed by normalized identifiers for zero-O(N^2) blocking."""

    by_source_key: dict[str, list[str]] = field(default_factory=lambda: defaultdict(list))
    by_email: dict[str, list[str]] = field(default_factory=lambda: defaultdict(list))
    by_phone: dict[str, list[str]] = field(default_factory=lambda: defaultdict(list))
    by_domain: dict[str, list[str]] = field(default_factory=lambda: defaultdict(list))
    by_company_stem: dict[str, list[str]] = field(default_factory=lambda: defaultdict(list))
    by_shared_inbox: dict[str, list[str]] = field(default_factory=lambda: defaultdict(list))
    by_normalized_name: dict[str, list[str]] = field(default_factory=lambda: defaultdict(list))


def _fuzzy_name_company_compatible(a: CanonicalContact, b: CanonicalContact) -> bool:
    """Key C / Key C2 fuzzy name + company compatibility check within a small O(1) bucket."""
    company_match = False
    if a.company_domain and b.company_domain and a.company_domain == b.company_domain:
        company_match = True
    elif a.company_name and b.company_name:
        if fuzz.WRatio(a.company_name.lower(), b.company_name.lower()) >= COMPANY_FUZZY_THRESHOLD:
            company_match = True

    if not company_match:
        return False

    # Key C: Exact or Fuzzy Name (token_sort_ratio >= 85, including nickname expansion)
    if fuzz.token_sort_ratio(a.normalized_name, b.normalized_name) >= NAME_FUZZY_THRESHOLD:
        return True
    exp_a = expand_nickname_name(a.normalized_name)
    exp_b = expand_nickname_name(b.normalized_name)
    if fuzz.token_sort_ratio(exp_a, exp_b) >= NAME_FUZZY_THRESHOLD:
        return True

    # Key C2: Initial + Same Surname inside same company (catches "S. K. Patel" vs "Sanjay Patel" for HITL)
    first_a, init_a, last_a = extract_name_parts(a.normalized_name)
    first_b, init_b, last_b = extract_name_parts(b.normalized_name)
    if last_a and last_a == last_b and init_a and init_a == init_b:
        if len(first_a) <= 2 or len(first_b) <= 2:
            return True

    return False


def build_candidate_clusters(
    incoming_pairs: list[tuple[RawCRMRecord, CanonicalContact]],
    existing_contacts: list[CanonicalContact],
    activity_index: ActivityIndex | None = None,
) -> list[CandidateCluster]:
    """Group existing + incoming contacts via O(1) inverted hash indexing and DSU.

    Only returns clusters that contain at least one incoming record.
    """
    members: dict[str, ClusterMember] = {}
    dsu = DisjointSetUnion()
    index = InvertedContactIndex()

    def register_member(member: ClusterMember) -> None:
        members[member.node_id] = member
        dsu.add(member.node_id)
        c = member.contact

        for src_sys, src_id in c.source_links.items():
            for part in str(src_id).split(","):
                part = part.strip()
                if part:
                    index.by_source_key[f"{src_sys}:{part}"].append(member.node_id)

        if c.is_shared_inbox and c.primary_email:
            index.by_shared_inbox[c.primary_email].append(member.node_id)
        else:
            for email in [c.primary_email, *c.secondary_emails]:
                if email:
                    index.by_email[email].append(member.node_id)

        if c.phone_e164:
            index.by_phone[c.phone_e164].append(member.node_id)

        if c.company_domain:
            index.by_domain[c.company_domain].append(member.node_id)

        stem = normalize_company_stem(c.company_name)
        if stem:
            index.by_company_stem[stem].append(member.node_id)

        if c.normalized_name:
            index.by_normalized_name[c.normalized_name].append(member.node_id)

    for idx, existing in enumerate(existing_contacts):
        register_member(
            ClusterMember(
                node_id=f"ex:{idx}:{existing.contact_id}",
                kind="existing",
                contact=existing,
                raw_record=None,
            )
        )

    for idx, (raw_rec, norm_contact) in enumerate(incoming_pairs):
        register_member(
            ClusterMember(
                node_id=f"in:{idx}:{raw_rec.composite_key}",
                kind="incoming",
                contact=norm_contact,
                raw_record=raw_rec,
            )
        )

    cluster_reasons: dict[str, set[str]] = defaultdict(set)

    def union_bucket(node_ids: list[str], reason: str) -> None:
        if len(node_ids) < 2:
            return
        anchor = node_ids[0]
        for other in node_ids[1:]:
            dsu.union(anchor, other)
            cluster_reasons[anchor].add(reason)

    # 1. Exact Source Record Linkage (updates to already-synced CRM records)
    for node_ids in index.by_source_key.values():
        union_bucket(node_ids, "EXACT_SOURCE_KEY")

    # 2. Key A: Exact Non-Shared Email (O(1) bucket)
    for node_ids in index.by_email.values():
        union_bucket(node_ids, "EXACT_EMAIL")

    # 3. Key B: Exact E.164 Phone (O(1) bucket)
    for node_ids in index.by_phone.values():
        union_bucket(node_ids, "EXACT_PHONE")

    # 4. Shared Inbox Cluster (explicitly group so resolver flags for HITL)
    shared_roots: set[str] = set()
    for node_ids in index.by_shared_inbox.values():
        if len(node_ids) >= 2:
            union_bucket(node_ids, "SHARED_INBOX_CLUSTER")
            shared_roots.add(dsu.find(node_ids[0]))

    # 5. Key C / C2: Fuzzy Name within (company_domain/stem, last_name_prefix) sub-buckets
    # Crucial: only probe incoming records against bucket peers (never existing x existing).
    def _company_subkeys(c: CanonicalContact) -> list[str]:
        _, _, last = extract_name_parts(c.normalized_name)
        prefix = last[:3] if last else ""
        if not prefix:
            return []
        keys: list[str] = []
        if c.company_domain:
            keys.append(f"d:{c.company_domain}:{prefix}")
        stem = normalize_company_stem(c.company_name)
        if stem:
            keys.append(f"s:{stem}:{prefix}")
        return keys

    company_subbuckets: dict[str, list[str]] = defaultdict(list)
    for nid, mem in members.items():
        for sk in _company_subkeys(mem.contact):
            company_subbuckets[sk].append(nid)

    seen_pairs: set[tuple[str, str]] = set()
    for node_ids in company_subbuckets.values():
        if len(node_ids) < 2:
            continue
        incoming_ids = [nid for nid in node_ids if members[nid].kind == "incoming"]
        for id_a in incoming_ids:
            mem_a = members[id_a].contact
            for id_b in node_ids:
                if id_a == id_b:
                    continue
                pair_key = (id_a, id_b) if id_a < id_b else (id_b, id_a)
                if pair_key in seen_pairs:
                    continue
                seen_pairs.add(pair_key)
                mem_b = members[id_b].contact
                # Never auto-link a shared-inbox record with a non-shared record silently
                if mem_a.is_shared_inbox != mem_b.is_shared_inbox:
                    continue
                if dsu.find(id_a) == dsu.find(id_b):
                    continue
                if _fuzzy_name_company_compatible(mem_a, mem_b):
                    dsu.union(id_a, id_b)
                    cluster_reasons[id_a].add("FUZZY_NAME_AND_COMPANY")

    # 6. Key D: Activity-Bridge Lookup inside Exact Normalized Name Bucket (incoming only)
    if activity_index is not None:
        seen_activity_pairs: set[tuple[str, str]] = set()
        for node_ids in index.by_normalized_name.values():
            if len(node_ids) < 2:
                continue
            incoming_ids = [nid for nid in node_ids if members[nid].kind == "incoming"]
            for id_a in incoming_ids:
                mem_a = members[id_a].contact
                for id_b in node_ids:
                    if id_a == id_b:
                        continue
                    pair_key = (id_a, id_b) if id_a < id_b else (id_b, id_a)
                    if pair_key in seen_activity_pairs:
                        continue
                    seen_activity_pairs.add(pair_key)
                    if dsu.find(id_a) == dsu.find(id_b):
                        continue
                    mem_b = members[id_b].contact
                    if activity_index.has_transition_bridge(mem_a, mem_b):
                        dsu.union(id_a, id_b)
                        cluster_reasons[id_a].add("ACTIVITY_TRANSITION_BRIDGE")

    # Refresh shared inbox roots after transitive unions
    shared_roots = {
        dsu.find(nid)
        for node_ids in index.by_shared_inbox.values()
        if len(node_ids) >= 2
        for nid in node_ids
    }

    # Build CandidateCluster objects only for components that include incoming records
    raw_groups = dsu.groups()
    clusters: list[CandidateCluster] = []

    for root_id, node_ids in raw_groups.items():
        group_members = [members[nid] for nid in node_ids]
        incoming = [m for m in group_members if m.kind == "incoming"]
        if not incoming:
            continue

        existing = [m.contact for m in group_members if m.kind == "existing"]
        incoming_contacts = [m.contact for m in incoming]
        raw_records = [m.raw_record for m in incoming if m.raw_record is not None]

        reasons: set[str] = set()
        for nid in node_ids:
            reasons.update(cluster_reasons.get(nid, set()))

        is_shared = root_id in shared_roots or (
            any(c.is_shared_inbox for c in existing + incoming_contacts)
            and len({c.normalized_name for c in existing + incoming_contacts}) > 1
        )
        if is_shared:
            cluster_id = "SHARED_INBOX_CLUSTER_" + hashlib.sha1(
                "|".join(sorted(r.composite_key for r in raw_records)).encode("utf-8")
            ).hexdigest()[:10]
        else:
            key_str = "|".join(
                sorted(
                    [f"ex:{c.contact_id}" for c in existing]
                    + [f"in:{r.composite_key}" for r in raw_records]
                )
            )
            cluster_id = "clu_" + hashlib.sha1(key_str.encode("utf-8")).hexdigest()[:12]

        clusters.append(
            CandidateCluster(
                cluster_id=cluster_id,
                is_shared_inbox_cluster=is_shared,
                existing_contacts=existing,
                incoming_contacts=incoming_contacts,
                raw_records=raw_records,
                blocking_reasons=sorted(reasons) or ["SINGLETON"],
            )
        )

    clusters.sort(key=lambda cl: cl.cluster_id)
    return clusters
