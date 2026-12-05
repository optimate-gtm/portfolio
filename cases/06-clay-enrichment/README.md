# Case 06: Clay enrichment table (work email waterfall)

What this shows: a Clay table that takes a list of people (name, title, company, domain) and finds a validated work email for each, using Clay's 11-provider Work Email waterfall, then records which provider found it. Built and run on the Clay free trial. Every number below is from a real run; the run's contact data is not in this repo. See `sample-rows-redacted.csv` and `screenshots/06-redacted-sample-rows.png` for the redacted result (row number, match status, provider, validation, nothing else).

Assistance level: built with Claude's help, reviewed and approved by David Rutledge before each run.

## What the table does
1. Input: 8 columns (first name, last name, full name, title, company, domain, plus an email and an email status that came from a separate Apollo enrichment step).
2. One waterfall column, "Work Email", maps full name and company domain to the providers and stops at the first valid email.
3. After each provider, a Findymail validation column checks the address. A candidate that fails validation does not stop the waterfall; the next provider runs.
4. "Output name of successful provider" is on, so each row records who found it. Provider columns are left visible so every attempt can be audited.

Column-by-column spec: [column-spec.md](column-spec.md).

## Waterfall order (as configured)
Findymail, Hunter, Prospeo, Kitt, Datagma, Wiza, Icypeas, Enrow, Dropcontact, LeadMagic, SMARTe. Validation: Findymail, strategy Conservative.

## Results, 32-row run
| | |
|---|---|
| Rows | 32 |
| Valid email found | 30 (94%) |
| Not found | 2 |
| Found by the first provider | 29 |
| Found by a later provider | 1 (fifth in order) |
| Providers that returned a candidate that failed validation or was not validated | 1 row |
| Credits used | 20.5 (Clay's pre-run estimate was about 35) |
| Actions used | 64 |
| Run time | about 1 to 1.5 minutes, observed on screen, not timed |

Cost per row from our tests:
- 32-row run, waterfall only: 20.5 credits, about 0.64 per row, 2 actions per row.
- 3-row test, company enrichment plus waterfall: 3.3 credits and 9 actions, about 1.1 credits and 3 actions per row. This is not like for like with the 32-row run because it includes the company enrichment column.
- Clay's save menu shows an estimate before a run (see screenshot 04). Because the waterfall stops at the first success, actual use came in well under the estimate on this list. That will vary with how hard the list is.

## Clay vs n8n plus Apollo
Same list, 35 people. Counts only; the full write-up is held until David approves it.
- Valid email found: Clay 33 of 35; n8n plus Apollo 32 of 35 (2 of those extrapolated, not verified).
- Credits: Clay 23.8 in total across both runs; Apollo at most 35 (exact figure not available).
- Where both returned an email (31 people): 24 identical, 7 different. Clay's differing addresses were validated.
- Speed on 32 people: n8n execution 17.7 s; Clay about 1 to 1.5 min.
- Caveats: one list, a trial plan, and Clay's cost on a paid plan was not tested.

## What this does not claim
- No claim about accuracy beyond the validation step: no emails were sent, so deliverability was not measured.
- Results depend on the list; this list was small (35 people).
- Nothing here was written to a CRM.

## Files
- `column-spec.md`: the table, column by column
- `sample-rows-redacted.csv`: the 32 rows with identifying fields removed
- `screenshots/`: configuration panels (no data) and the redacted result table

## Why not rebuild it on fictional companies
Fictional example.com domains would return no emails from any provider, so the waterfall would show nothing useful. The real run is shown with names, emails, domains and company names removed.
