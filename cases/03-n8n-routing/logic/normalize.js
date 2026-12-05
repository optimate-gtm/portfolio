'use strict';
// Case 03 / n8n lead routing. Pure lead normalization, no I/O.
// Inlined into the n8n Code node by build/build_workflows.js. Keep it dependency-free: n8n's sandbox has no module loader.
function normalizeLead(raw) {
  raw = raw || {};
  const str = (v) => (v === undefined || v === null ? '' : String(v)).replace(/\s+/g, ' ').trim();
  const titleCase = (v) => str(v).toLowerCase().replace(/(^|[\s'-])([a-z])/g, (m, p, c) => p + c.toUpperCase());

  let first = str(raw.first_name !== undefined ? raw.first_name : raw.firstname);
  let last = str(raw.last_name !== undefined ? raw.last_name : raw.lastname);
  if ((!first || !last) && raw.name) {
    const parts = str(raw.name).split(' ');
    first = first || parts.shift() || '';
    last = last || parts.join(' ');
  }

  const email = str(raw.email).toLowerCase().replace(/\s/g, '');
  const emailValid = /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email);
  const synthetic = emailValid && email.endsWith('.example.com');

  const domain = str(raw.website || raw.domain).toLowerCase()
    .replace(/^[a-z]+:\/\//, '').replace(/^www\./, '').split(/[\/?#]/)[0];

  let employees = 0;
  if (typeof raw.employees === 'number') {
    employees = Number.isFinite(raw.employees) && raw.employees > 0 ? Math.floor(raw.employees) : 0;
  } else {
    const m = str(raw.employees).replace(/,/g, '').match(/\d+/); // ranges use the lower bound
    employees = m ? parseInt(m[0], 10) : 0;
  }

  const c = str(raw.country).toLowerCase().replace(/\./g, '');
  const countryMap = { us: 'US', usa: 'US', 'united states': 'US', uk: 'GB', gb: 'GB', 'united kingdom': 'GB', ca: 'CA', canada: 'CA' };
  const country = countryMap[c] || str(raw.country).toUpperCase();

  const s = str(raw.source).toLowerCase().replace(/[\s-]+/g, '_');
  let source = 'unknown';
  if (s) {
    if (/demo/.test(s)) source = 'demo_request';
    else if (/pricing/.test(s)) source = 'pricing_page';
    else if (/webinar/.test(s)) source = 'webinar';
    else if (/content|ebook|whitepaper|download|guide/.test(s)) source = 'content_download';
    else source = 'other';
  }

  const company = str(raw.company);
  const issues = [];
  if (!emailValid) issues.push('invalid_email');
  else if (!synthetic) issues.push('non_synthetic_email');
  if (!company) issues.push('missing_company');

  return {
    lead_id: str(raw.lead_id),
    email,
    first_name: titleCase(first),
    last_name: titleCase(last),
    company,
    domain,
    phone: str(raw.phone).replace(/[^\d+]/g, ''),
    title: str(raw.title),
    industry: str(raw.industry).toLowerCase(),
    employees,
    country,
    source,
    flags: { emailValid, synthetic },
    issues,
  };
}
// --- exports ---
if (typeof module !== 'undefined') module.exports = { normalizeLead };
