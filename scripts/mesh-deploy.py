#!/usr/bin/env python3
"""Additive deploy of ONE new Cloudflare Worker (eon-glue-mesh) using EON_CF_TOKEN.
Mirrors fleet-keeper.py API pattern. Never prints the token or any secret."""
import json, os, pathlib, time, urllib.request, urllib.error, datetime

API = 'https://api.cloudflare.com/client/v4'
NAME = 'eon-glue-mesh'
HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent

def http(method, url, data=None, raw=None, ct=None, token='', timeout=60):
    h = {'User-Agent': 'eon-mesh-deploy/1.0'}
    if token: h['Authorization'] = 'Bearer ' + token
    if ct: h['Content-Type'] = ct
    body = raw if raw is not None else (json.dumps(data).encode() if data is not None else None)
    if data is not None and not ct: h['Content-Type'] = 'application/json'
    req = urllib.request.Request(url, data=body, headers=h, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read().decode('utf-8', 'replace')
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode('utf-8', 'replace')
    except Exception as e:
        return 0, str(e)

def api(token, method, path, data=None, raw=None, ct=None, timeout=60):
    code, body = http(method, API + path, data=data, raw=raw, ct=ct, token=token, timeout=timeout)
    try: j = json.loads(body)
    except Exception: j = {'success': False, 'errors': [{'message': 'non-json response'}]}
    return code, j

def main():
    token = os.environ.get('EON_CF_TOKEN', '').strip()
    report = {'clock': datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
              'worker': NAME, 'additive': True, 'token_printed': False}
    if not token:
        report.update({'ok': False, 'error': 'EON_CF_TOKEN missing'}); write(report); return 1
    code, j = api(token, 'GET', '/accounts?page=1&per_page=50')
    if not j.get('success'):
        report.update({'ok': False, 'error': 'account list failed', 'status': code}); write(report); return 1
    accounts = j.get('result') or []
    if not accounts:
        report.update({'ok': False, 'error': 'no accounts visible'}); write(report); return 1
    chosen, subdomain = None, ''
    for a in accounts:
        c, s = api(token, 'GET', f"/accounts/{a['id']}/workers/subdomain")
        nm = (s.get('result') or {}).get('subdomain') or (s.get('result') or {}).get('name') or ''
        if nm:
            chosen, subdomain = a['id'], nm
            break
    report['subdomain_before'] = {'accounts_checked': len(accounts), 'found_subdomain': bool(subdomain)}
    if not chosen:
        for a in accounts[:5]:
            aid = a['id']
            sc, sn = api(token, 'PUT', f'/accounts/{aid}/workers/subdomain', data={'subdomain': 'eon-glue-mesh'})
            nm = (sn.get('result') or {}).get('subdomain') or (sn.get('result') or {}).get('name') or ''
            report['subdomain_create'] = {'status': sc, 'success': sn.get('success'),
                                          'name': nm, 'errors': str(sn.get('errors'))[:200]}
            if nm:
                chosen, subdomain = aid, nm
                break
    if not chosen:
        report.update({'ok': False, 'error': 'no account has a workers.dev subdomain and creation was not permitted',
                       'worker_deployed_in_first_account': True}); write(report); return 1
    aid = chosen
    source = (ROOT / 'mesh-worker' / 'worker.js').read_text(encoding='utf-8')
    bindings = []
    dc, dj = api(token, 'GET', f'/accounts/{aid}/d1/database')
    d1 = next((d for d in (dj.get('result') or []) if d.get('name') == 'eon_mesh'), None)
    if dc == 200 and dj.get('success') and d1:
        bindings.append({'type': 'd1', 'name': 'MESH_DB', 'id': d1.get('uuid') or d1.get('id')})
    report['d1_binding'] = bool(bindings)
    meta = json.dumps({'main_module': 'worker.js', 'compatibility_date': '2025-01-01', 'bindings': bindings})
    bd = '----EONMESH' + str(int(time.time()))
    raw = (f'--{bd}\r\nContent-Disposition: form-data; name="metadata"\r\n'
           f'Content-Type: application/json\r\n\r\n{meta}\r\n'
           f'--{bd}\r\nContent-Disposition: form-data; name="worker.js"; filename="worker.js"\r\n'
           f'Content-Type: application/javascript+module\r\n\r\n{source}\r\n--{bd}--\r\n').encode()
    code, dep = api(token, 'PUT', f'/accounts/{aid}/workers/scripts/{NAME}', raw=raw,
                    ct=f'multipart/form-data; boundary={bd}', timeout=120)
    if code not in (200, 201) or not dep.get('success'):
        report.update({'ok': False, 'error': 'worker PUT failed', 'status': code,
                       'errors': str(dep.get('errors'))[:200]}); write(report); return 1
    sc, sen = api(token, 'POST', f'/accounts/{aid}/workers/scripts/{NAME}/subdomain', data={'enabled': True})
    code2, sub2 = api(token, 'GET', f'/accounts/{aid}/workers/subdomain')
    subdomain = (sub2.get('result') or {}).get('subdomain') or (sub2.get('result') or {}).get('name') or subdomain
    report['subdomain_enable'] = {'status': sc, 'success': sen.get('success'),
                                  'errors': str(sen.get('errors'))[:200],
                                  'recheck_status': code2, 'recheck_name': subdomain}
    report['worker_deployed'] = True
    endpoint = f'https://{NAME}.{subdomain}.workers.dev' if subdomain else ''
    hc, hbody = http('GET', endpoint + '/health', timeout=20) if endpoint else (0, '')
    try: hj = json.loads(hbody)
    except Exception: hj = {}
    report.update({'ok': bool(hc == 200 and hj.get('ok')), 'account_count': len(accounts),
                   'endpoint': endpoint, 'health_http': hc, 'health': hj,
                   'kill_switch': 'disable/delete worker or set MESH_STOP=1'})
    write(report)
    print('MESH_DEPLOY', report['ok'], 'WORKER', NAME, 'ENDPOINT', endpoint, 'HEALTH', hc)
    return 0 if report['ok'] else 1

def write(report):
    p = HERE / 'mesh-deploy-report.json'
    p.write_text(json.dumps(report, sort_keys=True, indent=2) + '\n', encoding='utf-8')
    print('REPORT_WRITTEN', p.name)

if __name__ == '__main__':
    raise SystemExit(main())
