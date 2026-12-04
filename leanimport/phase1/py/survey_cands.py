import json,sys,csv
sys.path.insert(0,'py'); from closure import *
rows=list(csv.DictReader(open('../upstream/candidates.csv')))
for r in rows:
    if r['manual_verdict'] in('real','plausible','bundle_only'):
        D=load(r['repo']); own=closure(r['repo'],r['name'])
        defs=[o for o in own if D[o]['k']!='thm']
        print(r['repo'],r['rank'],r['manual_verdict'],r['name'],len(own),'defs',len(defs),'mods',len({D[o]['m'] for o in own}))
