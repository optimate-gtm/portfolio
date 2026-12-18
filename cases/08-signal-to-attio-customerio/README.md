# Signal to Attio to Customer.io: qualifying buyer signals before they reach the CRM

**Status:** Live demo (write-up only; the n8n workflow stays in a private repository). All records described here are synthetic test data: invented people and companies on reserved example domains. No client data was used.

## Headline results

- **6 of 6 test signals routed as designed.** Three fit leads were written to Attio and Customer.io, and three non-fit or non-demo signals were suppressed before either system was touched.
- **0 duplicates on replay.** Re-sending the Tier 1 signal returned the same Attio company and person records.
- **0 suppressed contacts in Attio** on read-back, including the personal-email, below-threshold and non-demo-domain cases.

A webhook receives a buyer signal, qualifies it against ICP and intent rules, and either suppresses it or writes it through to Attio and Customer.io. Replays update the same CRM records instead of creating duplicates. Every record in this case is synthetic.

## The problem

De-anonymized visits and product events arrive as small JSON payloads. A useful pipeline has to normalize the payload, decide whether the person is worth acting on, and only then create or update the company and person in the CRM and hand the signal to lifecycle messaging. Non-fit signals, including personal mailboxes and very small companies, should never enter the CRM. A public demo also has to refuse real domains so a visitor cannot write arbitrary companies into the workspace.

## The approach

```mermaid
flowchart LR
  A[POST signal webhook] --> B[Normalize and qualify]
  B --> C{Route is not suppressed?}
  C -->|no| D[Respond suppressed]
  C -->|yes| E[Attio upsert company by domain]
  E --> F[Attio upsert person by email]
  F --> G[Customer.io identify]
  G --> H[Customer.io track event]
  H --> I[Respond processed]
```

![The n8n workflow: signal webhook, qualification and guardrails, then either the CRM and lifecycle sync or a suppressed response](screenshots/08-01-n8n-workflow.png)

The production webhook is `POST /webhook/optimate-signal-demo-v1`. The webhook responds through a Respond to Webhook node, so both branches return JSON. Browser calls are allowed: an `OPTIONS` preflight from `https://optimategtm.com` returned HTTP 204 with `access-control-allow-origin: https://optimategtm.com`, and POST responses include the CORS headers.

## ICP routing and suppression

Rules run in this order.

| Order | Condition | Route | Reason |
|---|---|---|---|
| 1 | Missing or invalid email | suppressed | invalid_email |
| 2 | Email or company domain is a personal mailbox (gmail.com, yahoo.com, hotmail.com, outlook.com, icloud.com, proton.me) | suppressed | personal_email_domain |
| 3 | Fewer than 20 employees, or the title matches intern or student | suppressed | below_icp_threshold |
| 4 | Email domain or company domain does not end in `.example` | suppressed | non_example_domain_blocked |
| 5 | High-intent event (`pricing_viewed`, `demo_requested`, `case_study_deep_read`, `architecture_download`), at least 50 employees, and a senior, GTM, ops, or executive title | qualified_outbound, tier_1 | tier_1_high_intent_icp |
| 6 | Everything else that passed the guards | nurture, tier_2 | tier_2_icp_nurture |

Tier 1 tracks the Customer.io event `gtm_signal_qualified`. Tier 2 tracks `gtm_signal_nurture`.

## Idempotency

The company upsert is `PUT /v2/objects/companies/records?matching_attribute=domains`. The person upsert is `PUT /v2/objects/people/records?matching_attribute=email_addresses`, and the person is linked to the company record returned by the company upsert.

Attio rejects the reserved `.example` top-level domain on both `domains` and `email_addresses`. The inbound contract stays `.example`, and the workflow stores a deterministic mapping before the Attio write: `northstar-mfg.example` becomes `northstar-mfg.example.com`, and `vp.growth@northstar-mfg.example` becomes `vp.growth@northstar-mfg.example.com`. The original synthetic domain and email are written into the record description. Customer.io receives the original `.example` email.

`signal_key` is `email|event_name|YYYYMMDD`. It is returned to the caller and included on the Customer.io event so a replay can be recognized downstream. Attio idempotency comes from the matching attributes, not from the signal key.

## Measured results

Live calls on 17 Dec 2026, America/Chicago, against the published workflow. Wall clock is curl `time_total`. Internal latency is the `latency_ms` field in the response, measured inside the workflow from the start of qualification.

| Test | Case | HTTP | Status | Route | Attio company | Attio person | Customer.io event | Internal ms | Wall clock s |
|---|---|---|---|---|---|---|---|---|---|
| T1 | Tier 1, pricing viewed, 420 employees | 200 | processed | qualified_outbound / tier_1 | company-A | person-A | gtm_signal_qualified | 1025 | 1.533 |
| T2 | Exact replay of T1 | 200 | processed | qualified_outbound / tier_1 | company-A | person-A | gtm_signal_qualified | 1312 | 1.698 |
| T3 | Tier 2, blog read, 180 employees | 200 | processed | nurture / tier_2 | company-B | person-B | gtm_signal_nurture | 1013 | 1.518 |
| T4 | Personal email | 200 | suppressed | suppressed | not written | not written | none | 5 | 0.482 |
| T5 | 8 employees, marketing intern | 200 | suppressed | suppressed | not written | not written | none | 6 | 0.523 |
| T6 | Non-`.example` domain | 200 | suppressed | suppressed | not written | not written | none | 6 | 0.226 |

T2 returned the same company and person IDs as T1.

![A suppressed test run in n8n: the signal is qualified, routed to the suppressed response, and the CRM and lifecycle sync never runs](screenshots/08-02-n8n-suppressed-run.png)

On T1, T2, and T3, the Attio company upsert, Attio person upsert, Customer.io identify, and Customer.io track event nodes each finished with status success. Customer.io's Track API returns an empty body on success, so `identify_ok` and `event_ok` mean those nodes completed without error.

## Attio read-back

| Object | Lookup | Count | Record | Linked company |
|---|---|---|---|---|
| companies | stored domain northstar-mfg.example.com | 1 | company-A | |
| companies | stored domain meridian-logistics.example.com | 1 | company-B | |
| companies | name Northstar Manufacturing | 1 | company-A | |
| companies | name Meridian Logistics | 1 | company-B | |
| companies | name TinyShop Demo | 0 | | |
| people | stored email vp.growth@northstar-mfg.example.com | 1 | person-A | company-A |
| people | stored email revops.lead@meridian-logistics.example.com | 1 | person-B | company-B |
| people | personal-email test contact (gmail.com) | 0 | | |
| people | intern@tinyshop-demo.example | 0 | | |
| people | stored form intern@tinyshop-demo.example.com | 0 | | |
| people | non-demo-domain test contact (acme-corp.com) | 0 | | |

![The synthetic Northstar Manufacturing company record in Attio, created by T1 and linked to Maya Chen](screenshots/08-03-attio-northstar.png)

![The synthetic contact Maya Chen in Customer.io, showing the gtm_signal_qualified event from T1 and the T2 replay](screenshots/08-04-customerio-event.png)

## The demo page

A hidden page on the Optimate GTM site, marked noindex and not linked from the navigation, lets a viewer pick one of three synthetic presets or edit any field, then fire the signal. The page posts the payload to the n8n webhook and shows the routing decision, the Attio record IDs, the Customer.io result, and both the workflow latency and the browser round trip. The page is built in a separate pull request and is not published yet, so it is described here without a link.

## Response shapes

Processed, HTTP 200, as returned by T1:

```json
{"status":"processed","route":"qualified_outbound","icp_tier":"tier_1","reason":"tier_1_high_intent_icp","signal_key":"vp.growth@northstar-mfg.example|pricing_viewed|20261218","attio_written":true,"customerio_written":true,"attio":{"company_id":"company-A","person_id":"person-A"},"customerio":{"identify_ok":true,"event_name":"gtm_signal_qualified","event_ok":true},"latency_ms":1025}
```

Suppressed, HTTP 200, as returned by T4:

```json
{"status":"suppressed","route":"suppressed","icp_tier":"suppressed","reason":"personal_email_domain","signal_key":"<personal-email test address>|pricing_viewed|20261218","attio_written":false,"customerio_written":false,"latency_ms":5}
```

If a downstream write fails, the caller currently gets HTTP 500 with `{"message":"Error in workflow"}`.

## Payload contract

```json
{
  "event_id": "evt_t1_northstar_pricing_001",
  "signal_source": "vector_deanonymize",
  "event_name": "pricing_viewed",
  "page_url": "https://optimategtm.com/pricing",
  "email": "vp.growth@northstar-mfg.example",
  "first_name": "Maya",
  "last_name": "Chen",
  "title": "VP of Growth",
  "company_name": "Northstar Manufacturing",
  "company_domain": "northstar-mfg.example",
  "employee_count": 420,
  "industry": "Industrial Manufacturing",
  "country": "US",
  "occurred_at": "2026-12-18T02:45:00.000Z"
}
```

Send `Content-Type: application/json`. Both the email domain and `company_domain` must end in `.example` for the signal to be written.

## Notes and tradeoffs

- Suppression returns HTTP 200 so a demo can show the routing decision rather than treating a non-fit as a transport error.
- The `.example` guard keeps a public page from writing real domains. The Attio mapping to `.example.com` is a demo accommodation for Attio's domain validation, and the original synthetic value stays in the description.
- A downstream failure returns n8n's generic 500 body. A production version should catch node errors and return structured JSON.
- The webhook is unauthenticated. A public page can call it, which is acceptable only because writes are limited to `.example` inputs. Production should add a shared secret or signed requests, plus rate limiting.
- Customer.io journeys are not configured here. A journey can trigger on `gtm_signal_qualified` or `gtm_signal_nurture`.
- Replays update the same Attio records, but each replay still sends another Customer.io event. Deduplicating events by `signal_key` belongs in the journey or in a later workflow step.

- Results are from live runs on 17 Dec 2026; timings vary with network and platform load.
