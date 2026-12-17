# Scripted HubSpot to Attio migration, tested at 4,000 records

**Status:** Live demo (write-up only; working migration scripts stay in a private repository). All records described here are synthetic test data: invented people and companies on reserved example domains, plus a seeded HubSpot demo portal. No client data was used.

## Headline results

- **4,000 of 4,000 records read back with 0 mismatches** after a 4,000-person, 1,200-company scripted load.
- **0 duplicates after a crash and resume.** The first volume run stopped on a network timeout partway through; the resumed run matched every record on its key and created nothing twice.
- **0 rate-limit errors across 5,198 writes**, with every write followed by a field-by-field read-back.

## The problem with one-click imports

One-click CRM migrations are fast to start and hard to trust. In testing we saw three failure patterns that a button does not show you:

1. **Silent collisions.** Two batches of records that happen to share a company domain will update the same company. A second import can quietly overwrite the first, and a later rollback can delete records it never created.
2. **Partial failures with no record.** When a long import stops on a timeout, the write that timed out may still have landed. If the importer never saw the response, nothing tells you that record exists.
3. **Values that change on the way in.** The target CRM trims whitespace, validates phone numbers and rejects domains it does not recognise. Labels such as "Tier C - SaaS -  - " come back different from what was sent, and a reserved test domain was refused outright.

Each of these is invisible until someone compares what was sent with what was stored, record by record.

## The approach

The migration runs as a script with a gate at every step, not as a single import.

**Plan first, with a fingerprint.** A dry run reads the source files and the live workspace, then prints a plan: how many people and companies will be created, how many updated, and which existing records each write would touch. The plan carries a SHA-256 fingerprint. The live run refuses to start unless it is given that exact fingerprint, so nothing runs that was not reviewed.

**Preview the diff.** The dry run lists every company that already exists and would be updated, and stops on any collision with records outside the batch. In testing, this is how two overlapping company domains between test batches were found before they could do damage again.

**Protect what is not yours.** Records from other batches can be marked protected. The script never writes, compares or deletes them, while new contacts can still link to them.

**Route at import when routing is already proven.** Routing (tier to outreach track) normally runs as a CRM workflow, which costs a platform credit per routed contact. Once routing had been proven at volume, the script wrote each route itself from the same rule (route-mode set) with the workflow switched off. The records arrive complete, and the load costs no workflow credits.

**Retry, then stop cleanly.** Timeouts, dropped connections and server errors are retried with backoff. If retries run out, the run stops with a single line saying exactly how many companies and people were written, rather than crashing. Every write is logged and flushed to disk as it happens.

**Roll back by batch, not by guesswork.** Each run writes a rollback file that marks which records it created and which already existed, so a rollback never deletes a record the run did not create. For cleanup after a crash and resume, a batch purge deletes by the batch's own keys and domains, minus protected records, behind its own plan fingerprint and a separate approval.

**One command per test, with expectations.** A test runner checks each step against written expectations (plan fingerprint, create and update counts, read-back, final counts) and stops at the first mismatch with one clear line.

## The test ladder

All tests ran in a 14-day Attio Pro trial workspace on synthetic data.

| Test | What it proves | Result |
|---|---|---|
| T0 baseline | 200 people and 60 companies load, and the tier-to-route workflow routes them correctly | Passed: routes 40 / 68 / 78 / 14 as planned; read-back 200 of 200 and 60 of 60, 0 mismatches |
| T1 re-sync | Re-sending unchanged data updates in place and costs nothing | Passed: 200 updated, 0 mismatches, no new routing |
| T2 re-route, workflow as built | Changing a tier does not overwrite a route that is already set | Passed: 20 tiers changed in 11 s; 20 of 20 routes unchanged |
| T3 re-route, alternate rule | With the alternate rule, changed tiers re-route | Passed: 20 of 20 re-routed within 14 s; rule then set back |
| T4 migrated records | Records brought over from a seeded HubSpot demo portal can be tiered and routed | Passed: 202 of 202 routed within 14 s |
| T5 edge cases | Blank fields, a blank tier, a held contact, a malformed phone, and an invalid file | Passed: invalid file refused with all 3 errors before any write; the run stopped cleanly at the bad phone with 6 records written; every routing case as expected |
| T6 volume | 4,000 people and 1,200 companies at scale | First pass stopped on a network timeout with 819 people written. Resumed: 4,000 of 4,000 people and 1,200 of 1,200 companies read back, 0 mismatches, 0 duplicates, 2 protected records untouched, no workflow credits |
| T7 rate probe | 500 people and 150 companies with the write throttle set above the documented rate limit | Passed: 500 of 500 people and 150 of 150 companies read back, 0 mismatches, 505 s (about 1.3 writes per second), 0 rate-limit errors, no workflow credits. The probe never reached the rate limit: writes are sequential, so the rate-limit retry is coded and unit-tested but not yet exercised against the live platform |
| T8 reporting | Counts and reports stay usable at this size | Passed: with 4,911 people, 1,481 companies and 65 deals in the workspace, grouped counts by tier, route and data source, and deals by stage, each returned in about 1 to 2 seconds through the API; the people table opened with its 4,911 count in about 3 seconds. One catch: grouped reports leave out records with an empty value, so totals are checked against an ungrouped count |
| T9 cleanup | Batch purge timing and completeness (permanent deletes, separate approval) | Passed, after written approval of each purge plan: the volume batch purge deleted 4,000 people and 1,198 companies (5,198 records in 2,014 s, about 2.6 per second), with the 2 protected baseline companies excluded and kept; the rate-probe batch purge deleted 500 people and 150 companies (650 records in 264 s); the 40 test deals were removed from their creation log in 15 s. After cleanup the workspace held 411 people, 133 companies and 25 deals, as planned |
| T10 pipeline | 40 synthetic deals moved through all 8 stages in ten waves | Passed: all ten waves matched their expected counts; final stages: Call booked 4, Intro held 4, Audit started 8, Readout held 4, Scoping 4, Proposal sent 0, Closed won 5, Closed lost 11. Most waves ran minutes apart, so time-in-stage data is thin. The runner also stopped a repeated wave instead of moving deals twice |

### What the numbers showed

- **Reports stayed fast at this size.** Grouped counts over about 4,900 people returned in 1 to 2 seconds; the people table opened in about 3 seconds.
- **Correctness held at volume.** 4,000 of 4,000 people and 1,200 of 1,200 companies matched field by field.
- **The rate-limit probe could not hit the limit.** Even with the throttle set above 25 writes per second, the sequential client reached about 1.3 writes per second (650 writes in 505 seconds). Proving the rate-limit handling live needs parallel writers.
- **Throughput was bound by request latency, not by the rate limit.** The resumed volume run wrote 5,198 records in 3,464 seconds, about 1.5 writes per second, with 0 rate-limit errors and 1 retried server error. A single sequential client never came near the documented limit of 25 writes per second. At this speed, 10,000 contacts would take roughly 2.5 hours [assumption: about 13,000 writes at 1.5 per second]; parallel writers are the lever for larger migrations.
- **Routing cost is predictable.** Each routed contact costs one workflow credit; contacts on hold and unchanged re-syncs cost nothing. Writing routes at import time costs none.
- **The platform validates more than expected.** Phone numbers and domains are validated, and text is trimmed. Each finding became a pre-flight check, so the dry run now refuses those rows before any write.

## What a client gets

- **A plan before any change.** Counts, the records that will be touched, and a fingerprint, reviewed and approved before the live run.
- **Proof after every run.** A field-by-field read-back of every record, with the result logged.
- **Safe stops.** If anything fails, the run stops with a clear count of what was written, and the same command resumes without duplicates.
- **Clean rollback.** Each batch can be removed on its own, without touching records that existed before or belong to another batch.
- **Cost you can predict.** Platform credits estimated per contact before the run, so automation spend is a decision, not a surprise.
- **A written test record.** Every test, its expectation and its result, so the migration can be audited later.

## Notes

- All data in this write-up is synthetic test data. No client records were used.
- Results are from one trial workspace in December 2026; timings will vary with network and platform load.
