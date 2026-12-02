"""Deterministic synthetic B2B CRM dataset generator.

Generates 10 fictional B2B customer accounts, ~29 baseline contacts across
Salesforce and HubSpot schemas, 15 opportunities/deals, 20 unstructured activity
records, 4 incremental delta mutations, and a ground-truth seed_manifest.json.

Usage:
    python scripts/generate_data.py --seed 42
"""

from __future__ import annotations

import argparse
import json
import random
from pathlib import Path
from typing import Any

from faker import Faker

ROOT_DIR = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT_DIR / "data" / "raw"
MANIFEST_PATH = ROOT_DIR / "data" / "seed_manifest.json"

T1_CUTOFF = "2026-11-15T18:00:00Z"

ACCOUNTS: list[dict[str, Any]] = [
    {
        "sf_id": "001SF000001",
        "hs_id": "hs-comp-001",
        "name": "Northwind Logistics",
        "domain": "northwindlogistics.io",
        "industry": "Supply Chain & Logistics",
        "tier": "Tier 1",
        "owner": "Maya Lin",
        "arr": 185000,
    },
    {
        "sf_id": "001SF000002",
        "hs_id": "hs-comp-002",
        "name": "Vandelay Systems",
        "domain": "vandelaysystems.com",
        "industry": "Enterprise Industrial Software",
        "tier": "Tier 1",
        "owner": "Maya Lin",
        "arr": 140000,
    },
    {
        "sf_id": "001SF000003",
        "hs_id": "hs-comp-003",
        "name": "Aperture Analytics",
        "domain": "aperture-analytics.io",
        "industry": "Data & BI SaaS",
        "tier": "Tier 2",
        "owner": "Jordan Vance",
        "arr": 95000,
    },
    {
        "sf_id": "001SF000004",
        "hs_id": "hs-comp-004",
        "name": "Solis Energy",
        "domain": "solisenergy.com",
        "industry": "CleanTech & Renewables",
        "tier": "Tier 1",
        "owner": "Jordan Vance",
        "arr": 210000,
    },
    {
        "sf_id": "001SF000005",
        "hs_id": "hs-comp-005",
        "name": "Cobalt Freight",
        "domain": "cobaltfreight.com",
        "industry": "Freight & Fleet Management",
        "tier": "Tier 2",
        "owner": "Samir Rao",
        "arr": 82000,
    },
    {
        "sf_id": "001SF000006",
        "hs_id": "hs-comp-006",
        "name": "Kestrel Bio",
        "domain": "kestrelbio.io",
        "industry": "Biotech & Genomics",
        "tier": "Tier 1",
        "owner": "Samir Rao",
        "arr": 165000,
    },
    {
        "sf_id": "001SF000007",
        "hs_id": "hs-comp-007",
        "name": "Harborline Retail",
        "domain": "harborlineretail.com",
        "industry": "Omnichannel Commerce",
        "tier": "Tier 2",
        "owner": "Maya Lin",
        "arr": 74000,
    },
    {
        "sf_id": "001SF000008",
        "hs_id": "hs-comp-008",
        "name": "Foundry Robotics",
        "domain": "foundryrobotics.ai",
        "industry": "Warehouse Automation",
        "tier": "Tier 1",
        "owner": "Jordan Vance",
        "arr": 195000,
    },
    {
        "sf_id": "001SF000009",
        "hs_id": "hs-comp-009",
        "name": "Stratos Cloud",
        "domain": "stratoscloud.io",
        "industry": "Cloud Infrastructure",
        "tier": "Tier 1",
        "owner": "Samir Rao",
        "arr": 230000,
    },
    {
        "sf_id": "001SF000010",
        "hs_id": "hs-comp-010",
        "name": "Meridian Health",
        "domain": "meridianhealth.org",
        "industry": "Healthcare Technology",
        "tier": "Tier 2",
        "owner": "Maya Lin",
        "arr": 115000,
    },
]


def _build_accounts_and_deals(rng: random.Random) -> tuple[
    list[dict[str, Any]],
    list[dict[str, Any]],
    list[dict[str, Any]],
    list[dict[str, Any]],
]:
    sf_accounts = [
        {
            "Id": acc["sf_id"],
            "Name": acc["name"],
            "Website": f"https://{acc['domain']}",
            "Domain": acc["domain"],
            "Industry": acc["industry"],
            "AccountTier": acc["tier"],
            "OwnerName": acc["owner"],
            "AnnualRevenue": acc["arr"],
            "LastModifiedDate": "2026-11-01T08:00:00Z",
        }
        for acc in ACCOUNTS
    ]
    hs_companies = [
        {
            "hs_object_id": acc["hs_id"],
            "name": acc["name"],
            "domain": acc["domain"],
            "industry": acc["industry"],
            "account_tier": acc["tier"],
            "hubspot_owner": acc["owner"],
            "annualrevenue": acc["arr"],
            "hs_lastmodifieddate": "2026-11-01T08:00:00Z",
        }
        for acc in ACCOUNTS
    ]

    stages = ["Discovery", "Demo", "Proposal", "Legal Review", "Closed Won"]
    sf_opportunities: list[dict[str, Any]] = []
    hs_deals: list[dict[str, Any]] = []

    deal_specs = [
        ("Northwind Enterprise Platform Expansion", 0, "003SF000001", "hs-1001", 125000, "Proposal"),
        ("Northwind Fleet Telemetry Add-on", 0, "003SF000010", "hs-1009", 60000, "Demo"),
        ("Vandelay Core Renewal FY27", 1, "003SF000011", "hs-1010", 140000, "Legal Review"),
        ("Aperture BI Seat Expansion", 2, "003SF000002", "hs-1002", 48000, "Discovery"),
        ("Aperture Data Connectors Pilot", 2, "003SF000003", "hs-1002", 47000, "Demo"),
        ("Solis Grid Analytics Suite", 3, "003SF000005", None, 130000, "Proposal"),
        ("Solis Finance Automation", 3, "003SF000013", None, 80000, "Closed Won"),
        ("Cobalt Dispatch AI Pilot", 4, "003SF000006", "hs-1005", 82000, "Discovery"),
        ("Kestrel Lab Compliance Workflow", 5, "003SF000007", "hs-1006", 110000, "Proposal"),
        ("Kestrel Clinical Ops License", 5, None, "hs-1013", 55000, "Demo"),
        ("Harborline POS Sync Rollout", 6, "003SF000009", "hs-1008", 74000, "Legal Review"),
        ("Foundry Warehouse Fleet Copilot", 7, "003SF000008", "hs-1007", 195000, "Proposal"),
        ("Stratos Multi-Region Upgrade", 8, "003SF000004", "hs-1003", 160000, "Legal Review"),
        ("Stratos DevSecOps Tier", 8, None, "hs-1011", 70000, "Discovery"),
        ("Meridian Patient Intake Portal", 9, "003SF000012", "hs-1004", 115000, rng.choice(stages)),
    ]

    for idx, (name, acc_idx, sf_cid, hs_cid, amount, stage) in enumerate(deal_specs, start=1):
        acc = ACCOUNTS[acc_idx]
        sf_opportunities.append(
            {
                "Id": f"006SF{idx:06d}",
                "Name": name,
                "AccountId": acc["sf_id"],
                "AccountName": acc["name"],
                "PrimaryContactId": sf_cid,
                "StageName": stage,
                "Amount": amount,
                "CloseDate": f"2026-12-{10 + (idx % 18):02d}",
                "LastModifiedDate": f"2026-11-{(idx % 14) + 1:02d}T12:00:00Z",
            }
        )
        hs_deals.append(
            {
                "hs_object_id": f"hs-deal-{idx:03d}",
                "dealname": name,
                "associatedcompanyid": acc["hs_id"],
                "company": acc["name"],
                "associated_contact_id": hs_cid,
                "dealstage": stage.lower().replace(" ", "_"),
                "amount": amount,
                "closedate": f"2026-12-{10 + (idx % 18):02d}T23:59:59Z",
                "hs_lastmodifieddate": f"2026-11-{(idx % 14) + 1:02d}T12:00:00Z",
            }
        )

    return sf_accounts, hs_companies, sf_opportunities, hs_deals


def generate_dataset(seed: int = 42) -> dict[str, Any]:
    """Build deterministic CRM exports, activity logs, delta patch, and manifest."""
    faker = Faker()
    faker.seed_instance(seed)
    rng = random.Random(seed)

    sf_accounts, hs_companies, sf_opportunities, hs_deals = _build_accounts_and_deals(rng)

    # Curated + Faker baseline contacts (15 Salesforce + 14 HubSpot = 29 baseline records)
    faker_first_1 = faker.first_name()
    faker_last_1 = faker.last_name()
    faker_email_1 = f"{faker_first_1.lower()}.{faker_last_1.lower()}@vandelaysystems.com"

    faker_first_2 = faker.first_name()
    faker_last_2 = faker.last_name()
    faker_email_2 = f"{faker_first_2.lower()}.{faker_last_2.lower()}@harborlineretail.com"

    sf_contacts: list[dict[str, Any]] = [
        # Edge Case 1: Job Hopper (Newer Salesforce record)
        {
            "Id": "003SF000001",
            "FirstName": "Elena",
            "LastName": "Rostova",
            "Email": "erostova@northwindlogistics.io",
            "Title": "VP of Operations",
            "Phone": "+1 (415) 555-0142",
            "MobilePhone": "+1-415-555-0142",
            "AccountId": "001SF000001",
            "AccountName": "Northwind Logistics",
            "AccountDomain": "northwindlogistics.io",
            "Department": "Operations",
            "LastModifiedDate": "2026-11-12T16:40:00Z",
        },
        # Edge Case 2: Shared Inbox Trap (Salesforce #1)
        {
            "Id": "003SF000002",
            "FirstName": "Marcus",
            "LastName": "Vance",
            "Email": "sales@aperture-analytics.io",
            "Title": "Account Executive",
            "Phone": "+1-212-555-0110",
            "MobilePhone": None,
            "AccountId": "001SF000003",
            "AccountName": "Aperture Analytics",
            "AccountDomain": "aperture-analytics.io",
            "Department": "Sales",
            "LastModifiedDate": "2026-11-10T11:00:00Z",
        },
        # Edge Case 2: Shared Inbox Trap (Salesforce #2)
        {
            "Id": "003SF000003",
            "FirstName": "Devon",
            "LastName": "Brooks",
            "Email": "sales@aperture-analytics.io",
            "Title": "Business Development Lead",
            "Phone": "+1-212-555-0112",
            "MobilePhone": None,
            "AccountId": "001SF000003",
            "AccountName": "Aperture Analytics",
            "AccountDomain": "aperture-analytics.io",
            "Department": "Business Development",
            "LastModifiedDate": "2026-11-11T14:20:00Z",
        },
        # Edge Case 3: Three-Way Title Mess (Salesforce)
        {
            "Id": "003SF000004",
            "FirstName": "Julian",
            "LastName": "Mercer",
            "Email": "j.mercer@stratoscloud.io",
            "Title": "VP Sales",
            "Phone": "+1 650 555 0198",
            "MobilePhone": None,
            "AccountId": "001SF000009",
            "AccountName": "Stratos Cloud",
            "AccountDomain": "stratoscloud.io",
            "Department": "Revenue",
            "LastModifiedDate": "2026-11-08T10:00:00Z",
        },
        # Edge Case 4: Same-Name Collision (Negative Case #1)
        {
            "Id": "003SF000005",
            "FirstName": "David",
            "LastName": "Chen",
            "Email": "d.chen@solisenergy.com",
            "Title": "Director of Procurement",
            "Phone": "+1-512-555-0133",
            "MobilePhone": None,
            "AccountId": "001SF000004",
            "AccountName": "Solis Energy",
            "AccountDomain": "solisenergy.com",
            "Department": "Procurement",
            "LastModifiedDate": "2026-11-09T08:30:00Z",
        },
        # Edge Case 5: Ambiguous Partial Match (HITL)
        {
            "Id": "003SF000006",
            "FirstName": "S. K.",
            "LastName": "Patel",
            "Email": None,
            "Title": "Supply Chain Lead",
            "Phone": "+1-312-555-01",
            "MobilePhone": None,
            "AccountId": "001SF000005",
            "AccountName": "Cobalt Freight",
            "AccountDomain": "cobaltfreight.com",
            "Department": "Supply Chain",
            "LastModifiedDate": "2026-11-06T09:00:00Z",
        },
        # Clean/Messy Merge: Nickname + personal/alias email + exact phone
        {
            "Id": "003SF000007",
            "FirstName": "Robert",
            "LastName": "Alvarez",
            "Email": "r.alvarez@kestrelbio.io",
            "Title": "Director of IT",
            "Phone": "+1-617-555-0174",
            "MobilePhone": None,
            "AccountId": "001SF000006",
            "AccountName": "Kestrel Bio",
            "AccountDomain": "kestrelbio.io",
            "Department": "IT",
            "LastModifiedDate": "2026-11-07T13:15:00Z",
        },
        # Clean/Messy Merge: Typo in First Name + matching email/phone
        {
            "Id": "003SF000008",
            "FirstName": "Katrina",
            "LastName": "Lindqvist",
            "Email": "katrina.lindqvist@foundryrobotics.ai",
            "Title": "Head of Engineering",
            "Phone": "+1-408-555-0162",
            "MobilePhone": None,
            "AccountId": "001SF000008",
            "AccountName": "Foundry Robotics",
            "AccountDomain": "foundryrobotics.ai",
            "Department": "Engineering",
            "LastModifiedDate": "2026-11-05T10:45:00Z",
        },
        # Clean/Messy Merge: International +91 E.164 phone format + minor title variant
        {
            "Id": "003SF000009",
            "FirstName": "Ananya",
            "LastName": "Deshmukh",
            "Email": "ananya.d@harborlineretail.com",
            "Title": "Senior Product Manager",
            "Phone": "+91 98201 44510",
            "MobilePhone": None,
            "AccountId": "001SF000007",
            "AccountName": "Harborline Retail",
            "AccountDomain": "harborlineretail.com",
            "Department": "Product",
            "LastModifiedDate": "2026-11-10T06:30:00Z",
        },
        # Identical NO_OP / Fast-path Merge
        {
            "Id": "003SF000010",
            "FirstName": "Liam",
            "LastName": "O'Connor",
            "Email": "liam.oconnor@northwindlogistics.io",
            "Title": "Chief Revenue Officer",
            "Phone": "+1-415-555-0155",
            "MobilePhone": None,
            "AccountId": "001SF000001",
            "AccountName": "Northwind Logistics",
            "AccountDomain": "northwindlogistics.io",
            "Department": "Executive",
            "LastModifiedDate": "2026-11-04T15:00:00Z",
        },
        # Title variant (Sr. Account Executive vs Senior Account Executive)
        {
            "Id": "003SF000011",
            "FirstName": "Hannah",
            "LastName": "Park",
            "Email": "hannah.park@vandelaysystems.com",
            "Title": "Sr. Account Executive",
            "Phone": "+1-206-555-0129",
            "MobilePhone": None,
            "AccountId": "001SF000002",
            "AccountName": "Vandelay Systems",
            "AccountDomain": "vandelaysystems.com",
            "Department": "Sales",
            "LastModifiedDate": "2026-11-03T12:10:00Z",
        },
        # Baseline SF-only contact (updated later in Delta Batch!)
        {
            "Id": "003SF000012",
            "FirstName": "Mateo",
            "LastName": "Silva",
            "Email": "msilva@meridianhealth.org",
            "Title": "IT Director",
            "Phone": None,
            "MobilePhone": None,
            "AccountId": "001SF000010",
            "AccountName": "Meridian Health",
            "AccountDomain": "meridianhealth.org",
            "Department": "IT",
            "LastModifiedDate": "2026-11-02T17:00:00Z",
        },
        # Baseline SF-only contact (CREATE)
        {
            "Id": "003SF000013",
            "FirstName": "Nadia",
            "LastName": "Al-Mansoor",
            "Email": "nadia@solisenergy.com",
            "Title": "VP of Finance",
            "Phone": "+1-512-555-0149",
            "MobilePhone": None,
            "AccountId": "001SF000004",
            "AccountName": "Solis Energy",
            "AccountDomain": "solisenergy.com",
            "Department": "Finance",
            "LastModifiedDate": "2026-11-01T09:40:00Z",
        },
        # Faker-generated overlapping contact
        {
            "Id": "003SF000014",
            "FirstName": faker_first_1,
            "LastName": faker_last_1,
            "Email": faker_email_1,
            "Title": "Systems Architect",
            "Phone": "+1-206-555-0184",
            "MobilePhone": None,
            "AccountId": "001SF000002",
            "AccountName": "Vandelay Systems",
            "AccountDomain": "vandelaysystems.com",
            "Department": "Engineering",
            "LastModifiedDate": "2026-11-05T16:10:00Z",
        },
        # Faker-generated SF-only contact
        {
            "Id": "003SF000015",
            "FirstName": faker_first_2,
            "LastName": faker_last_2,
            "Email": faker_email_2,
            "Title": "Merchandising Director",
            "Phone": "+1-310-555-0192",
            "MobilePhone": None,
            "AccountId": "001SF000007",
            "AccountName": "Harborline Retail",
            "AccountDomain": "harborlineretail.com",
            "Department": "Merchandising",
            "LastModifiedDate": "2026-11-04T11:25:00Z",
        },
    ]

    hs_contacts: list[dict[str, Any]] = [
        # Edge Case 1: Job Hopper (Older HubSpot record)
        {
            "hs_object_id": "hs-1001",
            "firstname": "Elena",
            "lastname": "Rostova",
            "email": "elena.rostova@vandelaysystems.com",
            "jobtitle": "Director of Operations",
            "phone": "+1-415-555-0142",
            "mobilephone": None,
            "associatedcompanyid": "hs-comp-002",
            "company": "Vandelay Systems",
            "company_domain": "vandelaysystems.com",
            "lifecyclestage": "customer",
            "hs_lastmodifieddate": "2026-10-05T09:15:00Z",
        },
        # Edge Case 2: Shared Inbox Trap (HubSpot #2)
        {
            "hs_object_id": "hs-1002",
            "firstname": "Priya",
            "lastname": "Nair",
            "email": "sales@aperture-analytics.io",
            "jobtitle": "Sales Operations Manager",
            "phone": "+1-212-555-0111",
            "mobilephone": None,
            "associatedcompanyid": "hs-comp-003",
            "company": "Aperture Analytics",
            "company_domain": "aperture-analytics.io",
            "lifecyclestage": "opportunity",
            "hs_lastmodifieddate": "2026-11-11T10:00:00Z",
        },
        # Edge Case 3: Three-Way Title Mess (HubSpot)
        {
            "hs_object_id": "hs-1003",
            "firstname": "Julian",
            "lastname": "Mercer",
            "email": "j.mercer@stratoscloud.io",
            "jobtitle": "Vice President of Sales",
            "phone": "650-555-0198",
            "mobilephone": None,
            "associatedcompanyid": "hs-comp-009",
            "company": "Stratos Cloud",
            "company_domain": "stratoscloud.io",
            "lifecyclestage": "opportunity",
            "hs_lastmodifieddate": "2026-11-14T15:30:00Z",
        },
        # Edge Case 4: Same-Name Collision (Negative Case #2)
        {
            "hs_object_id": "hs-1004",
            "firstname": "David",
            "lastname": "Chen",
            "email": "david.chen@meridianhealth.org",
            "jobtitle": "IT Security Manager",
            "phone": "+1-617-555-0188",
            "mobilephone": None,
            "associatedcompanyid": "hs-comp-010",
            "company": "Meridian Health",
            "company_domain": "meridianhealth.org",
            "lifecyclestage": "lead",
            "hs_lastmodifieddate": "2026-11-09T11:20:00Z",
        },
        # Edge Case 5: Ambiguous Partial Match (HITL)
        {
            "hs_object_id": "hs-1005",
            "firstname": "Sanjay",
            "lastname": "Patel",
            "email": "sanjay@cobaltfreight.com",
            "jobtitle": "Director of Supply Chain",
            "phone": "+1-312-555-0189",
            "mobilephone": None,
            "associatedcompanyid": "hs-comp-005",
            "company": "Cobalt Freight Systems",
            "company_domain": "cobaltfreight.com",
            "lifecyclestage": "opportunity",
            "hs_lastmodifieddate": "2026-11-09T12:15:00Z",
        },
        # Nickname + Phone Match (Bob vs Robert Alvarez)
        {
            "hs_object_id": "hs-1006",
            "firstname": "Bob",
            "lastname": "Alvarez",
            "email": "bob.alvarez@kestrelbio.io",
            "jobtitle": "Director, Information Technology",
            "phone": "+1 617 555 0174",
            "mobilephone": None,
            "associatedcompanyid": "hs-comp-006",
            "company": "Kestrel Bio",
            "company_domain": "kestrelbio.io",
            "lifecyclestage": "opportunity",
            "hs_lastmodifieddate": "2026-11-12T10:00:00Z",
        },
        # Typo in First Name + Email Match (Katarina vs Katrina)
        {
            "hs_object_id": "hs-1007",
            "firstname": "Katarina",
            "lastname": "Lindqvist",
            "email": "katrina.lindqvist@foundryrobotics.ai",
            "jobtitle": "Head of Engineering",
            "phone": "408-555-0162",
            "mobilephone": None,
            "associatedcompanyid": "hs-comp-008",
            "company": "Foundry Robotics",
            "company_domain": "foundryrobotics.ai",
            "lifecyclestage": "customer",
            "hs_lastmodifieddate": "2026-11-08T14:00:00Z",
        },
        # International Phone Format + Title Variant
        {
            "hs_object_id": "hs-1008",
            "firstname": "Ananya",
            "lastname": "Deshmukh",
            "email": "ananya.d@harborlineretail.com",
            "jobtitle": "Sr. Product Manager",
            "phone": "+919820144510",
            "mobilephone": None,
            "associatedcompanyid": "hs-comp-007",
            "company": "Harborline Retail",
            "company_domain": "harborlineretail.com",
            "lifecyclestage": "opportunity",
            "hs_lastmodifieddate": "2026-11-11T09:00:00Z",
        },
        # Clean Exact Match
        {
            "hs_object_id": "hs-1009",
            "firstname": "Liam",
            "lastname": "O'Connor",
            "email": "liam.oconnor@northwindlogistics.io",
            "jobtitle": "Chief Revenue Officer",
            "phone": "+1-415-555-0155",
            "mobilephone": None,
            "associatedcompanyid": "hs-comp-001",
            "company": "Northwind Logistics",
            "company_domain": "northwindlogistics.io",
            "lifecyclestage": "customer",
            "hs_lastmodifieddate": "2026-11-04T15:00:00Z",
        },
        # Title Expansion (Senior Account Executive vs Sr. Account Executive)
        {
            "hs_object_id": "hs-1010",
            "firstname": "Hannah",
            "lastname": "Park",
            "email": "hannah.park@vandelaysystems.com",
            "jobtitle": "Senior Account Executive",
            "phone": "+1-206-555-0129",
            "mobilephone": None,
            "associatedcompanyid": "hs-comp-002",
            "company": "Vandelay Systems",
            "company_domain": "vandelaysystems.com",
            "lifecyclestage": "customer",
            "hs_lastmodifieddate": "2026-11-13T16:00:00Z",
        },
        # Baseline HS-only Contact (updated later in Delta Batch!)
        {
            "hs_object_id": "hs-1011",
            "firstname": "Clara",
            "lastname": "Oswald",
            "email": "clara.oswald@stratoscloud.io",
            "jobtitle": "Cloud Architect",
            "phone": "+1-650-555-0121",
            "mobilephone": None,
            "associatedcompanyid": "hs-comp-009",
            "company": "Stratos Cloud",
            "company_domain": "stratoscloud.io",
            "lifecyclestage": "lead",
            "hs_lastmodifieddate": "2026-11-02T14:00:00Z",
        },
        # Baseline HS-only Contact (missing phone)
        {
            "hs_object_id": "hs-1012",
            "firstname": "Tarek",
            "lastname": "Mansour",
            "email": "tarek@foundryrobotics.ai",
            "jobtitle": "Robotics Ops Manager",
            "phone": None,
            "mobilephone": None,
            "associatedcompanyid": "hs-comp-008",
            "company": "Foundry Robotics",
            "company_domain": "foundryrobotics.ai",
            "lifecyclestage": "lead",
            "hs_lastmodifieddate": "2026-11-03T08:45:00Z",
        },
        # Single-person shared inbox (info@kestrelbio.io)
        {
            "hs_object_id": "hs-1013",
            "firstname": "Grace",
            "lastname": "Sato",
            "email": "info@kestrelbio.io",
            "jobtitle": "Procurement Coordinator",
            "phone": "+1-617-555-0191",
            "mobilephone": None,
            "associatedcompanyid": "hs-comp-006",
            "company": "Kestrel Bio",
            "company_domain": "kestrelbio.io",
            "lifecyclestage": "lead",
            "hs_lastmodifieddate": "2026-11-06T11:30:00Z",
        },
        # Faker-generated overlapping contact
        {
            "hs_object_id": "hs-1014",
            "firstname": faker_first_1,
            "lastname": faker_last_1,
            "email": faker_email_1.upper(),
            "jobtitle": "Principal Systems Architect",
            "phone": "206-555-0184",
            "mobilephone": None,
            "associatedcompanyid": "hs-comp-002",
            "company": "Vandelay Systems",
            "company_domain": "vandelaysystems.com",
            "lifecyclestage": "customer",
            "hs_lastmodifieddate": "2026-11-09T18:20:00Z",
        },
    ]

    # 20 Realistic Unstructured Activity Records
    activities: list[dict[str, Any]] = [
        {
            "activity_id": "act-001",
            "type": "email",
            "timestamp": "2026-11-11T11:05:00Z",
            "account_name": "Northwind Logistics",
            "participants": [
                "Elena Rostova",
                "erostova@northwindlogistics.io",
                "elena.rostova@vandelaysystems.com",
                "Maya Lin",
            ],
            "subject": "Re: Northwind Expansion Kickoff & New Contact Info",
            "snippet": (
                "Hi Maya - quick heads-up that I recently joined Northwind Logistics as "
                "VP of Operations after wrapping up my Director role at Vandelay Systems last month. "
                "Please update my contact email to erostova@northwindlogistics.io going forward."
            ),
        },
        {
            "activity_id": "act-002",
            "type": "call_transcript",
            "timestamp": "2026-11-12T15:30:00Z",
            "account_name": "Northwind Logistics",
            "participants": ["Maya Lin", "Elena Rostova", "Liam O'Connor"],
            "subject": "Northwind Q4 Platform Architecture Review",
            "snippet": (
                "Maya Lin: Welcome aboard at Northwind, Elena! "
                "Elena Rostova: Thanks Maya - having deployed your stack at Vandelay Systems, "
                "I want Liam and me to align Northwind Logistics on the same rollout timeline."
            ),
        },
        {
            "activity_id": "act-003",
            "type": "call_transcript",
            "timestamp": "2026-11-13T17:00:00Z",
            "account_name": "Stratos Cloud",
            "participants": ["Samir Rao", "Julian Mercer", "j.mercer@stratoscloud.io"],
            "subject": "Stratos Cloud Security & Pricing Sync",
            "snippet": (
                "Samir Rao: Thanks for making time today, Julian. "
                "Julian Mercer (Head of Sales, Stratos Cloud): Happy to review the Stratos Multi-Region Upgrade; "
                "my formal title on the order form is Vice President of Sales so legal can countersign Friday."
            ),
        },
        {
            "activity_id": "act-004",
            "type": "meeting_note",
            "timestamp": "2026-11-10T16:15:00Z",
            "account_name": "Aperture Analytics",
            "participants": ["Jordan Vance", "Marcus Vance", "Priya Nair", "sales@aperture-analytics.io"],
            "subject": "Aperture Discovery Recap",
            "snippet": (
                "Attended by Marcus Vance (AE) and Priya Nair (Sales Ops). Note: Aperture routes inbound "
                "vendor threads through sales@aperture-analytics.io, which multiple team members monitor."
            ),
        },
        {
            "activity_id": "act-005",
            "type": "email",
            "timestamp": "2026-11-11T14:45:00Z",
            "account_name": "Aperture Analytics",
            "participants": ["Devon Brooks", "sales@aperture-analytics.io", "Jordan Vance"],
            "subject": "Aperture Data Connectors Demo Slots",
            "snippet": (
                "Hi Jordan, Devon Brooks here from the Business Development team at Aperture Analytics "
                "replying from our shared sales@aperture-analytics.io alias. Can we schedule Thursday?"
            ),
        },
        {
            "activity_id": "act-006",
            "type": "email",
            "timestamp": "2026-11-08T10:15:00Z",
            "account_name": "Kestrel Bio",
            "participants": ["Samir Rao", "Robert Alvarez", "Bob Alvarez", "r.alvarez@kestrelbio.io"],
            "subject": "Kestrel Lab Compliance SSO Setup",
            "snippet": (
                "Hi Samir, Bob Alvarez (Robert Alvarez) from Kestrel IT here. Both r.alvarez@kestrelbio.io "
                "and bob.alvarez@kestrelbio.io deliver to my inbox; feel free to send the SOC2 packet to either."
            ),
        },
        {
            "activity_id": "act-007",
            "type": "meeting_note",
            "timestamp": "2026-11-08T14:30:00Z",
            "account_name": "Foundry Robotics",
            "participants": ["Jordan Vance", "Katrina Lindqvist", "katrina.lindqvist@foundryrobotics.ai"],
            "subject": "Foundry Robotics Pilot Architecture",
            "snippet": (
                "Met with Katrina Lindqvist (Head of Engineering at Foundry Robotics). "
                "Action item: Jordan to send edge telemetry API specs by Tuesday."
            ),
        },
        {
            "activity_id": "act-008",
            "type": "call_transcript",
            "timestamp": "2026-11-11T09:30:00Z",
            "account_name": "Harborline Retail",
            "participants": ["Maya Lin", "Ananya Deshmukh", "ananya.d@harborlineretail.com"],
            "subject": "Harborline POS Sync Milestone Check-in",
            "snippet": (
                "Ananya Deshmukh: We need Net 30 payment terms on the Harborline Retail amendment. "
                "Maya Lin: Confirmed, I will share the updated order form with legal today."
            ),
        },
        {
            "activity_id": "act-009",
            "type": "email",
            "timestamp": "2026-11-09T09:00:00Z",
            "account_name": "Solis Energy",
            "participants": ["Jordan Vance", "David Chen", "d.chen@solisenergy.com"],
            "subject": "Solis Grid Analytics Procurement Review",
            "snippet": (
                "Hi Jordan, David Chen in Procurement at Solis Energy. Please send the redlined MSA "
                "for our 36-month term length review."
            ),
        },
        {
            "activity_id": "act-010",
            "type": "badge_scan",
            "timestamp": "2026-11-09T11:00:00Z",
            "account_name": "Meridian Health",
            "participants": ["Maya Lin", "David Chen", "david.chen@meridianhealth.org"],
            "subject": "HealthTech Summit Booth Scan",
            "snippet": (
                "Badge scan at HealthTech Summit: David Chen, IT Security Manager at Meridian Health "
                "(david.chen@meridianhealth.org). Interested in HIPAA audit logging."
            ),
        },
        {
            "activity_id": "act-011",
            "type": "email",
            "timestamp": "2026-11-13T16:15:00Z",
            "account_name": "Vandelay Systems",
            "participants": ["Maya Lin", "Hannah Park", "hannah.park@vandelaysystems.com"],
            "subject": "Vandelay Core Renewal Pricing",
            "snippet": (
                "Hi Maya, Hannah Park (Senior Account Executive, Vandelay Systems) confirming we reviewed "
                "the auto-renewal clause and want to lock in pricing before Friday."
            ),
        },
        {
            "activity_id": "act-012",
            "type": "badge_scan",
            "timestamp": "2026-11-06T08:50:00Z",
            "account_name": "Cobalt Freight",
            "participants": ["Samir Rao", "S. K. Patel"],
            "subject": "FreightTech Expo Badge Scan",
            "snippet": (
                "Trade show badge scan was smudged: 'S. K. Patel, Supply Chain Lead, Cobalt Freight'. "
                "Email missing on card; phone cut off after +1-312-555-01."
            ),
        },
        {
            "activity_id": "act-013",
            "type": "call_transcript",
            "timestamp": "2026-11-04T15:30:00Z",
            "account_name": "Northwind Logistics",
            "participants": ["Maya Lin", "Liam O'Connor", "liam.oconnor@northwindlogistics.io"],
            "subject": "Executive Alignment Call",
            "snippet": (
                "Liam O'Connor (CRO, Northwind Logistics): Our fleet telemetry initiative is Tier 1 priority "
                "for Q1. Let's bring Elena in once she settles in."
            ),
        },
        {
            "activity_id": "act-014",
            "type": "meeting_note",
            "timestamp": "2026-11-02T17:20:00Z",
            "account_name": "Meridian Health",
            "participants": ["Maya Lin", "Mateo Silva", "msilva@meridianhealth.org"],
            "subject": "Meridian Intake Portal Technical Discovery",
            "snippet": (
                "Mateo Silva (IT Director, Meridian Health) walked through their FHIR gateway requirements. "
                "Follow-up: schedule architecture deep dive next week."
            ),
        },
        {
            "activity_id": "act-015",
            "type": "email",
            "timestamp": "2026-11-01T10:15:00Z",
            "account_name": "Solis Energy",
            "participants": ["Jordan Vance", "Nadia Al-Mansoor", "nadia@solisenergy.com"],
            "subject": "Solis Finance Automation Closed-Won Invoice",
            "snippet": (
                "Thanks Jordan - Nadia Al-Mansoor (VP of Finance) approved the order form with Net 30 "
                "invoicing instructions."
            ),
        },
        {
            "activity_id": "act-016",
            "type": "meeting_note",
            "timestamp": "2026-11-02T14:30:00Z",
            "account_name": "Stratos Cloud",
            "participants": ["Samir Rao", "Clara Oswald", "clara.oswald@stratoscloud.io"],
            "subject": "Stratos DevSecOps Kubernetes Workshop",
            "snippet": (
                "Clara Oswald led the Terraform + Kubernetes integration review for Stratos Cloud."
            ),
        },
        {
            "activity_id": "act-017",
            "type": "email",
            "timestamp": "2026-11-03T09:10:00Z",
            "account_name": "Foundry Robotics",
            "participants": ["Jordan Vance", "Tarek Mansour", "tarek@foundryrobotics.ai"],
            "subject": "Robotics Floor Wifi Coverage Notes",
            "snippet": (
                "FYI from Tarek Mansour (Robotics Ops Manager) - warehouse floor rollout begins December 1."
            ),
        },
        {
            "activity_id": "act-018",
            "type": "email",
            "timestamp": "2026-11-06T12:00:00Z",
            "account_name": "Kestrel Bio",
            "participants": ["Samir Rao", "Grace Sato", "info@kestrelbio.io"],
            "subject": "Vendor Onboarding Form - Kestrel Bio",
            "snippet": (
                "Hello Samir, Grace Sato here using info@kestrelbio.io for vendor procurement intake."
            ),
        },
        {
            "activity_id": "act-019",
            "type": "call_transcript",
            "timestamp": "2026-11-09T18:45:00Z",
            "account_name": "Vandelay Systems",
            "participants": ["Maya Lin", f"{faker_first_1} {faker_last_1}", faker_email_1],
            "subject": "Vandelay SSO & SCIM Rollout",
            "snippet": (
                f"{faker_first_1} {faker_last_1} confirmed SAML metadata exchange is complete for Vandelay Systems."
            ),
        },
        {
            "activity_id": "act-020",
            "type": "badge_scan",
            "timestamp": "2026-11-04T11:45:00Z",
            "account_name": "Harborline Retail",
            "participants": ["Maya Lin", f"{faker_first_2} {faker_last_2}", faker_email_2],
            "subject": "RetailOps Live Booth Follow-up",
            "snippet": (
                f"Hot lead from RetailOps Live: {faker_first_2} {faker_last_2} "
                f"(Merchandising Director, Harborline Retail)."
            ),
        },
    ]

    # Incremental Delta Batch (T2 > T1_CUTOFF) for Run 2 demonstration
    delta_batch: dict[str, Any] = {
        "cutoff_t1": T1_CUTOFF,
        "salesforce_updates": [
            # Delta 1: Existing Mateo Silva updated with phone + VP promotion
            {
                "Id": "003SF000012",
                "FirstName": "Mateo",
                "LastName": "Silva",
                "Email": "msilva@meridianhealth.org",
                "Title": "VP of IT",
                "Phone": "+1-617-555-0177",
                "MobilePhone": None,
                "AccountId": "001SF000010",
                "AccountName": "Meridian Health",
                "AccountDomain": "meridianhealth.org",
                "Department": "IT",
                "LastModifiedDate": "2026-11-16T09:15:00Z",
            },
            # Delta 2: Brand-new Salesforce contact
            {
                "Id": "003SF000016",
                "FirstName": "Victor",
                "LastName": "Alvarez",
                "Email": "victor.alvarez@kestrelbio.io",
                "Title": "Clinical Data Manager",
                "Phone": "+1-617-555-0199",
                "MobilePhone": None,
                "AccountId": "001SF000006",
                "AccountName": "Kestrel Bio",
                "AccountDomain": "kestrelbio.io",
                "Department": "Clinical Ops",
                "LastModifiedDate": "2026-11-16T10:45:00Z",
            },
        ],
        "hubspot_updates": [
            # Delta 3: New HubSpot contact matching updated Mateo Silva (title variant)
            {
                "hs_object_id": "hs-1015",
                "firstname": "Mateo",
                "lastname": "Silva",
                "email": "msilva@meridianhealth.org",
                "jobtitle": "Vice President, Information Technology",
                "phone": "617-555-0177",
                "mobilephone": None,
                "associatedcompanyid": "hs-comp-010",
                "company": "Meridian Health",
                "company_domain": "meridianhealth.org",
                "lifecyclestage": "opportunity",
                "hs_lastmodifieddate": "2026-11-16T09:30:00Z",
            },
            # Delta 4: Existing Clara Oswald promoted to Principal Cloud Architect
            {
                "hs_object_id": "hs-1011",
                "firstname": "Clara",
                "lastname": "Oswald",
                "email": "clara.oswald@stratoscloud.io",
                "jobtitle": "Principal Cloud Architect",
                "phone": "+1-650-555-0121",
                "mobilephone": None,
                "associatedcompanyid": "hs-comp-009",
                "company": "Stratos Cloud",
                "company_domain": "stratoscloud.io",
                "lifecyclestage": "opportunity",
                "hs_lastmodifieddate": "2026-11-16T11:20:00Z",
            },
        ],
    }

    sf_payload = {
        "source": "salesforce",
        "exported_at": T1_CUTOFF,
        "accounts": sf_accounts,
        "opportunities": sf_opportunities,
        "contacts": sf_contacts,
    }
    hs_payload = {
        "source": "hubspot",
        "exported_at": T1_CUTOFF,
        "companies": hs_companies,
        "deals": hs_deals,
        "contacts": hs_contacts,
    }

    manifest = {
        "seed": seed,
        "t1_cutoff": T1_CUTOFF,
        "counts": {
            "accounts": len(ACCOUNTS),
            "opportunities": len(sf_opportunities),
            "salesforce_contacts_baseline": len(sf_contacts),
            "hubspot_contacts_baseline": len(hs_contacts),
            "total_baseline_contacts": len(sf_contacts) + len(hs_contacts),
            "activities": len(activities),
            "delta_records": len(delta_batch["salesforce_updates"]) + len(delta_batch["hubspot_updates"]),
        },
        "mandatory_scenarios": [
            {
                "scenario_id": "job_hopper_evidence_backed",
                "description": "Elena Rostova moved from Vandelay Systems (HS older) to Northwind Logistics (SF newer) with email act-001.",
                "source_ids": {"salesforce": "003SF000001", "hubspot": "hs-1001"},
                "supporting_activity_ids": ["act-001", "act-002"],
                "expected_action": "AUTO_MERGE",
                "expected_company": "Northwind Logistics",
                "expected_email": "erostova@northwindlogistics.io",
            },
            {
                "scenario_id": "shared_inbox_trap",
                "description": "sales@aperture-analytics.io shared across Marcus Vance, Priya Nair, and Devon Brooks.",
                "source_ids": {"salesforce": ["003SF000002", "003SF000003"], "hubspot": ["hs-1002"]},
                "supporting_activity_ids": ["act-004", "act-005"],
                "expected_action": "FLAG_FOR_HUMAN",
            },
            {
                "scenario_id": "three_way_title_mess",
                "description": "Julian Mercer listed as 'VP Sales' (SF), 'Vice President of Sales' (HS), and 'Head of Sales' (act-003).",
                "source_ids": {"salesforce": "003SF000004", "hubspot": "hs-1003"},
                "supporting_activity_ids": ["act-003"],
                "expected_action": "AUTO_MERGE",
                "expected_canonical_title": "Vice President of Sales",
                "expected_seniority": "VP",
            },
            {
                "scenario_id": "same_name_collision_negative",
                "description": "Two distinct David Chen contacts at Solis Energy and Meridian Health with different emails/phones/activities.",
                "source_ids": {"salesforce": "003SF000005", "hubspot": "hs-1004"},
                "supporting_activity_ids": [],
                "expected_action": "KEEP_SEPARATE",
            },
            {
                "scenario_id": "ambiguous_partial_match_hitl",
                "description": "S. K. Patel (no email, truncated phone +1-312-555-01, Cobalt Freight) vs Sanjay Patel (sanjay@cobaltfreight.com, Cobalt Freight Systems).",
                "source_ids": {"salesforce": "003SF000006", "hubspot": "hs-1005"},
                "supporting_activity_ids": ["act-012"],
                "expected_action": "FLAG_FOR_HUMAN",
            },
            {
                "scenario_id": "nickname_and_alias_merge",
                "description": "Robert Alvarez (SF) vs Bob Alvarez (HS) sharing +1-617-555-0174 at Kestrel Bio + act-006 confirmation.",
                "source_ids": {"salesforce": "003SF000007", "hubspot": "hs-1006"},
                "supporting_activity_ids": ["act-006"],
                "expected_action": "AUTO_MERGE",
            },
            {
                "scenario_id": "typo_in_first_name_merge",
                "description": "Katrina Lindqvist (SF) vs Katarina Lindqvist (HS) sharing exact email and phone at Foundry Robotics.",
                "source_ids": {"salesforce": "003SF000008", "hubspot": "hs-1007"},
                "supporting_activity_ids": ["act-007"],
                "expected_action": "AUTO_MERGE",
            },
            {
                "scenario_id": "incremental_delta_batch",
                "description": "4 records modified/created after T1 (Mateo Silva SF update + HS match, Clara Oswald promotion, Victor Alvarez create).",
                "source_ids": {
                    "salesforce": ["003SF000012", "003SF000016"],
                    "hubspot": ["hs-1015", "hs-1011"],
                },
                "expected_run2_ingested": 4,
            },
        ],
    }

    return {
        "salesforce": sf_payload,
        "hubspot": hs_payload,
        "activities": activities,
        "delta_batch": delta_batch,
        "manifest": manifest,
    }


def write_generated_data(
    seed: int = 42,
    raw_dir: Path = RAW_DIR,
    manifest_path: Path = MANIFEST_PATH,
    include_delta_file: bool = True,
) -> dict[str, Any]:
    """Generate and write all JSON files under data/raw/ and data/seed_manifest.json."""
    raw_dir.mkdir(parents=True, exist_ok=True)
    manifest_path.parent.mkdir(parents=True, exist_ok=True)

    dataset = generate_dataset(seed=seed)

    (raw_dir / "salesforce_export.json").write_text(
        json.dumps(dataset["salesforce"], indent=2), encoding="utf-8"
    )
    (raw_dir / "hubspot_export.json").write_text(
        json.dumps(dataset["hubspot"], indent=2), encoding="utf-8"
    )
    (raw_dir / "activities.json").write_text(
        json.dumps(dataset["activities"], indent=2), encoding="utf-8"
    )
    if include_delta_file:
        (raw_dir / "delta_batch.json").write_text(
            json.dumps(dataset["delta_batch"], indent=2), encoding="utf-8"
        )
    manifest_path.write_text(
        json.dumps(dataset["manifest"], indent=2), encoding="utf-8"
    )
    return dataset["manifest"]


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate synthetic cross-CRM dataset.")
    parser.add_argument("--seed", type=int, default=42, help="Deterministic RNG/Faker seed.")
    parser.add_argument("--out-dir", type=Path, default=RAW_DIR, help="Output directory for raw JSON exports.")
    args = parser.parse_args()

    manifest = write_generated_data(seed=args.seed, raw_dir=args.out_dir)
    print(f"Generated deterministic dataset (seed={args.seed}) in {args.out_dir}")
    print(json.dumps(manifest["counts"], indent=2))


if __name__ == "__main__":
    main()
