// EON glue mesh — additive Cloudflare Worker (OPTION A complete). No secrets, no model calls.
// Endpoints: /health, /linking, /verification, /coordination, /mcp (standalone MCP server).
// Durable state: env.MESH_DB (D1 eon_mesh: mesh_claims, mesh_principles). Kill switch: env.MESH_STOP=1 or disable worker.
const SEED_ITEMS = [
  { id: 'principle:bar_pre_registration', text: 'accepted_bar SEALED_BEFORE any scoring; no post-hoc selection' },
  { id: 'principle:no_self_cert', text: 'no self-certification; model never final judge; no averaging on disagreement' },
  { id: 'principle:door_only_permanence', text: 'CERTIFICATION=NONE_DOOR_GATE_ONLY unless owner DOOR signature' },
  { id: 'principle:fail_closed_missing_receipt', text: 'missing receipt fails closed; disagreement recorded not hidden' },
  { id: 'cont:CONT-1579', text: 'DOOR owner-signed promotion of eon-glue-mesh as canonical parallel component' },
];
const ephemeral = new Map(); // fallback only if D1 binding absent

function fp(text) {
  const s = String(text || '').toLowerCase().replace(/\s+/g, ' ').trim();
  const v = new Map();
  for (let i = 0; i <= s.length - 4; i++) {
    let h = 2166136261;
    for (let j = 0; j < 4; j++) h = Math.imul(h ^ s.charCodeAt(i + j), 16777619) >>> 0;
    v.set(h, (v.get(h) || 0) + 1);
  }
  let n = 0; for (const x of v.values()) n += x * x;
  n = Math.sqrt(n) || 1;
  for (const [k, x] of v) v.set(k, x / n);
  return v;
}
function rankTopK(qText, items, k = 5) {
  const q = fp(qText);
  return items.map(it => {
    const v = fp(it.text); let score = 0;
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
async function loadPrinciples(env) {
  if (!env || !env.MESH_DB) return [];
  try {
    const r = await env.MESH_DB.prepare('SELECT principle_id, text FROM mesh_principles').all();
    return (r.results || []).map(x => ({ id: 'd1:' + x.principle_id, text: String(x.text || '') }));
  } catch (_) { return []; }
}
async function claimDurable(env, id, agent, depends, now) {
  if (env && env.MESH_DB) {
    await env.MESH_DB.prepare('INSERT OR IGNORE INTO mesh_claims (claim_id, task_id, owner_agent, status, receipt_ref, created_at, closed_at) VALUES (?, ?, ?, ?, NULL, ?, NULL)')
      .bind('claim:' + id, id, agent, 'claimed', now).run();
    const row = await env.MESH_DB.prepare('SELECT claim_id, owner_agent, status FROM mesh_claims WHERE task_id = ? ORDER BY created_at LIMIT 1')
      .bind(id).first();
    if (row) return { status: row.owner_agent === agent && row.status === 'claimed' ? 'CLAIMED' : 'ALREADY_CLAIMED',
                      owner_agent: row.owner_agent, durable: true };
  }
  if (ephemeral.has(id)) return { status: 'ALREADY_CLAIMED', durable: false };
  ephemeral.set(id, { owner_agent: agent, status: 'claimed' });
  return { status: 'CLAIMED', durable: false };
}
function json(body, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });
}
async function doCoordination(env, body, now) {
  const base = { service: 'eon-glue-mesh', gate: 'T2_CLOSED', certification: 'NONE_DOOR_GATE_ONLY', clock: now };
  const id = String(body.task_id || '');
  const agent = body.owner_agent || 'unknown';
  const context = rankTopK(body.task_text || '', SEED_ITEMS.concat(await loadPrinciples(env), body.items || []), 5);
  const claim = await claimDurable(env, id, agent, body.depends_on || [], now);
  let result = null;
  if (body.source_a && body.source_b) result = resolveDisagreement(body.source_a, body.source_b, body.checker, body.third_probes || []);
  const receipt = { ...base, tag: 'CLOUD_MESH_RECEIPT', task_id: id, owner_agent: agent,
                    depends_on: body.depends_on || [], status: claim.status, durable_state: claim.durable,
                    context_top5: context, NO_BAR_SCORED: true,
                    gate_only_permanence: 'CERTIFICATION=NONE_DOOR_GATE_ONLY',
                    main_loop_participated: false, disagreement: result };
  receipt.invariants = checkInvariants(JSON.stringify(receipt));
  if (!Object.values(receipt.invariants).every(Boolean)) receipt.status = 'FAIL_CLOSED_INVARIANT';
  return receipt;
}
const MCP_TOOLS = [
  { name: 'mesh_status', description: 'Read-only health/status of the standalone EON cloud mesh MCP server. No arguments.' },
  { name: 'mesh_call', description: 'Submit one explicit non-measurement task to the EON cloud mesh parallel lane. Args: {task_text, task_id, owner_agent, depends_on}.' },
];
export default {
  async fetch(request, env) {
    const now = () => new Date().toISOString().replace(/\.\d{3}Z$/, 'Z');
    if (env && env.MESH_STOP === '1') return json({ stopped: true, gate: 'T2_CLOSED' }, 503);
    const u = new URL(request.url), p = u.pathname;
    const base = { service: 'eon-glue-mesh', gate: 'T2_CLOSED', certification: 'NONE_DOOR_GATE_ONLY', clock: now() };
    if (request.method === 'GET' && p === '/health') return json({ ...base, ok: true, auto_invocation: false, status: 'AVAILABLE_PARALLEL_KILLABLE', durable_d1: Boolean(env && env.MESH_DB), mcp_endpoint: '/mcp' });
    if (request.method === 'POST' && p === '/mcp') {
      let m = {}; try { m = await request.json(); } catch (_) { return json({ jsonrpc: '2.0', id: null, error: { code: -32700, message: 'bad json' } }, 400); }
      const id = m.id ?? null, method = m.method;
      const ok = r => json({ jsonrpc: '2.0', id, result: r });
      if (method === 'initialize') return ok({ protocolVersion: '2024-11-05', capabilities: { tools: {} }, serverInfo: { name: 'eon-glue-mesh-mcp', version: '1.0' } });
      if (method === 'ping') return ok({});
      if (method === 'tools/list') return ok({ tools: MCP_TOOLS });
      if (method === 'tools/call') {
        const name = m.params?.name, args = m.params?.arguments || {};
        if (name === 'mesh_status') return ok({ content: [{ type: 'text', text: JSON.stringify({ ...base, ok: true, durable_d1: Boolean(env && env.MESH_DB), tools: MCP_TOOLS.map(t => t.name) }) }] });
        if (name === 'mesh_call') {
          const rec = await doCoordination(env, args, now());
          return ok({ content: [{ type: 'text', text: JSON.stringify(rec) }] });
        }
        return json({ jsonrpc: '2.0', id, error: { code: -32601, message: 'unknown tool' } }, 404);
      }
      return json({ jsonrpc: '2.0', id, error: { code: -32601, message: 'unknown method' } }, 404);
    }
    if (request.method !== 'POST') return json({ ...base, error: 'POST required' }, 405);
    let body = {}; try { body = await request.json(); } catch (_) { return json({ ...base, error: 'bad json' }, 400); }
    if (p === '/linking') return json({ ...base, top5: rankTopK(body.task_text || '', SEED_ITEMS.concat(await loadPrinciples(env), body.items || []), body.k || 5) });
    if (p === '/verification') return json({ ...base, result: resolveDisagreement(body.source_a, body.source_b, body.checker, body.third_probes || []) });
    if (p === '/coordination') return json(await doCoordination(env, body, now()));
    return json({ ...base, error: 'not found' }, 404);
  }
};
