"""Deterministic normalization for CRM contact fields.

Standardizes E.164 phones, email/company domains, shared-inbox detection,
names/nicknames, company stems, and canonical titles/seniority.
"""

from __future__ import annotations

import re
import uuid
from typing import Any

import phonenumbers

from backend.app.domain.models import CanonicalContact, RawCRMRecord
from backend.app.domain.policies import (
    NICKNAME_CANONICAL_MAP,
    TITLE_CANONICAL_RULES,
    SeniorityLevel,
    is_shared_inbox_email,
)

CONTACT_UUID_NAMESPACE = uuid.UUID("8f5c7b42-9c31-4e7a-a1d2-6b9e2c11a4f0")

FREE_EMAIL_DOMAINS = {
    "gmail.com",
    "yahoo.com",
    "outlook.com",
    "hotmail.com",
    "icloud.com",
    "proton.me",
    "protonmail.com",
    "aol.com",
}

COMPANY_STOPWORDS = {
    "inc",
    "inc.",
    "llc",
    "ltd",
    "ltd.",
    "corp",
    "corporation",
    "co",
    "systems",
    "solutions",
    "technologies",
    "technology",
    "group",
    "holdings",
    "international",
}


def deterministic_contact_id(source_links: dict[str, str]) -> str:
    """Compute a stable UUIDv5 from sorted CRM source links."""
    canonical_links = "|".join(f"{k}:{v}" for k, v in sorted(source_links.items()))
    return str(uuid.uuid5(CONTACT_UUID_NAMESPACE, canonical_links))


def normalize_whitespace(text: str | None) -> str:
    if not text:
        return ""
    return re.sub(r"\s+", " ", str(text)).strip()


def normalize_person_name(name: str | None) -> str:
    """Lowercase, strip punctuation/periods, and collapse whitespace for matching."""
    cleaned = normalize_whitespace(name).lower()
    cleaned = re.sub(r"[.\'\",]", " ", cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


def expand_nickname_name(normalized_name: str) -> str:
    """Expand first-name nicknames (e.g., 'bob alvarez' -> 'robert alvarez') for matching."""
    tokens = normalized_name.split()
    if not tokens:
        return ""
    first = NICKNAME_CANONICAL_MAP.get(tokens[0], tokens[0])
    return " ".join([first, *tokens[1:]])


def extract_name_parts(normalized_name: str) -> tuple[str, str, str]:
    """Return (first_token, first_initial, last_token) from a normalized name."""
    tokens = normalized_name.split()
    if not tokens:
        return "", "", ""
    if len(tokens) == 1:
        return tokens[0], tokens[0][:1], tokens[0]
    return tokens[0], tokens[0][:1], tokens[-1]


def normalize_email(email: str | None) -> str | None:
    if not email:
        return None
    cleaned = normalize_whitespace(email).lower()
    if "@" not in cleaned:
        return None
    return cleaned


def extract_domain_from_email(email: str | None) -> str | None:
    if not email or "@" not in email:
        return None
    domain = email.split("@", 1)[1].lower().strip()
    return None if domain in FREE_EMAIL_DOMAINS else domain


def normalize_domain(domain: str | None, email: str | None = None) -> str | None:
    if domain:
        cleaned = normalize_whitespace(domain).lower()
        cleaned = re.sub(r"^https?://", "", cleaned)
        cleaned = re.sub(r"^www\.", "", cleaned)
        cleaned = cleaned.split("/", 1)[0]
        if cleaned:
            return cleaned
    return extract_domain_from_email(email)


def normalize_company_stem(company_name: str | None) -> str:
    """Reduce company name to core stem for O(1) inverted hash bucketing."""
    if not company_name:
        return ""
    cleaned = re.sub(r"[^a-z0-9\s]", " ", company_name.lower())
    tokens = [tok for tok in cleaned.split() if tok and tok not in COMPANY_STOPWORDS]
    return " ".join(tokens) if tokens else re.sub(r"\s+", " ", cleaned).strip()


def normalize_phone_e164(phone: str | None, default_region: str = "US") -> str | None:
    """Standardize valid/complete phone strings to E.164; return None for truncated/invalid phones."""
    if not phone:
        return None
    raw = normalize_whitespace(phone)
    digits = re.sub(r"\D", "", raw)
    # Guard against truncated partial phone fragments (e.g., "+1-312-555-01" -> 8 digits)
    if len(digits) < 10:
        return None
    try:
        parsed = phonenumbers.parse(raw, None if raw.startswith("+") else default_region)
        formatted = phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)
        e164_digits = re.sub(r"\D", "", formatted)
        if len(e164_digits) < 10:
            return None
        return formatted
    except phonenumbers.NumberParseException:
        if len(digits) == 10 and default_region == "US":
            return f"+1{digits}"
        return f"+{digits}" if raw.startswith("+") else None


def canonicalize_title(raw_title: str | None) -> tuple[str | None, SeniorityLevel]:
    """Map noisy CRM job titles to canonical titles and seniority bands."""
    cleaned = normalize_whitespace(raw_title)
    if not cleaned:
        return None, "Unknown"

    for pattern, canonical, seniority in TITLE_CANONICAL_RULES:
        if pattern.match(cleaned):
            return canonical, seniority

    lower = cleaned.lower()
    expanded = re.sub(r"\bsr\.?\b", "Senior", cleaned, flags=re.IGNORECASE)
    expanded = re.sub(r"\bjr\.?\b", "Junior", expanded, flags=re.IGNORECASE)
    expanded = re.sub(r"\bvp\b", "Vice President", expanded, flags=re.IGNORECASE)

    if any(k in lower for k in ("chief ", "ceo", "cfo", "cto", "coo", "cro", "cio", "ciso")):
        seniority: SeniorityLevel = "C-Level"
    elif "vice president" in lower or re.search(r"\bvp\b", lower):
        seniority = "VP"
    elif "director" in lower or "head of" in lower:
        seniority = "Director"
    elif "manager" in lower or "lead" in lower:
        seniority = "Manager"
    else:
        seniority = "IC"

    return expanded, seniority


def normalize_raw_record(record: RawCRMRecord) -> CanonicalContact:
    """Convert a RawCRMRecord from Salesforce or HubSpot into a CanonicalContact."""
    payload: dict[str, Any] = record.raw_payload

    if record.source_system == "salesforce":
        first = normalize_whitespace(payload.get("FirstName"))
        last = normalize_whitespace(payload.get("LastName"))
        full_name = normalize_whitespace(payload.get("FullName") or f"{first} {last}")
        email = normalize_email(payload.get("Email"))
        raw_phone = payload.get("Phone") or payload.get("MobilePhone")
        raw_title = normalize_whitespace(payload.get("Title")) or None
        company_name = normalize_whitespace(payload.get("AccountName") or payload.get("Company")) or None
        company_domain = normalize_domain(payload.get("AccountDomain"), email=email)
    else:
        first = normalize_whitespace(payload.get("firstname"))
        last = normalize_whitespace(payload.get("lastname"))
        full_name = normalize_whitespace(payload.get("fullname") or f"{first} {last}")
        email = normalize_email(payload.get("email"))
        raw_phone = payload.get("phone") or payload.get("mobilephone")
        raw_title = normalize_whitespace(payload.get("jobtitle") or payload.get("title")) or None
        company_name = normalize_whitespace(payload.get("company")) or None
        company_domain = normalize_domain(payload.get("company_domain"), email=email)

    norm_name = normalize_person_name(full_name)
    canonical_title, seniority = canonicalize_title(raw_title)
    source_links = {record.source_system: record.source_record_id}

    return CanonicalContact(
        contact_id=deterministic_contact_id(source_links),
        full_name=full_name or email or record.source_record_id,
        normalized_name=norm_name,
        primary_email=email,
        secondary_emails=[],
        is_shared_inbox=is_shared_inbox_email(email),
        phone_e164=normalize_phone_e164(raw_phone),
        raw_title=raw_title,
        canonical_title=canonical_title,
        seniority=seniority,
        company_name=company_name,
        company_domain=company_domain,
        source_links=source_links,
        last_updated_at=record.updated_at,
    )
