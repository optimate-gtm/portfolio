'use strict';
// Case 03 / n8n lead routing. Run: node --test cases/03-n8n-routing/tests/
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');
const { normalizeLead } = require('../logic/normalize');
const { scoreLead } = require('../logic/score');
const { routeLead, PDY_REPS, PDY_FALLBACK } = require('../logic/route');
const { decideWrite, buildUpsertBody } = require('../logic/payload');
const { generateLeads } = require('../fixtures/generate_leads');
const { simulate } = require('../build/simulate');

const base = { email: 'a.b@x.example.com', company: 'X', source: 'webinar' };

test('normalize: email, names, domain, phone, country, source', () => {
  const n = normalizeLead({ first_name: 'oksana', last_name: 'PELL', email: ' Oksana.Pell@FENNICK.EXAMPLE.COM ',
    company: '  Fennick   Labs ', website: 'https://www.Fennick.example.com/path?x=1', phone: '(512) 555-0141',
    country: 'U.S.', source: 'Demo Request' });
  assert.equal(n.email, 'oksana.pell@fennick.example.com');
  assert.equal(n.first_name, 'Oksana');
  assert.equal(n.last_name, 'Pell');
  assert.equal(n.company, 'Fennick Labs');
  assert.equal(n.domain, 'fennick.example.com');
  assert.equal(n.phone, '5125550141');
  assert.equal(n.country, 'US');
  assert.equal(n.source, 'demo_request');
  assert.deepEqual(n.issues, []);
});

test('normalize: employee formats', () => {
  assert.equal(normalizeLead({ ...base, employees: '1,200' }).employees, 1200);
  assert.equal(normalizeLead({ ...base, employees: '51-200' }).employees, 51);
  assert.equal(normalizeLead({ ...base, employees: 'n/a' }).employees, 0);
  assert.equal(normalizeLead({ ...base, employees: -5 }).employees, 0);
});

test('normalize: name split fallback, empty input does not throw', () => {
  const n = normalizeLead({ ...base, name: 'Ada Lovelace Byron' });
  assert.equal(n.first_name, 'Ada');
  assert.equal(n.last_name, 'Lovelace Byron');
  assert.deepEqual(normalizeLead().issues, ['invalid_email', 'missing_company']);
});

test('normalize: guard issues for invalid, non-synthetic and missing company', () => {
  assert.deepEqual(normalizeLead({ ...base, email: 'nope-example.com' }).issues, ['invalid_email']);
  // built at runtime so no real-looking address sits in the repo
  const outside = 'someone' + '@' + 'not-synthetic.test';
  const n = normalizeLead({ ...base, email: outside });
  assert.deepEqual(n.issues, ['non_synthetic_email']);
  assert.equal(n.flags.synthetic, false);
  assert.deepEqual(normalizeLead({ ...base, company: '' }).issues, ['missing_company']);
});

test('score: hand-calculated leads', () => {
  const f = generateLeads().map(normalizeLead);
  const byId = Object.fromEntries(f.map((l) => [l.lead_id, scoreLead(l)]));
  assert.equal(byId['T-001'].score, 100); // vp 25 + size 25 + demo 30 + software 10 + phone 5 + domain 5
  assert.equal(byId['T-001'].tier, 'hot');
  assert.equal(byId['T-002'].score, 85);  // director 20 + 25 + pricing 20 + 10 + 5 + 5
  assert.equal(byId['T-006'].score, 25);  // other 0 + size 15 + other 0 + no industry + 5 + 5
  assert.equal(byId['T-006'].tier, 'cold');
  assert.equal(byId['T-004'].tier, 'warm');
});

test('score: tier boundaries and cap', () => {
  const l = (o) => ({ title: '', employees: 0, source: 'unknown', industry: '', phone: '', domain: '', ...o });
  assert.equal(scoreLead(l({ title: 'VP Sales', employees: 100, source: 'pricing_page' })).tier, 'hot'); // 25+25+20 = 70
  assert.equal(scoreLead(l({ title: 'VP Sales', employees: 100, source: 'webinar' })).score, 60);
  assert.equal(scoreLead(l({ title: 'Director', employees: 20 })).score, 35);
  assert.ok(generateLeads().map(normalizeLead).every((x) => scoreLead(x).score <= 100));
});

test('route: round robin order and wrap', () => {
  let st = { counter: 0, seen: {} };
  const out = [];
  for (let i = 0; i < 6; i++) {
    const lead = normalizeLead({ ...base, email: `p${i}@x.example.com` });
    const r = routeLead(lead, st);
    st = r.state;
    out.push(r.assignment.rep);
  }
  assert.deepEqual(out, [...PDY_REPS, PDY_REPS[0], PDY_REPS[1]]);
});

test('route: fallback and duplicates do not advance the counter; input state is not mutated', () => {
  const st0 = { counter: 1, seen: {} };
  const bad = routeLead(normalizeLead({ ...base, company: '' }), st0);
  assert.equal(bad.assignment.rep, PDY_FALLBACK);
  assert.equal(bad.assignment.reason, 'missing_company');
  assert.equal(bad.state.counter, 1);
  const first = routeLead(normalizeLead(base), st0);
  assert.equal(first.assignment.rep, PDY_REPS[1]);
  assert.equal(st0.counter, 1);
  assert.deepEqual(st0.seen, {});
  const dup = routeLead(normalizeLead({ ...base, email: 'A.B@X.EXAMPLE.COM' }), first.state);
  assert.equal(dup.assignment.duplicate, true);
  assert.equal(dup.assignment.rep, PDY_REPS[1]);
  assert.equal(dup.state.counter, 2);
});

test('route: seen map is capped', () => {
  let st = { counter: 0, seen: {} };
  for (let i = 0; i < 520; i++) st = routeLead(normalizeLead({ ...base, email: `c${i}@x.example.com` }), st).state;
  assert.equal(Object.keys(st.seen).length, 500);
  assert.equal(st.seen['c0@x.example.com'], undefined);
  assert.ok(st.seen['c519@x.example.com']);
});

test('decideWrite: order of checks', () => {
  const ok = normalizeLead(base);
  const rr = { rep: 'Avery Cole', reason: 'round_robin', duplicate: false };
  assert.equal(decideWrite(ok, rr, true, true), 'dry_run');
  assert.equal(decideWrite(ok, rr, false, false), 'writes_disabled');
  assert.equal(decideWrite(ok, rr, false, true), 'write');
  assert.equal(decideWrite(ok, { ...rr, duplicate: true }, false, true), 'duplicate_skipped');
  const bad = normalizeLead({ ...base, email: 'nope' });
  assert.equal(decideWrite(bad, rr, false, true), 'blocked'); // never written, even with both switches on
  const outside = normalizeLead({ ...base, email: 'x' + '@' + 'not-synthetic.test' });
  assert.equal(decideWrite(outside, rr, false, true), 'blocked');
});

test('buildUpsertBody: shape and batch tag', () => {
  const lead = normalizeLead({ ...base, first_name: 'a', last_name: 'b', phone: '555 0100', title: 'VP X' });
  const body = buildUpsertBody(lead, scoreLead(lead), { rep: 'Sam Patel', reason: 'round_robin' }, 'routing-v1');
  assert.equal(body.inputs.length, 1);
  assert.equal(body.inputs[0].idProperty, 'email');
  assert.equal(body.inputs[0].id, 'a.b@x.example.com');
  const p = body.inputs[0].properties;
  assert.equal(p.pdy_test_batch, 'routing-v1');
  assert.equal(p.routing_assigned_rep, 'Sam Patel');
  assert.equal(typeof p.routing_score, 'string');
  assert.equal(p.phone, '5550100');
});

test('fixture: 20 leads, all .example.com or planted-invalid, matches golden results', () => {
  const leads = generateLeads();
  assert.equal(leads.length, 20);
  const onDisk = JSON.parse(fs.readFileSync(path.join(__dirname, '../fixtures/test-leads.json'), 'utf8'));
  assert.deepEqual(onDisk, leads);
  const golden = JSON.parse(fs.readFileSync(path.join(__dirname, '../fixtures/expected-results.json'), 'utf8'));
  assert.deepEqual(simulate(leads), golden);
});

test('fixture: distribution invariants', () => {
  const r = simulate(generateLeads());
  const rr = r.filter((x) => x.reason === 'round_robin');
  assert.equal(rr.length, 17);
  const counts = {};
  rr.forEach((x) => { counts[x.assigned_rep] = (counts[x.assigned_rep] || 0) + 1; });
  const v = Object.values(counts);
  assert.ok(Math.max(...v) - Math.min(...v) <= 1, 'round robin stays balanced');
  assert.deepEqual(r.filter((x) => x.assigned_rep === 'Fallback').map((x) => x.lead_id), ['T-017', 'T-018']);
  assert.deepEqual(r.filter((x) => x.action === 'duplicate_skipped').map((x) => x.lead_id), ['T-013']);
  assert.deepEqual(r.filter((x) => x.action === 'blocked').map((x) => x.lead_id), ['T-018']);
  // 17 round-robin + T-017 (valid email, routed to Fallback and still written). T-013 duplicate and T-018 invalid email are not.
  assert.equal(r.filter((x) => x.action === 'dry_run').length, 18);
});

test('score: configurable industry terms', () => {
  const l = normalizeLead({ ...base, industry: 'Retail Tech' });
  assert.equal(scoreLead(l).breakdown.industry, 0);
  assert.equal(scoreLead(l, { industryTerms: 'retail, logistics' }).breakdown.industry, 10);
  assert.equal(scoreLead(l, { industryTerms: '' }).breakdown.industry, 0);
  assert.equal(scoreLead(normalizeLead({ ...base, industry: 'SaaS' })).breakdown.industry, 10);
});
