#!/usr/bin/env python3
"""CONT-1588 8-step delta protocol executor. D1 eon_mesh.mesh_principles via existing CF API
on the same database bound to the existing mesh worker; calls worker /coordination for A/E.
No secrets printed, no new store, no answer correctness scoring."""
import json, os, pathlib, datetime, urllib.request, urllib.error

API = 'https://api.cloudflare.com/client/v4'
WORKER = 'https://eon-glue-mesh.assorted-columnist.workers.dev/coordination'
TASK = 'A workshop has 17 bolts, uses 5 for a repair, then receives a delivery of 12 more bolts; how many bolts are in the workshop now?'
CONTROL_ID = 'CONT1588-CONTROL'
TREAT_ID = 'CONT1588-TREATMENT'
CONTROL_TEXT = 'All canonical records carry UTC clocks and receipts'
TREAT_TEXT = 'For a running quantity that is reduced and later increased, update the total step by step'
HERE = pathlib.Path(__file__).resolve().parent

def cf(token, method, path, data=None):
    h = {'Authorization': 'Bearer ' + token, 'User-Agent': 'eon-mesh-delta/1.0'}
    body = json.dumps(data).encode() if data is not None else None
    if data is not None: h['Content-Type'] = 'application/json'
    req = urllib.request.Request(API + path, data=body, headers=h, method=method)
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            return r.status, json.loads(r.read().decode('utf-8', 'replace'))
    except urllib.error.HTTPError as e:
        raw = e.read().decode('utf-8', 'replace')
        try: j = json.loads(raw)
        except Exception: j = {'success': False, 'errors': [{'message': raw[:200]}]}
        return e.code, j

def sql(token, aid, dbid, statement):
    return cf(token, 'POST', f'/accounts/{aid}/d1/database/{dbid}/query', {'sql': statement})

def call(task_id):
    body = json.dumps({'task_id': task_id, 'owner_agent': 'delta_protocol',
                       'task_text': TASK, 'depends_on': []}).encode()
    req = urllib.request.Request(WORKER, data=body,
                                 headers={'Content-Type': 'application/json', 'User-Agent': 'eon-mesh-delta/1.0',
                                          'Accept': 'application/json'}, method='POST')
    with urllib.request.urlopen(req, timeout=30) as r:
        d = json.loads(r.read().decode('utf-8', 'replace'))
    ctx = d.get('context_top5') or []
    inv = d.get('invariants') or {}
    return {'task_id': task_id, 'linking_hits': len(ctx),
            'top_score': ctx[0]['score'] if ctx else 0.0,
            'invariants_4of4': 1 if len(inv) == 4 and all(inv.values()) else 0,
            'durable_state': 1 if d.get('durable_state') else 0,
            'top_ids': [x['id'] for x in ctx]}

def mean(xs):
    return sum(xs) / len(xs) if xs else 0.0

def main():
    tok = os.environ.get('EON_CF_TOKEN', '').strip()
    now = lambda: datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    rep = {'label': 'OBSERVABLE_DELTA_ROUTING_ONLY', 'protocol': 'CONT-1588',
           'task_text': TASK, 'metrics': ['linking_hits', 'top_score', 'invariants_4of4', 'durable_state'],
           'start_clock': now(), 'token_printed': False}
    if not tok:
        rep.update({'error': 'EON_CF_TOKEN missing'}); out(rep); return 1
    _, acc = cf(tok, 'GET', '/accounts?page=1&per_page=50')
    aid, dbid = None, None
    for a in (acc.get('result') or []):
        _, scr = cf(tok, 'GET', f"/accounts/{a['id']}/workers/scripts")
        names = [x.get('id') for x in (scr.get('result') or []) if isinstance(x, dict)]
        if 'eon-glue-mesh' in names:
            aid = a['id']
            _, d1 = cf(tok, 'GET', f'/accounts/{aid}/d1/database')
            db = next((d for d in (d1.get('result') or []) if d.get('name') == 'eon_mesh'), None)
            if db: dbid = db.get('uuid') or db.get('id')
            break
    if not (aid and dbid):
        rep.update({'error': 'mesh worker or D1 database not found'}); out(rep); return 1
    rep['db_name'] = 'eon_mesh'
    # A x3 baseline
    rep['A_baseline'] = [call('CONT1588-A' + str(i)) for i in (1, 2, 3)]
    # B control edit + 1 call
    sql(tok, aid, dbid, "DELETE FROM mesh_principles WHERE principle_id='" + CONTROL_ID + "'")
    sql(tok, aid, dbid, "INSERT INTO mesh_principles (principle_id,kind,text,utility_score,evidence_ref,created_at) VALUES ('" +
        CONTROL_ID + "','CONTROL','" + CONTROL_TEXT + "',1.0,'CONT-1588','" + now() + "')")
    rep['B_control'] = call('CONT1588-B1')
    # C revert
    sql(tok, aid, dbid, "DELETE FROM mesh_principles WHERE principle_id='" + CONTROL_ID + "'")
    rep['C_revert_control'] = True
    # D treatment (one GENERIC line)
    sql(tok, aid, dbid, "DELETE FROM mesh_principles WHERE principle_id='" + TREAT_ID + "'")
    sql(tok, aid, dbid, "INSERT INTO mesh_principles (principle_id,kind,text,utility_score,evidence_ref,created_at) VALUES ('" +
        TREAT_ID + "','TREATMENT','" + TREAT_TEXT + "',1.0,'CONT-1588','" + now() + "')")
    rep['D_treatment'] = {'principle_id': TREAT_ID, 'kind': 'GENERIC', 'text': TREAT_TEXT}
    # E x3 after treatment
    rep['E_after'] = [call('CONT1588-E' + str(i)) for i in (1, 2, 3)]
    # F means/deltas
    before = mean([x['top_score'] for x in rep['A_baseline']])
    after = mean([x['top_score'] for x in rep['E_after']])
    control_delta = rep['B_control']['top_score'] - before
    inv_before = mean([x['invariants_4of4'] for x in rep['A_baseline']])
    inv_after = mean([x['invariants_4of4'] for x in rep['E_after']])
    treat_delta = after - before
    control_approx_zero = abs(control_delta) <= 0.02
    meaningful = (treat_delta >= 0.02) and (inv_after >= inv_before) and control_approx_zero
    rep['F'] = {'mean_top_score_before': round(before, 6), 'mean_top_score_after': round(after, 6),
                'treatment_delta': round(treat_delta, 6),
                'control_delta': round(control_delta, 6), 'abs_mean_control_delta': round(abs(control_delta), 6),
                'control_approx_zero': control_approx_zero,
                'mean_invariants_before': inv_before, 'mean_invariants_after': inv_after,
                'invariants_same_or_better': inv_after >= inv_before,
                'min_meaningful_threshold': 0.02, 'meaningful': meaningful}
    # G revert treatment (owner did not say keep)
    sql(tok, aid, dbid, "DELETE FROM mesh_principles WHERE principle_id='" + TREAT_ID + "'")
    rep['G_revert_treatment'] = True
    # H branch
    rep['H'] = ('SEAL_STOP_OWNER_DECIDES_MVI_LATER' if meaningful else 'SEAL_STOP_NO_BUILD')
    rep['end_clock'] = now()
    out(rep)
    print('MESH_DELTA', rep['H'], json.dumps(rep['F'], sort_keys=True))
    return 0

def out(rep):
    (HERE / 'mesh-delta-report.json').write_text(json.dumps(rep, sort_keys=True, indent=2) + '\n', encoding='utf-8')

if __name__ == '__main__':
    raise SystemExit(main())
