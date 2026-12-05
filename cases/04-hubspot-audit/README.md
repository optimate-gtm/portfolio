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

A sample run on the demo portal (fictional company, no personal data) scored GTM readiness 2.42 and AI data readiness 2.15 on a 0 to 4 scale. The verdict is "almost" (provisional), with pipeline health at 3.92. The top fix is duplicate contacts. A fresh run reproduced the earlier official run exactly.

The report format is shown in the sample at [report-frame/samples/crm-identity_sample_v0.2.pdf](../../report-frame/samples/crm-identity_sample_v0.2.pdf).

## Limits

- One demo portal. Scores say nothing yet about how real portals distribute.
- Thresholds are assumptions. Calibration against portals with known problems is not finished.
- The scoring method, scripts and tests are kept in a private working repository.
