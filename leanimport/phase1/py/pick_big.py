import json,sys
sys.path.insert(0,'py'); from closure import *
for repo in ['FLT','carleson','Lean-Atiyah-Singer']:
    D=load(repo); res=[]
    for n,d in D.items():
        if n=='__repo__' or d['k']!='thm' or not d.get('l') or n.startswith('_private'): continue
        if not d['pp'] or len(d['pp'])>400: continue
        own=closure(repo,n)
        if 60<=len(own)<=250:
            res.append((len(own),len({D[o]['m'] for o in own}),n,d['pp'][:100].replace('\n',' ')))
    res.sort()
    print(repo,len(res))
    for r in res[::max(1,len(res)//12)]: print(' ',r)
