# Optimate GTM portfolio

David Rutledge builds the systems behind go-to-market: CRM architecture and migrations, data quality, lead scoring and routing, and enrichment on HubSpot and Attio.

This repo shows eight working cases. Each one says what was built, what was measured and what is not done. The demo code for cases 01, 02, 03 and 06 is here so you can see how it is built. Cases 04, 07 and 08 are write-ups only, and the paid products and working scripts are kept in private repositories.

[Optimate GTM](https://optimategtm.com) · [LinkedIn](https://linkedin.com/in/david-m-rutledge)

## Start here

- **[Case 07, HubSpot to Attio migration](cases/07-attio-migration/README.md).** Scripted API migration tested across 11 tests up to 4,000 people and 1,200 companies: 0 mismatches, 0 duplicates after crash and resume, clean batch rollback.
- **[Case 04, HubSpot audit](cases/04-hubspot-audit/README.md).** One read-only pull of a HubSpot portal, scored two ways, with a [sample report](report-frame/samples/crm-identity_sample_v0.2.pdf) in the audit's report format.
- **[Case 03, lead routing in n8n](cases/03-n8n-routing/README.md).** Scoring, round-robin assignment and a write gate that fails closed, with code, tests, workflow exports and screenshots.

## The cases

| Case | What it solves | Tools | Status | In this repo |
|---|---|---|---|---|
| [01 CRM data quality](cases/01-crm-data-quality.md) | Duplicates, missing fields and inconsistent values feeding bad data into routing and reporting | HubSpot, Python | Partly run | Code, seed data, tests |
| [02 Enrichment waterfall](cases/02-enrichment-waterfall/README.md) | Filling company fields from a provider without paying twice or overwriting good data | Apollo API, Python | Paused | Code, tests |
| [03 n8n scoring and routing](cases/03-n8n-routing/README.md) | Getting a lead to the right owner with a decision you can audit | n8n, HubSpot, Node.js | Live demo | Code, workflows, tests |
| [04 HubSpot audit](cases/04-hubspot-audit/README.md) | Knowing whether a HubSpot portal is ready for scale and for AI | HubSpot API | Live demo | Write-up and sample report |
| [05 Enrichment-to-CRM routing](cases/05-enrichment-routing/README.md) | Writing an enriched lead into a live CRM without overwriting data or contacting the wrong person | Apollo, n8n, HubSpot | Docs only | Design write-up |
| [06 Clay enrichment](cases/06-clay-enrichment/README.md) | Finding a validated work email for each person on a list | Clay, Apollo, n8n | Live demo | Column spec, redacted results |
| [07 HubSpot to Attio migration](cases/07-attio-migration/README.md) | Moving CRM records to Attio at volume with plan fingerprints, read-backs and rollback | Attio API, HubSpot API, Python | Live demo | Write-up only |
| [08 Signal to Attio to Customer.io](cases/08-signal-to-attio-customerio/README.md) | Qualifying buyer signals and suppressing non-fit leads before anything reaches the CRM or lifecycle messaging | n8n, Attio API, Customer.io, PostHog | Live demo | Write-up only |

Status labels: **Live demo** ran against the demo portal or a real trial, with results shown. **Partly run** has measured parts and parts not yet run. **Paused** is built and not extended. **Docs only** shows the design without the build.

## Key results

- **01.** Seed and cleanup are measured on a synthetic CRM: 152 nonstandard cells before the clean stage, 0 after. The baseline export, merges and repairs are not run, so no before-and-after figures are shown for them.
- **02.** Script and 7 automated tests built. No results are published yet.
- **03.** 20 fixture leads match the expected results, backed by 25 automated tests. A dry run of all 20 and one real write ran on the demo portal. The 20-lead write batch is not run.
- **04.** Measured 2026-12-20: a run on the demo portal, which holds only synthetic records with planted defects, scored GTM readiness 2.65, AI data readiness 3.05 and pipeline health 2.65 on a 0 to 4 scale, and found 10 problem areas. It made 7,330 API calls with 0 skipped, and estimates 72 to 189 hours for 38 fixes. Calibration is not finished.
- **05.** Built, dry run clean, one write read back, inactive. The design is shown here.
- **06.** 30 of 32 rows got a valid email, for 20.5 credits and 64 actions.
- **07.** 4,000 of 4,000 people and 1,200 of 1,200 companies read back with 0 mismatches, 0 duplicates after a mid-run timeout and resume, and 0 rate-limit errors across 5,198 writes.
- **08.** 6 of 6 synthetic signals routed as designed: 3 written to Attio and Customer.io, 3 suppressed before any write, and 0 duplicates when the Tier 1 signal was replayed.

![Redacted results of the 32-row Clay run: row, match status, provider, validation](cases/06-clay-enrichment/screenshots/06-redacted-sample-rows.png)

## Repo layout

| Path | What |
|---|---|
| `cases/` | One write-up per case. Cases 02 and 03 also hold their code and tests |
| `scripts/` | Python, standard library only: standardization and matching, seed, clean and merge for the test account, a read-only portal export and its analysis, and a repo privacy check |
| `seed-data/` | Synthetic companies, contacts and deals, plus the planted-defect ground truth |
| `tests/` | 72 Python tests, hermetic: no network, no credentials. Case tests live with each case |
| `report-frame/samples/` | A sample report from the audit |

## Quick start

```
cp .env.example .env     # developer test account token and portal ID; never a real CRM
python3 -m pytest -q tests
python3 -m pytest -q cases/02-enrichment-waterfall/tests
node --test cases/03-n8n-routing/tests/routing.test.js cases/03-n8n-routing/tests/workflows.test.js
python3 scripts/rebuild_pellandry.py seed --dry-run
```

## About the data

The demo company is Pellandry Software, a fictional company in a HubSpot developer test account. Cases 01, 03 and 04 use only its synthetic records. Case 02 uses public company-level data. Case 06 is a real Clay trial run shown as counts only: no names, emails or domains. Nothing comes from client work.

## How the work is labeled

Every number in a case or report carries one label:

| Label | Meaning |
|---|---|
| **Measured** | Queried from the account, with the date |
| **Predicted** | Computed offline from the same code, not yet run live |
| **Third-party** | From a named source with a date. Not my result |
| **In progress** | Not yet available. No placeholder number is shown |

## Safety

- Credentials live in a gitignored `.env` and are never logged.
- The target portal is verified before every write. IDs of real CRMs go in `HUBSPOT_FORBIDDEN_PORTAL_IDS`.
- The portal export is read-only enforced in code: anything other than a read raises before it is sent.
- Merges are irreversible and need `--confirm-merge`.
- `scripts/sanitize_check.py` scans the repo against a private blocklist and private patterns and reports only counts and `file:line`, never the matched value.
- Demo emails use `.example.com`. Nothing here sends email.

## License

All rights reserved. This repository is published for viewing and evaluation only. See `LICENSE`.
