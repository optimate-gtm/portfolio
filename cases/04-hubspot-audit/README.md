# Case 04: HubSpot audit, two lenses from one read-only pull

**Status: draft, live demo on the demo portal.** Calibration is not finished.

## The problem

Before a company invests in scaling its CRM or adding AI on top of it, it needs an honest answer to two questions: is the portal healthy enough to scale, and is its data ready for AI. Both answers usually come from separate, opinion-driven reviews.

## The approach

One read-only pull of a HubSpot portal is scored through two lenses:

- **GTM readiness:** eight CRM health categories.
- **AI data readiness:** six areas, with a go, almost or not-yet verdict.

The output is a seven-section report with ranked fixes. A separate pipeline and reporting readiness score covers whether the portal can produce pipeline reports a board would trust. Every threshold is a labeled assumption that calibration is meant to test.

## Safety by design

- **Read-only, enforced in code.** Anything other than a read is refused before it is sent. Writes are blocked twice.
- **An allowlist guard.** The run stops before anything is read unless the portal is explicitly approved and the key is verified as belonging to it.
- **Aggregates only.** The pull records counts and scores, not names, emails, domains, portal IDs or keys.

## Result

Measured 2026-12-20 (run `audit_20261220T234859Z`, rubric v0.3): a run on the demo portal (fictional company, fully synthetic records with planted defects) scored GTM readiness 2.65, AI data readiness 3.05 and pipeline health 2.65 on a 0 to 4 scale. The run found 10 problem areas. It made 7,330 API calls, with 0 skipped. The estimate is 72 to 189 hours for 38 fixes, and 46 to 128 hours for the 30/60/90 plan. The report lists 9 fixes.

Findings on the first page of the report. Every count below comes from defects planted in the synthetic data:

- Duplicate contacts: 2,348 of 155,639 (1.51%). 1,564 match a pattern and 784 are close spellings.
- Duplicate companies: 4,084 of 77,571 (5.26%).
- Open deals past their close date: 3,911 of 9,336.
- Open deals with no owner: 480.
- Lead stage and lifecycle stage disagree: 4,603 of 7,379 (62.38%).
- Deals with no contact: 1,285.
- Contacts with no company: 5,069.
- Custom properties unused: 44 of 47.
- Phone format checks, including 400 phones with an Apollo apostrophe prefix.
- Workflows reviewed, with calibration workflows counted separately.

The report format is shown in the sample at [report-frame/samples/crm-identity_sample_v0.2.pdf](../../report-frame/samples/crm-identity_sample_v0.2.pdf). This sample shows an earlier report layout and does not contain the 2026-12-20 results.

## Limits

- One demo portal. Scores say nothing yet about how real portals distribute.
- Thresholds are assumptions. Calibration against portals with known problems is not finished.
- The scoring method, scripts and tests are kept in a private working repository.
