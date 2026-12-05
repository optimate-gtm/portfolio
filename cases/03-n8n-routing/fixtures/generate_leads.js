'use strict';
// Case 03 / n8n lead routing. 20 fictional leads, deterministic. All people, companies and numbers are invented.
// Planted cases: T-013 duplicate of T-003 (case and spacing), T-017 missing company, T-018 invalid email,
// messy phone/country/source/employee formats elsewhere.
function generateLeads() {
  const row = (lead_id, first_name, last_name, email, company, website, phone, title, industry, employees, country, source) =>
    ({ lead_id, first_name, last_name, email, company, website, phone, title, industry, employees, country, source });
  return [
    row('T-001', 'Marisol', 'Quenby', 'marisol.quenby@tallowmere.example.com', 'Tallowmere Cloud', 'https://www.tallowmere.example.com', '(512) 555-0141', 'VP Revenue Operations', 'software', 320, 'usa', 'Demo Request'),
    row('T-002', 'Idris', 'Vandermeer', 'idris.vandermeer@corvane.example.com', 'Corvane Analytics', 'corvane.example.com', '512-555-0142', 'Director of Sales Operations', 'data analytics', 140, 'US', 'pricing page'),
    row('T-003', 'Oksana', 'Pell', 'oksana.pell@fennick.example.com', 'Fennick Labs', 'https://fennick.example.com/', '', 'Head of Growth', 'SaaS', '58', 'United States', 'webinar'),
    row('T-004', 'Lowell', 'Brandt', 'lowell.brandt@harrowgate.example.com', 'Harrowgate Logistics Software', '', '+1 415 555 0144', 'Marketing Manager', 'logistics software', 220, 'CA', 'content_download'),
    row('T-005', 'Tamsin', 'Whitlock', 'tamsin.whitlock@quillfeather.example.com', 'Quillfeather Systems', 'www.quillfeather.example.com', '020 7946 0145', 'Chief Revenue Officer', 'software', '1,200', 'uk', 'demo_request'),
    row('T-006', 'Bram', 'Estevez', 'bram.estevez@ashgrove.example.com', 'Ashgrove Retail Tech', 'ashgrove.example.com', '312-555-0146', 'Account Executive', 'retail tech', 35, 'US', 'Cold list'),
    row('T-007', 'Nadia', 'Fairweather', 'nadia.fairweather@yarrowfield.example.com', 'Yarrowfield Health Software', 'https://yarrowfield.example.com', '(646) 555-0147', 'Revenue Operations Manager', 'healthcare software', '51-200', 'US', 'Demo request'),
    row('T-008', 'Cormac', 'Lindqvist', 'cormac.lindqvist@dunmore.example.com', 'Dunmore Robotics Software', 'dunmore.example.com', '', 'Founder', 'software', 8, 'US', 'pricing'),
    row('T-009', 'Jun', 'Halloran', 'jun.halloran@marlowe.example.com', 'Marlowe Fintech Tools', 'marlowe.example.com', '206-555-0149', 'Intern', 'fintech software', 90, 'US', 'ebook'),
    row('T-010', 'Petra', 'Szymanski', 'petra.szymanski@oldacre.example.com', 'Oldacre Cloud', 'https://www.oldacre.example.com', '604 555 0150', 'VP Marketing', 'cloud', 480, 'Canada', 'Webinar'),
    row('T-011', 'Elias', 'Thorne', 'elias.thorne@pennywhistle.example.com', 'Pennywhistle Data', 'pennywhistle.example.com', '737-555-0151', 'Director of Demand Generation', 'data', 260, 'US', 'demo_request'),
    row('T-012', 'Rosalind', 'Achterberg', 'rosalind.achterberg@gantryvale.example.com', 'Gantry & Vale Packaging', 'gantryvale.example.com', '', 'Sales Manager', 'packaging', 75, 'US', 'pricing_page'),
    row('T-013', 'oksana', 'PELL', ' Oksana.Pell@FENNICK.EXAMPLE.COM ', 'Fennick Labs', 'fennick.example.com', '', 'Head of Growth', 'SaaS', '58', 'US', 'demo request'),
    row('T-014', 'Wendell', 'Pryce', 'wendell.pryce@stonebridge.example.com', 'Stonebridge Learning Software', 'stonebridge.example.com', '+44 20 7946 0154', 'CEO', 'software', 45, 'GB', 'demo_request'),
    row('T-015', 'Ingrid', 'Calloway', 'ingrid.calloway@mossfield.example.com', 'Mossfield Cloud', 'mossfield.example.com', '303-555-0155', 'Director of RevOps', 'cloud software', 610, 'US', 'pricing page'),
    row('T-016', 'Teodoro', 'Ashby', 'teodoro.ashby@brackenridge.example.com', 'Brackenridge Software', 'brackenridge.example.com', '', 'Operations Lead', 'software', 130, 'US', 'whitepaper'),
    row('T-017', 'Fiona', 'Marsh', 'fiona.marsh@nocompany.example.com', '', '', '801-555-0157', 'Sales Director', 'software', 200, 'US', 'demo_request'),
    row('T-018', 'Hanna', 'Voss', 'hanna.voss-example.com', 'Lindenhall Software', 'lindenhall.example.com', '801-555-0158', 'VP Sales', 'software', 150, 'US', 'demo_request'),
    row('T-019', 'Kofi', 'Lindahl', 'kofi.lindahl@vantagereach.example.com', 'Vantage Reach Systems', 'vantagereach.example.com', '415-555-0159', 'Head of Revenue', 'software', 95, 'US', 'webinar'),
    row('T-020', 'Sabine', 'Ostrander', 'sabine.ostrander@eldermoor.example.com', 'Eldermoor Analytics', 'eldermoor.example.com', '917-555-0160', 'VP Sales', 'analytics', 340, 'US', 'demo request'),
  ];
}
// --- exports ---
if (typeof module !== 'undefined') module.exports = { generateLeads };
