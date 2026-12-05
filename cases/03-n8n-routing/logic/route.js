'use strict';
// Case 03 / n8n lead routing. Round-robin assignment to fictional reps with a Fallback queue. Pure: state in, state out.
const PDY_REPS = ['Avery Cole', 'Jordan Reyes', 'Sam Patel', 'Morgan Lee'];
const PDY_FALLBACK = 'Fallback';
const PDY_SEEN_CAP = 500;
function routeLead(lead, state) {
  const st = { counter: (state && state.counter) || 0, seen: Object.assign({}, state && state.seen) };
  if (lead.issues.length) {
    return { assignment: { rep: PDY_FALLBACK, reason: lead.issues[0], duplicate: false }, state: st };
  }
  const prior = st.seen[lead.email];
  if (prior) {
    return { assignment: { rep: prior, reason: 'duplicate_keeps_original_rep', duplicate: true }, state: st };
  }
  const rep = PDY_REPS[st.counter % PDY_REPS.length];
  st.counter += 1;
  st.seen[lead.email] = rep;
  const keys = Object.keys(st.seen);
  if (keys.length > PDY_SEEN_CAP) for (const k of keys.slice(0, keys.length - PDY_SEEN_CAP)) delete st.seen[k];
  return { assignment: { rep, reason: 'round_robin', duplicate: false }, state: st };
}
// --- exports ---
if (typeof module !== 'undefined') module.exports = { routeLead, PDY_REPS, PDY_FALLBACK };
