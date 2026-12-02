"""Unit tests for Stage 2 contact normalization rules."""

from __future__ import annotations

from datetime import datetime, timezone

from backend.app.domain.models import RawCRMRecord
from backend.app.domain.policies import is_shared_inbox_email
from backend.app.pipeline.normalizer import (
    canonicalize_title,
    normalize_company_stem,
    normalize_person_name,
    normalize_phone_e164,
    normalize_raw_record,
)


def test_phone_e164_normalization_us_india_and_truncated() -> None:
    assert normalize_phone_e164("+1 (415) 555-0142") == "+14155550142"
    assert normalize_phone_e164("650-555-0198") == "+16505550198"
    assert normalize_phone_e164("+91 98201 44510") == "+919820144510"
    assert normalize_phone_e164("+919820144510") == "+919820144510"
    # Truncated fragment should NOT be coerced into a fake E.164 match key
    assert normalize_phone_e164("+1-312-555-01") is None
    assert normalize_phone_e164(None) is None


def test_shared_inbox_detection() -> None:
    for addr in (
        "sales@aperture-analytics.io",
        "INFO@kestrelbio.io",
        "support@stratoscloud.io",
        "billing@northwind.io",
        "enquiries@vandelay.com",
    ):
        assert is_shared_inbox_email(addr) is True

    assert is_shared_inbox_email("elena.rostova@northwindlogistics.io") is False
    assert is_shared_inbox_email(None) is False


def test_title_canonicalization_and_seniority() -> None:
    assert canonicalize_title("VP Sales") == ("Vice President of Sales", "VP")
    assert canonicalize_title("Vice President, Sales") == ("Vice President of Sales", "VP")
    assert canonicalize_title("Head of Sales") == ("Vice President of Sales", "VP")
    assert canonicalize_title("Sr. Account Executive") == ("Senior Account Executive", "IC")
    assert canonicalize_title("Director, Information Technology") == (
        "Director of Information Technology",
        "Director",
    )
    assert canonicalize_title("Chief Revenue Officer") == ("Chief Revenue Officer", "C-Level")
    assert canonicalize_title(None) == (None, "Unknown")


def test_normalize_salesforce_and_hubspot_records() -> None:
    ts = datetime(2026, 11, 14, 15, 30, tzinfo=timezone.utc)
    sf_rec = RawCRMRecord(
        source_system="salesforce",
        source_record_id="003SF000004",
        payload_hash="h1",
        updated_at=ts,
        raw_payload={
            "Id": "003SF000004",
            "FirstName": "Julian",
            "LastName": "Mercer",
            "Email": "J.Mercer@StratosCloud.io",
            "Title": "VP Sales",
            "Phone": "+1 650 555 0198",
            "AccountName": "Stratos Cloud",
            "AccountDomain": "stratoscloud.io",
            "LastModifiedDate": "2026-11-14T15:30:00Z",
        },
    )
    hs_rec = RawCRMRecord(
        source_system="hubspot",
        source_record_id="hs-1003",
        payload_hash="h2",
        updated_at=ts,
        raw_payload={
            "hs_object_id": "hs-1003",
            "firstname": "Julian",
            "lastname": "Mercer",
            "email": "j.mercer@stratoscloud.io",
            "jobtitle": "Vice President of Sales",
            "phone": "650-555-0198",
            "company": "Stratos Cloud",
            "company_domain": "stratoscloud.io",
            "hs_lastmodifieddate": "2026-11-14T15:30:00Z",
        },
    )

    c_sf = normalize_raw_record(sf_rec)
    c_hs = normalize_raw_record(hs_rec)
    assert c_sf.primary_email == "j.mercer@stratoscloud.io"
    assert c_sf.phone_e164 == "+16505550198"
    assert c_sf.canonical_title == "Vice President of Sales"
    assert c_sf.seniority == "VP"
    assert c_sf.canonical_title == c_hs.canonical_title
    assert c_sf.phone_e164 == c_hs.phone_e164
    assert normalize_person_name("S. K. Patel") == "s k patel"
    assert normalize_company_stem("Cobalt Freight Systems") == "cobalt freight"
