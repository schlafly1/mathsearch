# Build a slim per-repo decl table (name -> kind,module,line,consts) from the pilot's decls.jsonl
import json,sys
for repo in ['FLT','carleson','Lean-Atiyah-Singer']:
    out={}
    for l in open(f'../upstream/data/{repo}/decls.jsonl'):
        d=json.loads(l)
        out[d['name']]=dict(k=d['kind'],m=d['module'],l=d.get('line'),c=sorted(set(d.get('tconsts',[]))|set(d.get('vconsts',[]))),pp=d.get('pp',''),inst=d.get('inst',False))
    json.dump(out,open(f'data/{repo}.slim.json','w'))
    print(repo,len(out))
