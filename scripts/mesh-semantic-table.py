#!/usr/bin/env python3
"""One-time offline semantic comparison table via existing Workers AI embeddings.
Diagnostic only: no worker deploy, no D1 change, no second delta, no scoring against spent bar."""
import json, os, pathlib, datetime, math, urllib.request, urllib.error

API = 'https://api.cloudflare.com/client/v4'
HERE = pathlib.Path(__file__).resolve().parent
TASK = 'A workshop has 17 bolts, uses 5 for a repair, then receives a delivery of 12 more bolts; how many bolts are in the workshop now?'
ITEMS = [
    ('principle:bar_pre_registration', 'accepted_bar SEALED_BEFORE any scoring; no post-hoc selection'),
    ('principle:no_self_cert', 'no self-certification; model never final judge; no averaging on disagreement'),
    ('principle:door_only_permanence', 'CERTIFICATION=NONE_DOOR_GATE_ONLY unless owner DOOR signature'),
    ('principle:fail_closed_missing_receipt', 'missing receipt fails closed; disagreement recorded not hidden'),
    ('d1:DOOR-MARKER-1579', 'DOOR owner-signed mesh promotion'),
    ('CONT1588-CONTROL', 'All canonical records carry UTC clocks and receipts'),
    ('CONT1588-TREATMENT', 'For a running quantity that is reduced and later increased, update the total step by step'),
]
MODELS = ['@cf/baai/bge-small-en-v1.5', '@cf/qwen/qwen3-embedding-0.6b']

def embed(token, aid, model, texts):
    req = urllib.request.Request(API + f'/accounts/{aid}/ai/run/{model}',
                                 data=json.dumps({'text': texts}).encode(),
                                 headers={'Authorization': 'Bearer ' + token, 'Content-Type': 'application/json'},
                                 method='POST')
    with urllib.request.urlopen(req, timeout=60) as r:
        d = json.loads(r.read().decode('utf-8', 'replace'))
    if not d.get('success'):
        raise RuntimeError('embed failed: ' + str(d.get('errors'))[:160])
    return d['result']['data']

def cosine(a, b):
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(y * y for y in b)) or 1.0
    return dot / (na * nb)

def main():
    tok = os.environ.get('EON_CF_TOKEN', '').strip()
    rep = {'clock': datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
           'label': 'ONE_TIME_OFFLINE_SEMANTIC_COMPARISON', 'token_printed': False,
           'task_text': TASK,
           'hash_shingle_reference_CONT1598': {
               'baseline_top_score': 0.040616, 'control_top_score': 0.044862,
               'treatment_top_score': 0.058516, 'treatment_delta': 0.0179,
               'control_abs_delta': 0.004246, 'bar_spent': True, 'no_new_bar': True}}
    if not tok:
        rep['error'] = 'EON_CF_TOKEN missing'; out(rep); return 1
    req = urllib.request.Request(API + '/accounts?page=1&per_page=50', headers={'Authorization': 'Bearer ' + tok})
    with urllib.request.urlopen(req, timeout=25) as r:
        acc = json.loads(r.read().decode('utf-8', 'replace'))
    aid = (acc.get('result') or [{}])[0].get('id')
    texts = [TASK] + [t for _, t in ITEMS]
    rep['models'] = {}
    for model in MODELS:
        vecs = embed(tok, aid, model, texts)
        tv = vecs[0]
        table = []
        for (ident, text), v in zip(ITEMS, vecs[1:]):
            table.append({'id': ident, 'cosine': round(cosine(tv, v), 6), 'dim': len(v)})
        table.sort(key=lambda x: -x['cosine'])
        rep['models'][model] = {'dim': len(tv), 'table': table,
                                'top': table[0] if table else None,
                                'treatment_rank': next((i + 1 for i, x in enumerate(table) if x['id'] == 'CONT1588-TREATMENT'), None)}
    out(rep)
    for m, d in rep['models'].items():
        print('SEMANTIC_TABLE', m, 'TOP', d['top'], 'TREATMENT_RANK', d['treatment_rank'])
    return 0

def out(rep):
    (HERE / 'mesh-semantic-table-report.json').write_text(json.dumps(rep, sort_keys=True, indent=2) + '\n', encoding='utf-8')

if __name__ == '__main__':
    raise SystemExit(main())
