'use strict';
// Case 03 / n8n lead routing. Executes the Code-node source that is actually in the exported JSON, with n8n globals stubbed.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');
const { build } = require('../build/build_workflows');
const { generateLeads } = require('../fixtures/generate_leads');

const dir = path.join(__dirname, '..', 'workflows');
const load = (f) => JSON.parse(fs.readFileSync(path.join(dir, f), 'utf8'));
const router = load('pdy-lead-router-v1.json');
const generator = load('pdy-test-lead-generator-v1.json');
const golden = JSON.parse(fs.readFileSync(path.join(__dirname, '../fixtures/expected-results.json'), 'utf8'));

function run(wf, name, json, env) {
  const node = wf.nodes.find((n) => n.name === name);
  assert.ok(node, `node ${name} exists`);
  const dollar = (n) => ({ item: { json: env.nodes[n] }, first: () => ({ json: env.nodes[n] }) });
  const fn = new Function('$json', '$', '$getWorkflowStaticData', '$input', '$itemIndex', node.parameters.jsCode);
  return fn(json, dollar, () => env.sd, env.input, env.index || 0);
}
const newEnv = (cfg = {}) => ({
  sd: {},
  nodes: { Config: { config: { expectedPortalId: '111111', writeEnabled: false, batch: 'routing-v1', industryTerms: 'software,saas,cloud,data,analytics', ...cfg } } },
});
// Runs Webhook output -> ... -> Shape response for one lead (HubSpot nodes stubbed by the caller via `httpResult`).
function pass(env, raw, query, httpResult) {
  let j = run(router, 'Normalize', { body: raw, query }, env).json;
  j = run(router, 'Score', j, env).json;
  j = run(router, 'Route', j, env).json;
  j = run(router, 'Build payload', j, env).json;
  env.nodes['Build payload'] = j;
  // HubSpot account check is stubbed to return the portal the env expects, unless the caller passes a different one.
  const cfgPortal = env.nodes.Config.config.expectedPortalId;
  const portalId = env.actualPortalId !== undefined ? env.actualPortalId : Number(cfgPortal);
  const guarded = run(router, 'Portal guard', { portalId }, env).json; // runs before the write gate, dry runs included
  env.nodes['Portal guard'] = guarded;
  const input = guarded.writeRequested && httpResult ? httpResult : guarded;
  return { built: j, out: run(router, 'Shape response', input, env).json.response };
}

test('exports are deterministic: committed JSON equals a fresh build', () => {
  const fresh = build();
  assert.deepEqual(fresh['pdy-lead-router-v1.json'], router);
  assert.deepEqual(fresh['pdy-test-lead-generator-v1.json'], generator);
});

test('connections point at real nodes; nothing active; placeholders in place', () => {
  for (const wf of [router, generator]) {
    const names = new Set(wf.nodes.map((n) => n.name));
    for (const [from, c] of Object.entries(wf.connections)) {
      assert.ok(names.has(from), `source ${from}`);
      for (const branch of c.main) for (const t of branch) assert.ok(names.has(t.node), `target ${t.node}`);
    }
    assert.equal(wf.active, false);
  }
  const text = JSON.stringify([router, generator]);
  assert.ok(text.includes('REPLACE_WITH_DEMO_PORTAL_ID'));
  assert.ok(text.includes('REPLACE_WITH_ROUTER_PRODUCTION_WEBHOOK_URL'));
  assert.equal((text.match(/"id":"REPLACE_ME"/g) || []).length, 4);
  assert.ok(!/pat-[a-z0-9]{2,4}-[0-9a-f]{8}/i.test(text), 'no HubSpot token');
  assert.ok(!/require\(/.test(text), 'no require() in Code nodes');
  const cfg = router.nodes.find((n) => n.name === 'Config').parameters.assignments.assignments;
  assert.equal(cfg.find((a) => a.name === 'config.writeEnabled').value, false);
});

test('every Code node compiles', () => {
  for (const wf of [router, generator]) {
    for (const n of wf.nodes.filter((x) => x.type === 'n8n-nodes-base.code')) {
      assert.doesNotThrow(() => new Function('$json', '$', '$getWorkflowStaticData', '$input', '$itemIndex', n.parameters.jsCode), n.name);
    }
  }
});

test('router, dry run: exported Code nodes reproduce the golden results for all 20 leads', () => {
  const env = newEnv();
  const got = generateLeads().map((raw, i) => {
    const { out } = pass(env, raw, { dry_run: 'true', reset_state: i === 0 ? 'true' : 'false' });
    return { lead_id: out.lead_id, email: out.email, score: out.score, tier: out.tier, assigned_rep: out.assigned_rep, reason: out.reason, action: out.action };
  });
  assert.deepEqual(got, golden);
});

test('router: default (no dry_run param) is a dry run; writes need both switches', () => {
  const lead = generateLeads()[0];
  assert.equal(pass(newEnv({ writeEnabled: true }), lead, {}).out.action, 'dry_run');
  assert.equal(pass(newEnv({ writeEnabled: false }), lead, { dry_run: 'false' }).out.action, 'writes_disabled');
  const r = pass(newEnv({ writeEnabled: true }), lead, { dry_run: 'false' }, { status: 'COMPLETE', results: [{ id: '101' }] });
  assert.equal(r.built.writeRequested, true);
  assert.equal(r.out.action, 'written');
  assert.deepEqual(r.out.hubspot, { status: 'COMPLETE', id: '101' });
  assert.equal(r.out.properties.pdy_test_batch, 'routing-v1');
});

test('router, write mode: invalid, duplicate and non-synthetic leads never reach the write branch', () => {
  const env = newEnv({ writeEnabled: true });
  const q = (i) => ({ dry_run: 'false', reset_state: i === 0 ? 'true' : 'false' });
  const flags = generateLeads().map((raw, i) => ({ id: raw.lead_id, w: pass(env, raw, q(i), { status: 'COMPLETE', results: [{ id: 'x' }] }).built.writeRequested }));
  assert.deepEqual(flags.filter((f) => !f.w).map((f) => f.id), ['T-013', 'T-018']);
  const outside = { ...generateLeads()[1], email: 'someone' + '@' + 'not-synthetic.test' };
  const r = pass(newEnv({ writeEnabled: true }), outside, { dry_run: 'false' });
  assert.equal(r.built.writeRequested, false);
  assert.equal(r.out.action, 'blocked');
  assert.equal(r.out.assigned_rep, 'Fallback');
});

test('router: reset_state restarts round-robin; state persists across calls otherwise', () => {
  const env = newEnv();
  const l = generateLeads();
  assert.equal(pass(env, l[0], { reset_state: 'true' }).out.assigned_rep, 'Avery Cole');
  assert.equal(pass(env, l[1], {}).out.assigned_rep, 'Jordan Reyes');
  assert.equal(pass(env, l[2], { reset_state: 'true' }).out.assigned_rep, 'Avery Cole');
});

test('portal guard fails closed and never echoes IDs', () => {
  const guard = (expected, actual) => {
    const env = newEnv({ expectedPortalId: expected });
    env.nodes['Build payload'] = { marker: 1 };
    return run(router, 'Portal guard', { portalId: actual }, env);
  };
  assert.throws(() => guard('REPLACE_WITH_DEMO_PORTAL_ID', 777), /not configured/);
  assert.throws(() => guard('', 777), /not configured/);
  try { guard('111111', 222222); assert.fail('should throw'); } catch (e) {
    assert.match(e.message, /not the demo portal/);
    assert.ok(!e.message.includes('111111') && !e.message.includes('222222'));
  }
  assert.equal(guard('111111', 111111).json.portalVerified, true);
});

test('portal guard runs on every execution, dry runs included, and a wrong portal stops the run', () => {
  const lead = generateLeads()[0];
  const ok = pass(newEnv(), lead, { dry_run: 'true' }).out;
  assert.equal(ok.portal_verified, true);
  assert.equal(ok.action, 'dry_run');
  const bad = newEnv(); bad.actualPortalId = 999999;
  assert.throws(() => pass(bad, lead, { dry_run: 'true' }), /not the demo portal/);
  const edges = router.connections;
  assert.equal(edges['Build payload'].main[0][0].node, 'HubSpot account check');
  assert.equal(edges['Portal guard'].main[0][0].node, 'Write requested?');
  assert.equal(edges['Write requested?'].main[0][0].node, 'HubSpot upsert');
  assert.equal(edges['Write requested?'].main[1][0].node, 'Shape response');
});

test('generator: emits the 20 fixture leads and summarizes responses', () => {
  const items = run(generator, 'Generate 20 leads', {}, newEnv());
  assert.deepEqual(items.map((i) => i.json), generateLeads());
  const rows = golden.map((g) => ({ json: { ...g, duplicate: g.reason === 'duplicate_keeps_original_rep' } }));
  const [s] = run(generator, 'Summarize', {}, { ...newEnv(), input: { all: () => rows } });
  assert.equal(s.json.sent, 20);
  assert.equal(s.json.duplicates, 1);
  assert.deepEqual(s.json.by_rep, { 'Avery Cole': 5, 'Jordan Reyes': 4, 'Sam Patel': 4, 'Morgan Lee': 4, Fallback: 2 });
  assert.deepEqual(s.json.by_action, { dry_run: 18, duplicate_skipped: 1, blocked: 1 });
  assert.deepEqual(s.json.fallback.map((f) => f.lead_id), ['T-017', 'T-018']);
});

test('router: industry terms come from Config; Fallback keeps its score', () => {
  const lead = { ...generateLeads()[5] }; // T-006 "retail tech": no industry points by default
  assert.equal(pass(newEnv(), lead, {}).out.score, 25);
  assert.equal(pass(newEnv({ industryTerms: 'retail' }), lead, {}).out.score, 35);
  assert.equal(pass(newEnv({ industryTerms: '' }), generateLeads()[0], {}).out.score, 90);
  const fb = pass(newEnv(), generateLeads()[16], {}).out; // T-017: missing company
  assert.equal(fb.assigned_rep, 'Fallback');
  assert.equal(fb.score, 90);
  assert.equal(fb.tier, 'hot');
});
