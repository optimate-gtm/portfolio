'use strict';
// Case 03 / n8n lead routing. Runs the fixture through the same logic the workflow uses (dry run, fresh state).
// `node build/simulate.js --write` regenerates fixtures/test-leads.json and fixtures/expected-results.json.
const fs = require('fs');
const path = require('path');
const { normalizeLead } = require('../logic/normalize');
const { scoreLead } = require('../logic/score');
const { routeLead } = require('../logic/route');
const { decideWrite } = require('../logic/payload');
const { generateLeads } = require('../fixtures/generate_leads');

function simulate(leads, dryRun = true, writeEnabled = false) {
  let state = { counter: 0, seen: {} };
  return leads.map((raw) => {
    const lead = normalizeLead(raw);
    const scored = scoreLead(lead);
    const routed = routeLead(lead, state);
    state = routed.state;
    return {
      lead_id: lead.lead_id,
      email: lead.email,
      score: scored.score,
      tier: scored.tier,
      assigned_rep: routed.assignment.rep,
      reason: routed.assignment.reason,
      action: decideWrite(lead, routed.assignment, dryRun, writeEnabled),
    };
  });
}
if (require.main === module) {
  const leads = generateLeads();
  const results = simulate(leads);
  if (process.argv.includes('--write')) {
    const dir = path.join(__dirname, '..', 'fixtures');
    fs.writeFileSync(path.join(dir, 'test-leads.json'), JSON.stringify(leads, null, 2) + '\n');
    fs.writeFileSync(path.join(dir, 'expected-results.json'), JSON.stringify(results, null, 2) + '\n');
    console.log('wrote fixtures');
  }
  console.table(results);
}
module.exports = { simulate };
