"""Unit tests for O(1) Inverted Hash Indexing, Disjoint Set Union, and Evidence Slicing."""

from __future__ import annotations

from pathlib import Path

from backend.app.adapters.crm_json_adapter import FileCRMConnectorAdapter, JsonActivityAdapter
from backend.app.pipeline.blocker import ActivityIndex, DisjointSetUnion, build_candidate_clusters
from backend.app.pipeline.normalizer import normalize_raw_record


def test_dsu_transitive_closure() -> None:
    dsu = DisjointSetUnion()
    dsu.union("A", "B")
    dsu.union("B", "C")
    dsu.add("D")
    groups = dsu.groups()
    assert len(groups) == 2
    assert sorted(groups[dsu.find("A")]) == ["A", "B", "C"]
    assert groups[dsu.find("D")] == ["D"]


def test_blocker_clusters_all_mandatory_seed_scenarios() -> None:
    sf = FileCRMConnectorAdapter("salesforce", Path("data/raw/salesforce_export.json")).fetch_records()
    hs = FileCRMConnectorAdapter("hubspot", Path("data/raw/hubspot_export.json")).fetch_records()
    activities = JsonActivityAdapter(Path("data/raw/activities.json")).load_activities()

    incoming = [(rec, normalize_raw_record(rec)) for rec in [*sf, *hs]]
    act_index = ActivityIndex(activities)
    clusters = build_candidate_clusters(incoming, existing_contacts=[], activity_index=act_index)

    def cluster_for_source_id(src_id: str):
        for cl in clusters:
            if any(r.source_record_id == src_id for r in cl.raw_records):
                return cl
        raise AssertionError(f"Missing cluster for {src_id}")

    # 1. Job hopper Elena Rostova grouped together
    cl_elena = cluster_for_source_id("003SF000001")
    assert {r.source_record_id for r in cl_elena.raw_records} == {"003SF000001", "hs-1001"}

    # 2. Shared inbox Marcus, Priya, Devon grouped into SHARED_INBOX_CLUSTER
    cl_shared = cluster_for_source_id("003SF000002")
    assert cl_shared.is_shared_inbox_cluster is True
    assert {r.source_record_id for r in cl_shared.raw_records} == {
        "003SF000002",
        "003SF000003",
        "hs-1002",
    }

    # 3. Three-way title mess Julian Mercer grouped together
    cl_julian = cluster_for_source_id("003SF000004")
    assert {r.source_record_id for r in cl_julian.raw_records} == {"003SF000004", "hs-1003"}

    # 4. Same-name collision David Chen kept in SEPARATE clusters
    cl_david_1 = cluster_for_source_id("003SF000005")
    cl_david_2 = cluster_for_source_id("hs-1004")
    assert cl_david_1.cluster_id != cl_david_2.cluster_id
    assert len(cl_david_1.raw_records) == 1
    assert len(cl_david_2.raw_records) == 1

    # 5. Ambiguous partial match S. K. Patel & Sanjay Patel grouped for HITL adjudication
    cl_patel = cluster_for_source_id("003SF000006")
    assert {r.source_record_id for r in cl_patel.raw_records} == {"003SF000006", "hs-1005"}

    # 6. Nickname Robert/Bob Alvarez grouped via exact phone
    cl_bob = cluster_for_source_id("003SF000007")
    assert {r.source_record_id for r in cl_bob.raw_records} == {"003SF000007", "hs-1006"}

    # 7. Evidence slicing returns targeted activities (not all 20)
    elena_sliced = act_index.slice_for_cluster(cl_elena.incoming_contacts, max_snippets=3)
    assert any(a.activity_id == "act-001" for a in elena_sliced)
    assert len(elena_sliced) <= 3


def test_blocker_never_compares_existing_by_existing(monkeypatch) -> None:
    from datetime import datetime, timezone
    from backend.app.domain.models import CanonicalContact, RawCRMRecord
    from backend.app.pipeline import blocker

    ts = datetime(2026, 11, 10, 10, 0, tzinfo=timezone.utc)
    existing = [
        CanonicalContact(
            contact_id=f"ex-{i}",
            full_name=f"Alice Example{i}",
            normalized_name=f"alice example{i}",
            primary_email=f"alice{i}@acme.io",
            company_name="Acme Corp",
            company_domain="acme.io",
            source_links={"salesforce": f"003EX{i}"},
            last_updated_at=ts,
        )
        for i in range(5)
    ]
    incoming_raw = RawCRMRecord(
        source_system="hubspot",
        source_record_id="hs-new",
        payload_hash="hnew",
        updated_at=ts,
        raw_payload={
            "hs_object_id": "hs-new",
            "firstname": "Bob",
            "lastname": "Builder",
            "email": "bob@acme.io",
            "company": "Acme Corp",
            "company_domain": "acme.io",
            "hs_lastmodifieddate": "2026-11-10T10:00:00Z",
        },
    )

    compared_pairs: list[tuple[str, str]] = []
    real_fn = blocker._fuzzy_name_company_compatible

    def spy_compat(a: CanonicalContact, b: CanonicalContact) -> bool:
        compared_pairs.append((a.contact_id, b.contact_id))
        return real_fn(a, b)

    monkeypatch.setattr(blocker, "_fuzzy_name_company_compatible", spy_compat)
    clusters = build_candidate_clusters(
        incoming_pairs=[(incoming_raw, normalize_raw_record(incoming_raw))],
        existing_contacts=existing,
    )
    assert len(clusters) == 1
    # Existing contacts share prefix 'exa', incoming 'bui' -> zero existing x existing comparisons!
    assert compared_pairs == []

