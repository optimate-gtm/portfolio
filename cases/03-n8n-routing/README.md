# 03-n8n-routing: lead routing in n8n Cloud

Case 03, part of the portfolio build. A test lead arrives by webhook, is normalized, scored with simple rules, assigned round-robin to fictional reps (Avery Cole, Jordan Reyes, Sam Patel, Morgan Lee, or Fallback) and written to a HubSpot developer test account. A second workflow sends 20 fake leads. Everything is fictional (`.example.com`), built net new on the Pellandry demo. Nothing is copied from client work.

**Status (2026-11-24).** Built, tested offline (25 tests) and run in n8n Cloud. Verified live: portal guard, dry run of all 20 leads (matches the golden file), one real write (T-001). Not done yet: the 20-lead write batch and the minimal-scope runtime test (planned).

## How it works

```mermaid
flowchart LR
  W[Webhook<br/>header auth] --> C[Config]
  C --> N[Normalize]
  N --> S[Score<br/>rules v1]
  S --> R[Route<br/>round-robin + Fallback]
  R --> B[Build payload<br/>+ write decision]
  B --> A[HubSpot account check<br/>GET account details]
  A --> G{Portal guard<br/>is it the demo portal?}
  G -- no --> X[Stop: error, no write]
  G -- yes --> Q{Write requested?}
  Q -- yes --> U[HubSpot upsert<br/>by email]
  Q -- no --> H[Shape response]
  U --> H
  H --> O[Respond]
  subgraph Generator workflow
    M[Manual trigger] --> GC[Config] --> L[Generate 20 leads] --> SR[Send to router<br/>one per 2000 ms] --> SU[Summarize]
  end
  SR -. POST .-> W
```

Generator result for the 20 leads (dry run): 20 sent, 1 duplicate, Avery 5, Jordan 4, Sam 4, Morgan 4, Fallback 2.

![Generator summary output](docs/img/04-execution-results.png)

T-001, written to the demo portal. The routing fields on the contact record (the second "Routing reason" row is an older Pellandry demo property with the same label):

![T-001 routing properties in HubSpot](docs/img/06-hubspot-contact.png)

### Scoring (rules v1, 0 to 100)
| Signal | Points |
|---|---|
| Seniority | C-level, founder, VP, head of: 25. Director: 20. Manager or lead: 10 |
| Company size | 51 to 500 employees: 25. 501 and up: 20. 11 to 50: 15 |
| Source | demo request 30, pricing page 20, webinar 10, content download 5 |
| Industry | 10 if it contains a term from `industryTerms` (set in Config) |
| Phone present / domain present | 5 each |

Tiers: hot 70 and up, warm 40 to 69, cold under 40.

## Design decisions

**1. The portal guard runs before the write gate, on every execution.** The workflow calls HubSpot's account details endpoint with the connected token and compares the portal ID with `config.expectedPortalId`. A mismatch, or an unset or placeholder expected ID, throws and stops the run. Error messages never echo either ID. It sits ahead of the "Write requested?" check, so dry runs also prove which portal the token belongs to. The first version only checked on the write path, so a dry run could pass while pointed at the wrong account. A wrong-portal key did show up during the build, and the check caught it on the first read-only call.

**2. Ask before write, with two switches.** A record is written only when the request carries `dry_run=false` **and** `config.writeEnabled` is `true` in the Config node. Both default to the safe side (dry run, writes off). The expected portal ID is set in the Config node (blanked in the screenshot):

![Router Config node](docs/img/03-config-node.png)

The check order is fixed: a lead that cannot be written safely (invalid or non-`.example.com` email) is `blocked` whatever the switches say; then duplicates are `duplicate_skipped`; then `dry_run`; then `writes_disabled`. Every written record carries `pdy_test_batch = routing-v1` so the batch can be excluded or archived in one filter.

**3. Round-robin state lives in workflow static data, and the generator sends one lead every 2000 ms.** n8n workflow static data persists only on production (active) executions and is saved when an execution ends. Two executions that overlap both read the old counter. With the generator at 300 ms between leads, the account check made each execution outlast the gap: reps got two leads in a row and a duplicate was missed. At 2000 ms the 20-lead run matches the golden file exactly (Avery 5, Jordan 4, Sam 4, Morgan 4, Fallback 2). This is fine for a demo and wrong for production traffic. A real build keeps the counter in a database or a data table, or uses HubSpot's own round-robin assignment. The router must be **active** for rotation to persist; a manual execution resets the counter.

**4. Dedupe by email.** The router keeps a `seen` map of normalized email to rep (capped at 500 entries). A repeat lead keeps its original rep, does not advance the counter and is not written again. In the fixture, T-013 is T-003 with different case and spacing, and it is skipped.

**5. Fallback queue.** A lead with a data problem goes to `Fallback` with the cause as the routing reason (`invalid_email`, `non_synthetic_email`, `missing_company`). Fallback does not advance the rotation, and it keeps its score so nobody has to re-score it after the data is fixed. In the fixture, T-017 (missing company) is routed to Fallback and still written, while T-018 (invalid email) goes to Fallback and is blocked.

**6. Logic is plain functions, tested offline.** `logic/` holds pure normalize, score, route and payload functions. `build/build_workflows.js` inlines them into the n8n Code nodes, so the exported workflows run the tested code. A test also executes the exported Code-node source against the golden results.

## What is here
| Path | What |
|---|---|
| `logic/` | Pure normalize, score, route and payload functions (the tested source of the Code nodes) |
| `fixtures/` | The 20 fake leads and the expected results |
| `workflows/` | Sanitized n8n exports (placeholders only; filled in inside n8n) |
| `hubspot/properties.json` | The five contact properties the router writes |
| `docs/scopes.md` | Least-access HubSpot scope log for this case |
| `tests/`, `build/` | `node --test` tests; build script that regenerates the exports |

## How to run it
You need an n8n Cloud workspace and a HubSpot **developer test account**. Never point this at a real CRM.

1. **Credentials in n8n.** A HubSpot service key credential (n8n type "HubSpot App Token") for the test account, and a Header Auth credential with header name `X-PDY-Secret` for the webhook. Check the key's portal before you trust it.
2. **Import** `workflows/pdy-lead-router-v1.json` and `workflows/pdy-test-lead-generator-v1.json`. Bind the credentials on the Webhook, "HubSpot account check", "HubSpot upsert" and "Send to router" nodes.
3. **Router Config node.** Set `expectedPortalId` to the test account's portal ID. Leave `writeEnabled` false. Edit `industryTerms` if you want a different industry list.
4. **Create the properties** in `hubspot/properties.json` on the contact object of the test account.
5. **Dry run.** Execute the router manually with one lead and `dry_run=true`. The response shows `portal_verified: true` and `action: dry_run`.
6. **Generator.** Set `routerUrl` in its Config node to the router's **production** webhook URL, activate the router, run the generator, then deactivate the router. `dryRun` stays true until you want records written.
7. **To write:** set the generator's `dryRun` to false and the router's `writeEnabled` to true, run once, then set both back.

Run the tests: `node --test cases/03-n8n-routing/tests/routing.test.js cases/03-n8n-routing/tests/workflows.test.js`

## HubSpot scopes
The demo service key on the Pellandry test account has broad scopes on purpose (testing account, owner's call). It is **not** the least-access set. What this case needs is logged in `docs/scopes.md`: `crm.objects.contacts.write` for the upsert, `oauth` for the portal guard, and `crm.schemas.contacts.write` for one-time property setup. Proving that set with a minimal-scope key is **planned** and has not been run. The key lives in n8n credentials and is never in the repo.

## 2-minute demo script
Target 2:00. Screen: n8n router canvas, then HubSpot test account.

| Time | Show | Say |
|---|---|---|
| 0:00 | Router canvas | "This routes inbound leads in n8n: normalize, score, assign round-robin, write to HubSpot. Everything here is fictional and runs in a developer test account." |
| 0:15 | Config node, then the two switches | "It is safe by default. A write needs the request to say `dry_run=false` and the Config switch on. Both are off." |
| 0:30 | Account check and Portal guard nodes | "Before anything else, on every run, it asks HubSpot which portal this token belongs to and stops if it is not the demo one. I added this after a key landed in the wrong account." |
| 0:50 | Run the generator (dry run), show Summarize | "Twenty fake leads, one every two seconds. Five, four, four, four and two in Fallback. One duplicate caught, one invalid email blocked." |
| 1:10 | Fallback and duplicate rows | "Bad data goes to Fallback with the reason. A repeat lead keeps its original rep and is not written twice." |
| 1:25 | Why 2 seconds | "The rotation counter lives in n8n static data, saved when a run ends. At 300 ms, runs overlapped and reps got two leads in a row. For production I would keep the counter in a database." |
| 1:45 | HubSpot contact with the five routing fields | "One real write: score, tier, rep and reason on the record, tagged with the batch name so I can clear it in one filter." |
| 1:55 | README | "Code is tested offline, the exported workflows run the same code, and the scope list is in the repo." |


Source for the HubSpot scope list: HubSpot developer docs, checked 2026-11-22 (links in `docs/scopes.md`).
