#!/usr/bin/env python3
"""Read-only diagnostic: Workers AI embeddings reachability via EON_CF_TOKEN.
No build, no store, no secret printed; at most one tiny probe per candidate model."""
import json, os, pathlib, time, datetime, urllib.request, urllib.error

API = 'https://api.cloudflare.com/client/v4'
HERE = pathlib.Path(__file__).resolve().parent
MODELS = ['@cf/qwen/qwen3-embedding-0.6b', '@cf/baai/bge-small-en-v1.5', '@cf/baai/bge-base-en-v1.5']

def cf(token, method, path, data=None):
    h = {'Authorization': 'Bearer ' + token, 'User-Agent': 'eon-ai-probe/1.0'}
    body = json.dumps(data).encode() if data is not None else None
    if data is not None: h['Content-Type'] = 'application/json'
    req = urllib.request.Request(API + path, data=body, headers=h, method=method)
    t0 = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read().decode('utf-8', 'replace')), round((time.monotonic() - t0) * 1000)
    except urllib.error.HTTPError as e:
        raw = e.read().decode('utf-8', 'replace')
        try: j = json.loads(raw)
        except Exception: j = {'errors': [{'message': raw[:160]}]}
        return e.code, j, round((time.monotonic() - t0) * 1000)
    except Exception as e:
        return 0, {'errors': [{'message': str(e)[:120]}]}, round((time.monotonic() - t0) * 1000)

def main():
    tok = os.environ.get('EON_CF_TOKEN', '').strip()
    rep = {'clock': datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
           'token_printed': False, 'accounts': [], 'models': [], 'quota': {}}
    if not tok:
        rep['error'] = 'EON_CF_TOKEN missing'; out(rep); return 1
    st, acc, _ = cf(tok, 'GET', '/accounts?page=1&per_page=50')
    accounts = (acc.get('result') or []) if acc.get('success') else []
    rep['account_count'] = len(accounts)
    if not accounts:
        rep['error'] = 'account list failed'; rep['list_status'] = st; out(rep); return 1
    # (a) Workers AI enablement check on each account via /ai/models (read-only)
    ai_accounts = []
    for a in accounts[:20]:
        aid = a['id']
        s, m, ms = cf(tok, 'GET', f'/accounts/{aid}/ai/models')
        ok = (s == 200 and m.get('success'))
        rep['accounts'].append({'index': len(rep['accounts']), 'ai_models_status': s, 'ai_enabled': ok,
                                'model_count': len(m.get('result') or []) if ok else 0})
        if ok: ai_accounts.append(aid)
    rep['ai_enabled_account_count'] = len(ai_accounts)
    # (b) tiny embedding probe on first AI-enabled account
    if ai_accounts:
        aid = ai_accounts[0]
        for model in MODELS:
            for shape, payload in [('text', {'text': ['test']}), ('input', {'input': ['test']})]:
                s, j, ms = cf(tok, 'POST', f'/accounts/{aid}/ai/run/{model}', payload)
                dim = None
                res = j.get('result') or {}
                v = (res.get('data') or [None])[0] if isinstance(res, dict) else None
                if isinstance(v, list): dim = len(v)
                elif isinstance(res, list) and res and isinstance(res[0], list): dim = len(res[0])
                rec = {'model': model, 'shape': shape, 'status': s, 'success': bool(j.get('success')),
                       'latency_ms': ms, 'vector_dim': dim,
                       'errors': str(j.get('errors'))[:180] if not j.get('success') else ''}
                rep['models'].append(rec)
                print('AI_PROBE', model, shape, s, 'dim', dim, 'ms', ms)
                if j.get('success') and dim:
                    break
    # (c) quota/usage endpoints (best effort; Cloudflare may not expose)
    if ai_accounts:
        for ep in ['/accounts/' + ai_accounts[0] + '/ai/usage', '/accounts/' + ai_accounts[0] + '/ai']:
            s, j, _ = cf(tok, 'GET', ep)
            rep['quota'][ep.split('/')[-1]] = {'status': s, 'success': bool(j.get('success')),
                                                'note': 'usage fields not exposed' if s != 200 else 'ok'}
    out(rep)
    return 0

def out(rep):
    (HERE / 'mesh-ai-probe-report.json').write_text(json.dumps(rep, sort_keys=True, indent=2) + '\n', encoding='utf-8')
    print('AI_PROBE_REPORT_WRITTEN')

if __name__ == '__main__':
    raise SystemExit(main())
