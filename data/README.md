# Synthetic Data (`data/`)

This directory holds a self-contained, 100% fictional B2B CRM dataset generated deterministically by [`scripts/generate_data.py`](../scripts/generate_data.py).

## Files

| File | Description |
| :--- | :--- |
| `raw/salesforce_export.json` | 10 B2B accounts, 15 opportunities, and 15 baseline contacts using Salesforce schema (`Id`, `FirstName`, `LastName`, `Email`, `Title`, `Phone`, `AccountId`, `AccountName`, `AccountDomain`, `LastModifiedDate`) |
| `raw/hubspot_export.json` | 10 companies, 15 deals, and 14 baseline contacts using HubSpot schema (`hs_object_id`, `firstname`, `lastname`, `email`, `jobtitle`, `phone`, `company`, `company_domain`, `hs_lastmodifieddate`) |
| `raw/activities.json` | 20 unstructured evidence records (`email`, `call_transcript`, `meeting_note`, `badge_scan`) referencing accounts, contacts, job changes, and titles |
| `raw/delta_batch.json` | 4 post-`T1` (`2026-11-15T18:00:00Z`) updates/inserts used by [`scripts/demo_incremental.py`](../scripts/demo_incremental.py) for Run 2 incremental sync |
| `seed_manifest.json` | Ground-truth labels and source IDs for all mandatory edge cases |

## Regenerating Data

```bash
python scripts/generate_data.py --seed 42
```

## Adding Your Own Test Cases

To inject custom contacts or conflicts in the exact format expected by `FileCRMConnectorAdapter`:

1. **Salesforce contact (`raw/salesforce_export.json` -> `contacts` array):**
   ```json
   {
     "Id": "003SF000099",
     "FirstName": "Jordan",
     "LastName": "Hayes",
     "Email": "j.hayes@northwindlogistics.io",
     "Title": "VP of Operations",
     "Phone": "+1-415-555-0199",
     "AccountId": "001SF000001",
     "AccountName": "Northwind Logistics",
     "AccountDomain": "northwindlogistics.io",
     "LastModifiedDate": "2026-11-18T10:00:00Z"
   }
   ```
2. **HubSpot contact (`raw/hubspot_export.json` -> `contacts` array):**
   ```json
   {
     "hs_object_id": "hs-9099",
     "firstname": "Jordan",
     "lastname": "Hayes",
     "email": "j.hayes@northwindlogistics.io",
     "jobtitle": "Vice President, Operations",
     "phone": "415-555-0199",
     "company": "Northwind Logistics",
     "company_domain": "northwindlogistics.io",
     "hs_lastmodifieddate": "2026-11-19T12:00:00Z"
   }
   ```
3. **Supporting unstructured activity (`raw/activities.json`):**
   ```json
   {
     "activity_id": "act-099",
     "type": "email",
     "timestamp": "2026-11-19T09:00:00Z",
     "account_name": "Northwind Logistics",
     "participants": ["Jordan Hayes", "j.hayes@northwindlogistics.io"],
     "subject": "Rollout alignment",
     "snippet": "Jordan Hayes confirmed his formal title is Vice President of Operations."
   }
   ```

Run `python -m backend.app.pipeline.sync_engine --dry-run --mock-llm` or click **Run Dry-Run Preview** in the UI to inspect the exact resulting field diffs before committing.
