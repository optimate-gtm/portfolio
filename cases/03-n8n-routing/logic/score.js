'use strict';
// Case 03 / n8n lead routing. Rule-based lead score, 0-100. Weights approved by David 2026-11-22 (rules v1). Industry terms come from the Config node (config.industryTerms, comma-separated).
function scoreLead(lead, opts) {
  const terms = ((opts && opts.industryTerms !== undefined ? opts.industryTerms : 'software,saas,cloud,data,analytics') + '')
    .split(',').map((x) => x.trim().toLowerCase()).filter(Boolean);
  const t = lead.title || '';
  let seniority = 0;
  if (/\b(chief|ceo|cro|cmo|cfo|coo|cto|founder|owner|president)\b/i.test(t)) seniority = 25;
  else if (/\b(vp|vice president|head of)\b/i.test(t)) seniority = 25;
  else if (/\bdirector\b/i.test(t)) seniority = 20;
  else if (/\b(manager|lead)\b/i.test(t)) seniority = 10;

  const n = lead.employees || 0;
  let size = 0;
  if (n >= 501) size = 20;
  else if (n >= 51) size = 25;
  else if (n >= 11) size = 15;

  const sourcePoints = { demo_request: 30, pricing_page: 20, webinar: 10, content_download: 5 };
  const source = sourcePoints[lead.source] || 0;
  const ind = (lead.industry || '').toLowerCase();
  const industry = terms.some((x) => ind.indexOf(x) !== -1) ? 10 : 0;
  const phone = lead.phone ? 5 : 0;
  const domain = lead.domain ? 5 : 0;

  const score = seniority + size + source + industry + phone + domain;
  const tier = score >= 70 ? 'hot' : score >= 40 ? 'warm' : 'cold';
  return { score, tier, breakdown: { seniority, size, source, industry, phone, domain }, rules_version: 'v1' };
}
// --- exports ---
if (typeof module !== 'undefined') module.exports = { scoreLead };
