'use strict';
// Case 03 / n8n lead routing. Write decision and HubSpot batch-upsert body. Pure.
// Order of checks matters: a lead that cannot be written safely is never written, whatever the switches say.
function decideWrite(lead, assignment, dryRun, writeEnabled) {
  if (!lead.flags.emailValid || !lead.flags.synthetic) return 'blocked';
  if (assignment.duplicate) return 'duplicate_skipped';
  if (dryRun) return 'dry_run';
  if (writeEnabled !== true) return 'writes_disabled';
  return 'write';
}
function buildUpsertBody(lead, scored, assignment, batch) {
  const properties = {
    email: lead.email,
    firstname: lead.first_name,
    lastname: lead.last_name,
    company: lead.company,
    jobtitle: lead.title,
    pdy_test_batch: batch,
    routing_score: String(scored.score),
    routing_tier: scored.tier,
    routing_assigned_rep: assignment.rep,
    routing_reason: assignment.reason,
  };
  if (lead.phone) properties.phone = lead.phone;
  return { inputs: [{ idProperty: 'email', id: lead.email, properties }] };
}
// --- exports ---
if (typeof module !== 'undefined') module.exports = { decideWrite, buildUpsertBody };
