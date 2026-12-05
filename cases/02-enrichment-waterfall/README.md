# Case 02: Enrichment waterfall (company fields)

**Status: paused.** The script and its tests are built. No results are published yet.

## The problem

Filling company fields from a data provider goes wrong in three ways: paying twice for the same company, overwriting good data with a worse guess, and spending past a budget nobody set.

## The approach

A small Apollo company-enrichment script that fills company-level fields only.

- It calls one endpoint and keeps a fixed list of company fields. Anything else the provider returns is dropped.
- It has no people, email or phone endpoints, so it cannot pull personal data.
- Estimated spend is capped at 150 credits and tracked in a ledger, so separate runs cannot add up past the cap.
- It plans first with no network call, then enriches one company as a test, and refuses to run on the rest until that test has succeeded.

## Result

Script and 7 automated tests built. No enrichment results are published.

## Code

- `scripts/apollo_enrich.py`: the enrichment script
- `tests/test_apollo_enrich.py`: its tests. Run from the repo root: `python3 -m pytest -q cases/02-enrichment-waterfall/tests`

## Where it fits

Case 01 notes that completeness barely moves without an outside source. This case is that outside source, built with a spending limit.
