'use strict';
// Case 03 / n8n lead routing. Builds the two n8n workflow exports from the tested logic files.
//   node build/build_workflows.js        -> writes workflows/*.json
// Placeholders (REPLACE_...) are filled in inside n8n after import. Never put real IDs, URLs or tokens here.
const fs = require('fs');
const path = require('path');

const root = path.join(__dirname, '..');
const read = (rel) => fs.readFileSync(path.join(root, rel), 'utf8');
// logic source without 'use strict' and without the module.exports tail
const inline = (...files) => files.map((f) => read(f).split('// --- exports ---')[0].replace(/^'use strict';\s*/m, '').trim()).join('\n\n');
// body of a plain function, so the glue below is syntax-checked when this file loads
const body = (fn) => { const s = fn.toString(); return s.slice(s.indexOf('{') + 1, s.lastIndexOf('}')).trim(); };

/* eslint-disable no-undef */
const glue = {
  normalize: function () {
    const raw = $json.body || {};
    return { json: { query: $json.query || {}, lead: normalizeLead(raw) } };
  },
  score: function () {
    return { json: { ...$json, scored: scoreLead($json.lead, { industryTerms: $('Config').item.json.config.industryTerms }) } };
  },
  route: function () {
    // Round-robin state lives in workflow static data: persists for production (active) executions only.
    const sd = $getWorkflowStaticData('global');
    if (String($json.query.reset_state) === 'true' || !sd.rr) sd.rr = { counter: 0, seen: {} };
    const r = routeLead($json.lead, sd.rr);
    sd.rr = r.state;
    return { json: { ...$json, assignment: r.assignment } };
  },
  payload: function () {
    const cfg = $('Config').item.json.config;
    const q = $json.query || {};
    const dryRun = String(q.dry_run === undefined ? 'true' : q.dry_run).toLowerCase() !== 'false';
    const action = decideWrite($json.lead, $json.assignment, dryRun, cfg.writeEnabled);
    return { json: { ...$json, action, writeRequested: action === 'write', hubspotBody: buildUpsertBody($json.lead, $json.scored, $json.assignment, cfg.batch) } };
  },
  guard: function () {
    // Fails closed: any doubt about which portal the token belongs to stops the run before a write.
    const expected = String($('Config').item.json.config.expectedPortalId || '');
    if (!expected || expected.indexOf('REPLACE_') === 0) throw new Error('Portal guard: expected portal not configured. Refusing to write.');
    if (String($json.portalId) !== expected) throw new Error('Portal guard: connected portal is not the demo portal. Refusing to write.');
    return { json: { ...$('Build payload').item.json, portalVerified: true } };
  },
  shape: function () {
    const b = $('Build payload').item.json;
    const written = Array.isArray($json.results);
    return { json: { response: {
      lead_id: b.lead.lead_id,
      email: b.lead.email,
      score: b.scored.score,
      tier: b.scored.tier,
      score_breakdown: b.scored.breakdown,
      rules_version: b.scored.rules_version,
      assigned_rep: b.assignment.rep,
      reason: b.assignment.reason,
      duplicate: b.assignment.duplicate,
      issues: b.lead.issues,
      portal_verified: $('Portal guard').item.json.portalVerified === true,
      action: written ? 'written' : b.action,
      hubspot: written ? { status: $json.status, id: $json.results[0] && $json.results[0].id } : null,
      properties: b.hubspotBody.inputs[0].properties,
    } } };
  },
  generate: function () {
    return generateLeads().map((l) => ({ json: l }));
  },
  summarize: function () {
    const rows = $input.all().map((i) => i.json);
    const fresh = rows.filter((r) => !r.duplicate); // a duplicate keeps its original rep; count new assignments only
    const by = (list, k) => list.reduce((a, r) => { a[r[k]] = (a[r[k]] || 0) + 1; return a; }, {});
    return [{ json: {
      sent: rows.length,
      duplicates: rows.length - fresh.length,
      by_rep: by(fresh, 'assigned_rep'),
      by_tier: by(rows, 'tier'),
      by_action: by(rows, 'action'),
      fallback: rows.filter((r) => r.assigned_rep === 'Fallback').map((r) => ({ lead_id: r.lead_id, reason: r.reason })),
    } }];
  },
};
/* eslint-enable no-undef */

const code = (id, name, pos, jsCode, mode) => ({
  parameters: Object.assign({ jsCode }, mode ? { mode } : {}),
  id, name, type: 'n8n-nodes-base.code', typeVersion: 2, position: pos,
});
const each = 'runOnceForEachItem';
const note = (id, name, pos, content, width, height) => ({
  parameters: { content, width, height }, id, name, type: 'n8n-nodes-base.stickyNote', typeVersion: 1, position: pos,
});
const setNode = (id, name, pos, assignments) => ({
  parameters: { assignments: { assignments: assignments.map(([n, value, type], i) => ({ id: `${id}-a${i + 1}`, name: n, value, type })) }, includeOtherFields: true, options: {} },
  id, name, type: 'n8n-nodes-base.set', typeVersion: 3.4, position: pos,
});
const link = (to) => ({ node: to, type: 'main', index: 0 });

function router() {
  const nodes = [
    note('n-note1', 'About', [-200, -260],
      '## Case 03 · n8n lead routing\nPellandry demo (fictional). Receives a lead by webhook, normalizes it, scores it with rules, assigns it round-robin to fictional reps and writes the result to a HubSpot developer test account.\n\n**Safe by default:** dry run unless the request says `dry_run=false` AND the Config node has `writeEnabled = true`. Every run, dry or not, first checks which HubSpot portal the token belongs to and stops if it is not the demo portal.\n\nScoring rules v1 approved 2026-11-22. Edit `industryTerms` in Config to change which industries score.', 760, 250),
    {
      parameters: { httpMethod: 'POST', path: 'pdy-lead-router-v1', authentication: 'headerAuth', responseMode: 'responseNode', options: {} },
      id: 'n-webhook', name: 'Webhook', type: 'n8n-nodes-base.webhook', typeVersion: 2, position: [0, 0],
      webhookId: '5b1f3a52-0c1e-4c7a-9d2e-3f6a8b7c1d01',
      credentials: { httpHeaderAuth: { id: 'REPLACE_ME', name: 'PDY router header auth' } },
    },
    setNode('n-config', 'Config', [220, 0], [
      ['config.expectedPortalId', 'REPLACE_WITH_DEMO_PORTAL_ID', 'string'],
      ['config.writeEnabled', false, 'boolean'],
      ['config.batch', 'routing-v1', 'string'],
      ['config.industryTerms', 'software,saas,cloud,data,analytics', 'string'],
    ]),
    code('n-normalize', 'Normalize', [440, 0], inline('logic/normalize.js') + '\n\n' + body(glue.normalize), each),
    code('n-score', 'Score', [660, 0], inline('logic/score.js') + '\n\n' + body(glue.score), each),
    code('n-route', 'Route', [880, 0], inline('logic/route.js') + '\n\n' + body(glue.route), each),
    code('n-payload', 'Build payload', [1100, 0], inline('logic/payload.js') + '\n\n' + body(glue.payload), each),
    {
      parameters: {
        conditions: {
          options: { caseSensitive: true, leftValue: '', typeValidation: 'strict' },
          conditions: [{ id: 'n-if-c1', leftValue: '={{ $json.writeRequested }}', rightValue: '', operator: { type: 'boolean', operation: 'true', singleValue: true } }],
          combinator: 'and',
        },
        options: {},
      },
      id: 'n-if', name: 'Write requested?', type: 'n8n-nodes-base.if', typeVersion: 2, position: [1980, 0],
    },
    {
      parameters: { url: 'https://api.hubapi.com/account-info/v3/details', authentication: 'predefinedCredentialType', nodeCredentialType: 'hubspotAppToken', options: {} },
      id: 'n-account', name: 'HubSpot account check', type: 'n8n-nodes-base.httpRequest', typeVersion: 4.2, position: [1320, 0],
      credentials: { hubspotAppToken: { id: 'REPLACE_ME', name: 'Pellandry demo HubSpot app token' } },
    },
    code('n-guard', 'Portal guard', [1540, 0], body(glue.guard), each),
    {
      parameters: {
        method: 'POST', url: 'https://api.hubapi.com/crm/v3/objects/contacts/batch/upsert',
        authentication: 'predefinedCredentialType', nodeCredentialType: 'hubspotAppToken',
        sendBody: true, specifyBody: 'json', jsonBody: '={{ JSON.stringify($json.hubspotBody) }}', options: {},
      },
      id: 'n-upsert', name: 'HubSpot upsert', type: 'n8n-nodes-base.httpRequest', typeVersion: 4.2, position: [2200, -120],
      credentials: { hubspotAppToken: { id: 'REPLACE_ME', name: 'Pellandry demo HubSpot app token' } },
    },
    code('n-shape', 'Shape response', [2420, 0], body(glue.shape), each),
    {
      parameters: { respondWith: 'json', responseBody: '={{ $json.response }}', options: {} },
      id: 'n-respond', name: 'Respond', type: 'n8n-nodes-base.respondToWebhook', typeVersion: 1.1, position: [2640, 0],
    },
  ];
  const connections = {
    Webhook: { main: [[link('Config')]] },
    Config: { main: [[link('Normalize')]] },
    Normalize: { main: [[link('Score')]] },
    Score: { main: [[link('Route')]] },
    Route: { main: [[link('Build payload')]] },
    'Build payload': { main: [[link('HubSpot account check')]] },
    'HubSpot account check': { main: [[link('Portal guard')]] },
    'Portal guard': { main: [[link('Write requested?')]] },
    'Write requested?': { main: [[link('HubSpot upsert')], [link('Shape response')]] },
    'HubSpot upsert': { main: [[link('Shape response')]] },
    'Shape response': { main: [[link('Respond')]] },
  };
  return { name: 'PDY lead router v1', nodes, connections, active: false, settings: { executionOrder: 'v1' }, pinData: {}, meta: { templateCredsSetupCompleted: false } };
}

function generator() {
  const nodes = [
    note('g-note1', 'About', [-200, -240],
      '## Case 03 · n8n lead routing: test lead generator\nSends 20 fictional leads (`.example.com`) one at a time to the router webhook, then summarizes the result by rep, tier and action.\n\nSet `routerUrl` in Config to the router\'s **production** webhook URL (the workflow must be active so round-robin state persists). `dryRun` stays true until the HubSpot write batch is approved.', 760, 200),
    { parameters: {}, id: 'g-trigger', name: 'Manual trigger', type: 'n8n-nodes-base.manualTrigger', typeVersion: 1, position: [0, 0] },
    setNode('g-config', 'Config', [220, 0], [
      ['config.routerUrl', 'REPLACE_WITH_ROUTER_PRODUCTION_WEBHOOK_URL', 'string'],
      ['config.dryRun', true, 'boolean'],
    ]),
    code('g-generate', 'Generate 20 leads', [440, 0], inline('fixtures/generate_leads.js') + '\n\n' + body(glue.generate)),
    {
      parameters: {
        method: 'POST', url: "={{ $('Config').first().json.config.routerUrl }}",
        authentication: 'genericCredentialType', genericAuthType: 'httpHeaderAuth',
        sendQuery: true,
        queryParameters: { parameters: [
          { name: 'dry_run', value: "={{ $('Config').first().json.config.dryRun }}" },
          { name: 'reset_state', value: '={{ $itemIndex === 0 }}' },
        ] },
        sendBody: true, specifyBody: 'json', jsonBody: '={{ JSON.stringify($json) }}',
        // 2000 ms: n8n saves workflow static data only when an execution ends, so requests must not overlap (round-robin state).
        options: { batching: { batch: { batchSize: 1, batchInterval: 2000 } }, response: { response: { neverError: true } } },
      },
      id: 'g-send', name: 'Send to router', type: 'n8n-nodes-base.httpRequest', typeVersion: 4.2, position: [660, 0],
      credentials: { httpHeaderAuth: { id: 'REPLACE_ME', name: 'PDY router header auth' } },
    },
    code('g-summary', 'Summarize', [880, 0], body(glue.summarize)),
  ];
  const connections = {
    'Manual trigger': { main: [[link('Config')]] },
    Config: { main: [[link('Generate 20 leads')]] },
    'Generate 20 leads': { main: [[link('Send to router')]] },
    'Send to router': { main: [[link('Summarize')]] },
  };
  return { name: 'PDY test lead generator v1', nodes, connections, active: false, settings: { executionOrder: 'v1' }, pinData: {}, meta: { templateCredsSetupCompleted: false } };
}

function build() {
  return { 'pdy-lead-router-v1.json': router(), 'pdy-test-lead-generator-v1.json': generator() };
}
if (require.main === module) {
  const out = path.join(root, 'workflows');
  fs.mkdirSync(out, { recursive: true });
  for (const [file, wf] of Object.entries(build())) {
    fs.writeFileSync(path.join(out, file), JSON.stringify(wf, null, 2) + '\n');
    console.log('wrote', file, `(${wf.nodes.length} nodes)`);
  }
}
module.exports = { build };
