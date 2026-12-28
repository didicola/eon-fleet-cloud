#!/usr/bin/env python3
"""Additive D1 database + 2 tables for eon-glue-mesh using existing EON_CF_TOKEN.
Never prints tokens or secret values. Fail closed on permission errors."""
import json, os, pathlib, datetime, urllib.request, urllib.error

API = 'https://api.cloudflare.com/client/v4'
HERE = pathlib.Path(__file__).resolve().parent

def api(token, method, path, data=None):
    h = {'Authorization': 'Bearer ' + token, 'User-Agent': 'eon-mesh-d1/1.0'}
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
    except Exception as e:
        return 0, {'success': False, 'errors': [{'message': str(e)[:200]}]}

def main():
    token = os.environ.get('EON_CF_TOKEN', '').strip()
    rep = {'clock': datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
           'db_name': 'eon_mesh', 'additive': True, 'token_printed': False}
    if not token:
        rep.update({'ok': False, 'error': 'EON_CF_TOKEN missing'}); out(rep); return 1
    st, j = api(token, 'GET', '/accounts?page=1&per_page=50')
    accounts = (j.get('result') or []) if j.get('success') else []
    aid = None
    for a in accounts:
        s2, j2 = api(token, 'GET', f"/accounts/{a['id']}/workers/scripts")
        names = [x.get('id') for x in (j2.get('result') or []) if isinstance(x, dict)]
        if s2 == 200 and j2.get('success') and 'eon-glue-mesh' in names:
            aid = a['id']; break
    if not aid:
        rep.update({'ok': False, 'error': 'mesh worker account not found'}); out(rep); return 1
    st, lst = api(token, 'GET', f'/accounts/{aid}/d1/database')
    if not lst.get('success'):
        rep.update({'ok': False, 'status': st, 'error': 'D1_PERMISSION_INSUFFICIENT',
                    'errors': str(lst.get('errors'))[:200]}); out(rep); return 1
    db = next((d for d in (lst.get('result') or []) if d.get('name') == 'eon_mesh'), None)
    if not db:
        st, cr = api(token, 'POST', f'/accounts/{aid}/d1/database', {'name': 'eon_mesh'})
        if not cr.get('success'):
            rep.update({'ok': False, 'status': st, 'error': 'D1_PERMISSION_INSUFFICIENT',
                        'errors': str(cr.get('errors'))[:200]}); out(rep); return 1
        db = cr.get('result') or {}
    dbid = db.get('uuid') or db.get('id')
    rep['db_id_prefix'] = str(dbid)[:12]
    sqls = [
        'CREATE TABLE IF NOT EXISTS mesh_claims (claim_id TEXT PRIMARY KEY, task_id TEXT, owner_agent TEXT, status TEXT, receipt_ref TEXT, created_at TEXT, closed_at TEXT)',
        'CREATE TABLE IF NOT EXISTS mesh_principles (principle_id TEXT PRIMARY KEY, kind TEXT, text TEXT, utility_score REAL, evidence_ref TEXT, created_at TEXT)',
    ]
    for sql in sqls:
        s, r = api(token, 'POST', f'/accounts/{aid}/d1/database/{dbid}/query', {'sql': sql})
        if not r.get('success'):
            rep.update({'ok': False, 'error': 'D1_PERMISSION_INSUFFICIENT', 'status': s,
                        'errors': str(r.get('errors'))[:200]}); out(rep); return 1
    rep['tables'] = ['mesh_claims', 'mesh_principles']
    now = datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    marker = "INSERT OR REPLACE INTO mesh_principles (principle_id, kind, text, utility_score, evidence_ref, created_at) VALUES ('DOOR-MARKER-1579','DOOR_MARKER','DOOR owner-signed mesh promotion',1.0,'CONT-1579','" + now + "')"
    api(token, 'POST', f'/accounts/{aid}/d1/database/{dbid}/query', {'sql': marker})
    s, rd = api(token, 'POST', f'/accounts/{aid}/d1/database/{dbid}/query',
                {'sql': 'SELECT principle_id, kind, evidence_ref FROM mesh_principles'})
    rep['marker_readback'] = (rd.get('result') or [{}])[0].get('results') if rd.get('success') else None
    tclaim = "INSERT INTO mesh_claims (claim_id, task_id, owner_agent, status, receipt_ref, created_at) VALUES ('TEST-CLAIM-001','T-TEST','self_check','claimed',NULL,'" + now + "')"
    api(token, 'POST', f'/accounts/{aid}/d1/database/{dbid}/query', {'sql': tclaim})
    s, rc = api(token, 'POST', f'/accounts/{aid}/d1/database/{dbid}/query',
                {'sql': "SELECT claim_id, task_id, status FROM mesh_claims WHERE claim_id='TEST-CLAIM-001'"})
    rep['claim_test_readback'] = (rc.get('result') or [{}])[0].get('results') if rc.get('success') else None
    api(token, 'POST', f'/accounts/{aid}/d1/database/{dbid}/query',
        {'sql': "DELETE FROM mesh_claims WHERE claim_id='TEST-CLAIM-001'"})
    rep['ok'] = bool(rep['marker_readback'] and rep['claim_test_readback'])
    rep['durable_binding_next'] = 'bind eon_mesh to eon-glue-mesh worker'
    out(rep)
    print('MESH_D1', rep['ok'], 'TABLES', ','.join(rep['tables']))
    return 0 if rep['ok'] else 1

def out(rep):
    (HERE / 'mesh-d1-report.json').write_text(json.dumps(rep, sort_keys=True, indent=2) + '\n', encoding='utf-8')

if __name__ == '__main__':
    raise SystemExit(main())
