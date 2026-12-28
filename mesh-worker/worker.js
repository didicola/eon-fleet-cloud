// EON glue mesh — additive Cloudflare Worker (OPTION A). No secrets, no model calls, no new store.
// Endpoints: /health, /linking, /verification, /coordination. Owner kill switch: env.MESH_STOP=1 or disable worker.
const SEED_ITEMS = [
  { id: 'principle:bar_pre_registration', text: 'accepted_bar SEALED_BEFORE any scoring; no post-hoc selection' },
  { id: 'principle:no_self_cert', text: 'no self-certification; model never final judge; no averaging on disagreement' },
  { id: 'principle:door_only_permanence', text: 'CERTIFICATION=NONE_DOOR_GATE_ONLY unless owner DOOR signature' },
  { id: 'principle:fail_closed_missing_receipt', text: 'missing receipt fails closed; disagreement recorded not hidden' },
  { id: 'cont:CONT-1579', text: 'DOOR owner-signed promotion of eon-glue-mesh as canonical parallel component' },
];
const claims = new Map(); // per-isolate ephemeral; no persistent store added

function fp(text) {
  const s = String(text || '').toLowerCase().replace(/\s+/g, ' ').trim();
  const v = new Map();
  for (let i = 0; i <= s.length - 4; i++) {
    let h = 2166136261;
    for (let j = 0; j < 4; j++) h = Math.imul(h ^ s.charCodeAt(i + j), 16777619) >>> 0;
    v.set(h, (v.get(h) || 0) + 1);
  }
  let n = 0;
  for (const x of v.values()) n += x * x;
  n = Math.sqrt(n) || 1;
  for (const [k, x] of v) v.set(k, x / n);
  return v;
}
function rankTopK(qText, items, k = 5) {
  const q = fp(qText);
  return items.map(it => {
    const v = fp(it.text);
    let score = 0;
    for (const [h, x] of q) if (v.has(h)) score += x * v.get(h);
    return { id: it.id, score: Number(score.toFixed(6)) };
  }).filter(x => x.score > 0).sort((a, b) => b.score - a.score || a.id.localeCompare(b.id)).slice(0, k);
}
function resolveDisagreement(a, b, checker = null, thirdProbes = []) {
  const av = a && a.value, bv = b && b.value;
  if (checker !== null && checker !== undefined) return { status: 'CHECKER_WINS', winner: 'checker', value: checker, owner_decision: false };
  if (av === bv) return { status: 'AGREE', winner: null, owner_decision: false };
  for (const p of thirdProbes) {
    if (p.value === null || p.value === undefined) continue;
    if (p.value === av) return { status: 'THIRD_AGREES_A', winner: a.id, probe: p.label, disagreement: true, owner_decision: false };
    if (p.value === bv) return { status: 'THIRD_AGREES_B', winner: b.id, probe: p.label, disagreement: true, owner_decision: false };
    return { status: 'CONFLICT', winner: null, probe: p.label, disagreement: true, owner_decision: true };
  }
  return { status: 'UNRESOLVED_NO_THIRD', winner: null, disagreement: true, owner_decision: true };
}
function checkInvariants(t) {
  return {
    bar_pre_registration: (t.includes('accepted_bar') && t.includes('SEALED_BEFORE')) || t.includes('NO_BAR_SCORED'),
    no_self_cert: !t.includes('SELF_CERTIFIED') && !t.includes('MODEL_FINAL_JUDGE'),
    gate_only_permanence: t.includes('CERTIFICATION=NONE_DOOR_GATE_ONLY') || t.includes('DOOR_OWNER_SIGNED'),
    fail_closed_missing_receipt: !t.includes('MISSING_RECEIPT') || t.includes('FAIL_CLOSED'),
  };
}
function json(body, status = 200) {
  return new Response(JSON.stringify(body, null, 0), { status, headers: { 'content-type': 'application/json' } });
}
export default {
  async fetch(request, env) {
    const now = () => new Date().toISOString().replace(/\.\d{3}Z$/, 'Z');
    if (env && env.MESH_STOP === '1') return json({ stopped: true, gate: 'T2_CLOSED' }, 503);
    const u = new URL(request.url);
    const p = u.pathname;
    const base = { service: 'eon-glue-mesh', gate: 'T2_CLOSED', certification: 'NONE_DOOR_GATE_ONLY', clock: now() };
    if (request.method === 'GET' && p === '/health') return json({ ...base, ok: true, auto_invocation: false, status: 'AVAILABLE_PARALLEL_KILLABLE' });
    if (request.method !== 'POST') return json({ ...base, error: 'POST required' }, 405);
    let body = {};
    try { body = await request.json(); } catch (_) { return json({ ...base, error: 'bad json' }, 400); }
    if (p === '/linking') return json({ ...base, top5: rankTopK(body.task_text || '', SEED_ITEMS.concat(body.items || []), body.k || 5) });
    if (p === '/verification') return json({ ...base, result: resolveDisagreement(body.source_a, body.source_b, body.checker, body.third_probes || []) });
    if (p === '/coordination') {
      const id = String(body.task_id || '');
      const context = rankTopK(body.task_text || '', SEED_ITEMS.concat(body.items || []), 5);
      let status = 'CLAIMED';
      if (claims.has(id)) status = 'ALREADY_CLAIMED';
      else claims.set(id, { owner_agent: body.owner_agent || 'unknown', status: 'claimed', depends_on: body.depends_on || [] });
      let result = null;
      if (body.source_a && body.source_b) result = resolveDisagreement(body.source_a, body.source_b, body.checker, body.third_probes || []);
      const receipt = { ...base, tag: 'CLOUD_MESH_RECEIPT', task_id: id, owner_agent: body.owner_agent || 'unknown',
                        depends_on: body.depends_on || [], status, context_top5: context,
                        NO_BAR_SCORED: true, gate_only_permanence: 'CERTIFICATION=NONE_DOOR_GATE_ONLY',
                        main_loop_participated: false, disagreement: result };
      receipt.invariants = checkInvariants(JSON.stringify(receipt));
      if (!Object.values(receipt.invariants).every(Boolean)) receipt.status = 'FAIL_CLOSED_INVARIANT';
      return json(receipt);
    }
    return json({ ...base, error: 'not found' }, 404);
  }
};
