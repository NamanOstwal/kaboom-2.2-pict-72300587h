# Evaluation Suite (`eval/`)

Contains a 16-case benchmark covering clean/fuzzy merges, evidence-backed vs. unproven job hoppers, shared-inbox traps, negative same-name collisions, `NO_OP` idempotency revisions, and missing-field/seniority ambiguities.

## Running the Evaluation Harness

```bash
# Deterministic offline evaluation (runs with zero API keys)
python eval/run_eval.py --mock-llm

# Using configured .env LLM provider (falls back safely if no key is set)
python eval/run_eval.py

# Machine-readable JSON report
python eval/run_eval.py --json
```

## Case Breakdown (`eval_dataset.json`)

- **5 Clean & Fuzzy Auto-Merges (`eval-01`–`eval-05`)**: First-name typos, nicknames (`Bob` -> `Robert`), international `+91` vs local phone formats, 3-way title variants (`VP Sales` / `Vice President of Sales` / `Head of Sales`), and title expansions (`Sr. AE` -> `Senior Account Executive`).
- **2 Job-Hopper Transitions (`eval-06`–`eval-07`)**: One backed by email transition proof (`AUTO_MERGE` citing `act-ev-006`) and one missing phone/activity corroboration (`FLAG_FOR_HUMAN`).
- **3 Shared-Inbox Traps (`eval-08`–`eval-10`)**: `sales@`, `info@`, and `support@` shared across distinct individuals (`FLAG_FOR_HUMAN` safety check).
- **3 Negative / No-Op Cases (`eval-11`–`eval-13`)**: Two distinct same-name collisions (`David Chen`, `Rachel Kim` -> `KEEP_SEPARATE`) and one unchanged existing contact revision (`NO_OP`).
- **3 Low-Confidence / Missing-Field Ambiguities (`eval-14`–`eval-16`)**: Partial initials (`S. K. Patel` vs `Sanjay Patel`), unexplained seniority jump (`Account Executive` vs `VP of Engineering`), and conflicting channel pairs without corroboration (`FLAG_FOR_HUMAN`).
