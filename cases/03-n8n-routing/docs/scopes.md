# HubSpot scopes: least-access log (Case 03 / n8n lead routing)

Purpose: the minimum scopes each workflow actually uses. This becomes the least-access list for client builds (client-owned tooling, one scoped token per workflow). The Pellandry demo token is deliberately broad (testing account, David's call, 2026-11-22): a HubSpot service key (bearer token, created under Development > Keys > Service keys; n8n credential type `hubspotAppToken`). HubSpot is replacing legacy private apps with service keys (changelog: https://developers.hubspot.com/changelog/legacy-private-app-creation-sunset, checked 2026-11-22). Do not copy its scope set to a client. Decision 2026-11-22: keep the broad key for the demo; the minimal-scope runtime test is planned, not done.

Sources checked 2026-11-22 against HubSpot developer docs (scopes are what the docs list for each endpoint; "planned (not yet run)" means not yet proven by a call from a minimal-scope token):
- Upsert contacts: https://developers.hubspot.com/docs/api-reference/latest/crm/objects/contacts/batch/upsert-contacts.md
- Account details: https://developers.hubspot.com/docs/api-reference/legacy/account/account-information/get-account-details.md
- Create property: https://developers.hubspot.com/docs/api-reference/legacy/crm/properties/create-property.md

## Per workflow
| Workflow | HubSpot call | Minimum scope | Runtime check |
|---|---|---|---|
| `pdy-lead-router-v1`, dry run (default) | none | none | n/a |
| `pdy-lead-router-v1`, write path: portal guard | `GET /account-info/v3/details` | `oauth` (as listed in the docs). Whether a private app must select it or gets it implicitly is [unverified] | planned (not yet run) |
| `pdy-lead-router-v1`, write path: upsert | `POST /crm/v3/objects/contacts/batch/upsert` (id property: email) | `crm.objects.contacts.write` | planned (not yet run) |
| `pdy-test-lead-generator-v1` | none to HubSpot; calls the router webhook with a header-auth secret | none | n/a |
| One-time property setup (not a workflow): `pdy_test_batch`, `routing_*` | create property on contacts | `crm.schemas.contacts.write`. Use a temporary token, or the connector, then drop the scope | planned (not yet run) |

Router write path total: `crm.objects.contacts.write` plus the account-details scope. Nothing on companies, deals, owners, or any read scope is used.

## Granted on the Pellandry demo key, 2026-11-22 (87 scopes)
Source: scope list David copied from the service key's settings page on 2026-11-22. Scope names only; no key value is recorded. "Used" means a workflow in this repo needs it on paper, per the table above. No runtime check has run yet: the n8n credentials were not bound and no test has been executed on 2026-11-22 [unverified].

| Status | Scope | Used by |
|---|---|---|
| Used | `crm.objects.contacts.write` | Router write path: `POST /crm/v3/objects/contacts/batch/upsert` |
| Used | `oauth` | Router write path: portal guard, `GET /account-info/v3/details` (docs list `oauth`; whether the key needs it explicitly is [unverified]) |
| Used once, setup | `crm.schemas.contacts.write` | One-time property setup only (`pdy_test_batch`, `routing_*`), not a workflow |

**Granted but unused (84).** Not needed by `pdy-lead-router-v1` or `pdy-test-lead-generator-v1`; do not copy to a client build:

`actions`, `automation`, `business-intelligence`, `crm.export`, `crm.import`, `crm.lists.read`, `crm.lists.write`, `crm.objects.appointments.read`, `crm.objects.appointments.write`, `crm.objects.companies.read`, `crm.objects.companies.write`, `crm.objects.contacts.read`, `crm.objects.custom.read`, `crm.objects.custom.write`, `crm.objects.deals.read`, `crm.objects.deals.write`, `crm.objects.leads.read`, `crm.objects.leads.write`, `crm.objects.marketing_events.read`, `crm.objects.marketing_events.write`, `crm.objects.owners.read`, `crm.objects.products.read`, `crm.objects.products.write`, `crm.objects.projects.read`, `crm.objects.projects.write`, `crm.objects.quotes.read`, `crm.objects.quotes.write`, `crm.objects.services.read`, `crm.objects.services.write`, `crm.objects.subscriptions.read`, `crm.objects.subscriptions.write`, `crm.objects.tickets.read`, `crm.objects.tickets.write`, `crm.objects.users.read`, `crm.pipelines.orders.read`, `crm.pipelines.orders.write`, `crm.schemas.appointments.read`, `crm.schemas.appointments.write`, `crm.schemas.companies.read`, `crm.schemas.companies.write`, `crm.schemas.contacts.read`, `crm.schemas.custom.read`, `crm.schemas.custom.write`, `crm.schemas.deals.read`, `crm.schemas.deals.write`, `crm.schemas.invoices.read`, `crm.schemas.invoices.write`, `crm.schemas.object_types.activate`, `crm.schemas.object_types.customize`, `crm.schemas.projects.read`, `crm.schemas.projects.write`, `crm.schemas.quotes.read`, `crm.schemas.quotes.write`, `crm.schemas.services.read`, `crm.schemas.services.write`, `crm.schemas.subscriptions.read`, `crm.schemas.subscriptions.write`, `crm.schemas.tickets.read`, `crm.schemas.tickets.write`, `crm.smart_transfer.audit.read`, `crm.smart_transfer.audit.write`, `crm.smart_transfer.revert.read`, `crm.smart_transfer.revert.write`, `crm.smart_transfer.transfer.read`, `crm.smart_transfer.transfer.write`, `data_sync.read`, `data_sync.write`, `developer.platform_logs.read`, `external_integrations.forms.access`, `forms`, `forms-uploaded-files`, `integration-sync`, `marketing.aeo.read`, `mcp.users.read`, `media_bridge.read`, `origins.ip_ranges.webhook.read`, `origins.ip_ranges.webhook.write`, `record_images.signed_urls.read`, `reporting.full.edit`, `reporting.full.read`, `reporting.full.write`, `sales-email-read`, `timeline.read`, `timeline.write`

Notes for the least-access playbook:
- `crm.objects.owners.read` was added for round-robin, but the router assigns by rep name from a fixed list and makes no owners call, so it is unused. A router that assigns real HubSpot owners would need it.
- `crm.objects.contacts.read` is not needed: the router upserts by email and does not read contacts.
- The key also carries scopes that can move or expose data in bulk (`crm.export`, `crm.import`, the `crm.smart_transfer.*` set, `reporting.full.*`, `crm.objects.*.write` on every object). This is the reason the key is demo-only: it lives in n8n, never in the repo, and is not for client work.

## Credential type matters for least access
n8n Cloud's built-in HubSpot OAuth app was tried and set aside (2026-11-22). It always requests a fixed set of 13 scopes (including companies, deals, tickets, forms and lists) and cannot be narrowed, so it is the wrong choice for least-access client builds. Use a service key (`hubspotAppToken` credential in n8n) or the client's own OAuth app with only the scopes in the table.

## Not used (so not needed)
`crm.objects.contacts.read`, anything on companies, deals, tickets, owners, lists, automation, forms or marketing. The router does not read contacts: it upserts by email and returns the HubSpot response.

## Client-build rules derived from this
1. One token per workflow, scopes from this table only. Add a row here before adding a scope.
2. Schema scopes (`crm.schemas.*`) live on a temporary token used for setup, then removed.
3. Dry-run first: a workflow with a disabled write branch needs no HubSpot scope at all.
4. Prove the list: create a private app with only the scopes above and run the dry run and one approved write batch. Update the "Runtime check" column with the date and result.
5. Webhook callers authenticate with a header-auth secret held in n8n credentials, never in the workflow JSON.

## Before this repo goes public (checklist; target Tue 2026-11-24 night)
- Dropped: key and webhook-secret rotation. David, 2026-11-24 20:36 CT: "OK, no rotation. That's your call, and I'll drop it from the checklist." The key and secret stay in n8n and are not in the repo.
- [ ] Confirm `.env` was never committed and `SANITIZE_BLOCKLIST` is filled, then run `scripts/sanitize_check.py`. (David / this chat)
- [x] Confirm exports still carry only `REPLACE_…` placeholders: checked 2026-11-24 (no portal or credential IDs in `workflows/*.json`). (this chat)

## Runtime verification (2026-11-24)
Run against the Pellandry demo key (all scopes enabled in the sandbox; minimal-scope runtime test still planned).
- `GET /account-info/v3/details` (portal guard): worked; `oauth` was on the key. Whether a key without `oauth` can call it is untested.
- `POST /crm/v3/objects/contacts/batch/upsert`: worked (T-001). Needs `crm.objects.contacts.write`.
- Property creation: done through the HubSpot connector, not the n8n key. `crm.schemas.contacts.write` is needed only if created with the key.
- Not used by this case: companies and deals scopes.

## Design notes from the build
- Guard first: the account check and portal guard run on every execution, dry runs included, before the write gate.
- Round-robin state lives in n8n workflow static data, which is saved only when an execution ends. Requests must not overlap: the generator sends one lead every 2000 ms. At 300 ms the rotation broke (two leads in a row per rep, duplicate missed).

