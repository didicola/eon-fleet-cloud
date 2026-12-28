#!/usr/bin/env python3
"""Additive recon for OPTION A completion: Neon projects + Cloudflare eon-mcp script location.
Prints names/ids only; never prints tokens, connection strings, or secrets."""
import json, os, urllib.request, urllib.error

def get(url, token):
    req = urllib.request.Request(url, headers={'Authorization': 'Bearer ' + token})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, json.loads(r.read().decode('utf-8', 'replace'))
    except urllib.error.HTTPError as e:
        return e.code, {'error': e.read().decode('utf-8', 'replace')[:200]}
    except Exception as e:
        return 0, {'error': str(e)[:200]}

def main():
    out = {'neon': {}, 'cf': {}}
    nk = os.environ.get('NEON_API_KEY', '').strip()
    if nk:
        st, d = get('https://console.neon.tech/api/v2/projects', nk)
        out['neon'] = {'status': st, 'projects': [{'id': p.get('id'), 'name': p.get('name')}
                                                  for p in (d.get('projects', []) if isinstance(d, dict) else [])]}
    ck = os.environ.get('EON_CF_TOKEN', '').strip()
    if ck:
        st, d = get('https://api.cloudflare.com/client/v4/accounts?page=1&per_page=50', ck)
        accounts = (d.get('result') or []) if isinstance(d, dict) else []
        for idx, a in enumerate(accounts[:20]):
            s2, d2 = get(f"https://api.cloudflare.com/client/v4/accounts/{a['id']}/workers/scripts", ck)
            names = [x.get('id') for x in (d2.get('result') or []) if isinstance(x, dict)]
            hits = [n for n in names if n and ('eon-mcp' in n or 'eon-glue-mesh' in n)]
            if hits:
                out['cf'][str(idx)] = {'scripts': hits, 'script_count': len(names)}
    print('MESH_RECON', json.dumps(out, sort_keys=True))

if __name__ == '__main__':
    main()
