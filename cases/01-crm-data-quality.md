# Case 01: CRM identity and data quality

**Status: in progress.** Seed and cleanup are measured. The portal baseline export, the merges and the repair steps are not run yet, so their figures are not shown.

Pellandry Software is fictional. All records are synthetic, built for this demo in a HubSpot developer test account. Nothing comes from a client.

## The problem

A mid-market CRM tends to have three problems that compound: duplicate records, missing required fields and inconsistent values. Routing, scoring and reporting inherit all three. A lead goes to the wrong rep because its duplicate holds the owner. A segment undercounts because half the records say "USA" and half say "United States".

## The approach

Six steps, in a fixed order. The order matters: values must be standardized before records can be matched, and nothing is merged before there is a backup and a written rule for which record survives.

| Step | What it does | State |
|---|---|---|
| 00 Back up | Read-only export of records, schema, associations, automations, forms and owners before anything changes | Built and tested against a mock. Not yet run against the test account |
| 01 Standardize | Normalize country, state, phone and job title with fixed rules | Done, measured |
| 02 Resolve identity | Match records in three tiers: merge automatically, send to human review, or ignore | Automatic tier and a guard against generic email domains are done. The review tier is in progress |
| 03 Survive and merge | A written rule decides the surviving record, then merge, with a snapshot first. Subsidiaries are linked, not merged | Planned and tested offline. Not executed |
| 04 Repair | Fix contact-to-company associations, hierarchy links and decayed contacts | In progress |
| 05 Prevent and monitor | Guard intake, report decay on a schedule, give the review queue an owner | In progress |

## The data set

| Object | Count |
|---|---|
| Companies | 60 |
| Contacts | 200 (185 linked to a company, 15 deliberate orphans on a shared mailbox domain) |
| Deals | 25 |

Planted defects, known by construction: 30 duplicate rows in 30 groups (email variants, nickname variants and phone matches with a last-name typo), 83 missing required cells out of 1,000, and 152 nonstandard cells.

## Results so far

| Metric | Before | After | Label |
|---|---|---|---|
| Nonstandard cells | 152 | 0 | Measured after the clean stage |
| Records scoring 100 on the record-quality score | not recorded | 118 of 200 | Measured, same run |
| Contacts after merge | 200 | 170 | Predicted, offline. Not executed |
| Duplicate rate | 15.0% | 0% | Predicted |
| Required-field completeness | 91.8% | 93.8% | Predicted |

Predicted figures come from running the same scoring logic over the seed data offline. They stay labeled predicted until the merge runs and the account is re-measured.

## Method notes

- **Define "good" first.** Required fields, canonical values and a written match policy come before any code.
- **Score every record and explain the score**, so the cleanup can be audited.
- **Merge conservatively.** A false negative costs a duplicate. A false positive destroys a record.
- **Gate every write.** The target portal is verified before each batch, and a merge needs an explicit flag. HubSpot merges cannot be reverted.

## What this shows

- Written, testable rules for a judgment-heavy task: what counts as the same person
- A safety model for working in a live CRM
- Measurement with labeled evidence: measured, predicted or third-party, never mixed

## Code

All of it runs against the developer test account or offline, never a real CRM.

- `scripts/step0_export.py`, `scripts/step0_analyze.py`: the read-only backup export and its analysis
- `scripts/dedupe.py`: standardization, match keys and record scoring
- `scripts/rebuild_pellandry.py`: seed, clean and merge commands for the test account, each with a dry run
- `scripts/merge_plan.py`: the offline merge plan and predicted metrics
- `seed-data/`: the synthetic companies, contacts and deals, plus the planted-defect ground truth
- `tests/`: hermetic tests (no network, no credentials). Run `python3 -m pytest -q tests` from the repo root

## Limits

The data is synthetic and the duplicates are planted, so detection rates say nothing about real-world precision. Real data needs a review queue for borderline matches. Completeness rises only about two points because most missing values cannot be recovered without an outside source such as enrichment (see [case 02](02-enrichment-waterfall/README.md)).
