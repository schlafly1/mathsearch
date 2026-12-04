import json,sys,random
sys.path.insert(0,'py'); from closure import *
for repo in ['FLT','carleson','Lean-Atiyah-Singer']:
    D=load(repo); res=[]
    A={}
    for l in open(f'../upstream/data/{repo}/analysis.jsonl'):
        a=json.loads(l); A[a['name']]=a
    for n,a in A.items():
        if a.get('private') : continue
        own=closure(repo,n); defs=[o for o in own if D[o]['k']!='thm' and not D[o]['inst']]
        if len(defs)>=1 and 3<=len(own)<=40 and a.get('doc'):
            res.append((len(own),len(defs),len({D[o]['m'] for o in own}),n,a.get('usage'),a['pp'][:110].replace('\n',' ')))
    random.seed(1); res.sort()
    print(repo,len(res))
    for r in res[::max(1,len(res)//25)]: print(' ',r)
