"""Phase-2 version-drift test: python3 -m transplant.drift <repo_dir> <deps.jsonl> <cases.json> <workdir> [ids]"""
import json,os,sys
from .slicer import Repo
from .target import Target
from .pipeline import new_state,run_fix_loop,summarize
from .fixer import Renames
def main():
    repo,deps,cases,work=sys.argv[1:5]; ids=sys.argv[5:]
    R=Repo(repo,deps); T=Target('/workspace/leanmatch/env'); T.check(); rn=Renames()
    for c in json.load(open(cases)):
        if ids and c['id'] not in ids: continue
        od=os.path.join(work,c['id']); os.makedirs(od,exist_ok=True)
        st=new_state(); st['imports']=os.environ.get('TP_IMPORTS','mathlib')
        mp=os.path.join(os.path.dirname(cases),'manual',c['id']+'.json')
        if os.path.exists(mp): st['manual']=json.load(open(mp))
        log=open(os.path.join(od,'compile.log'),'w')
        res=run_fix_loop(T,R,c['name'],st,od,ns='Transplant'+c['id'],log=log,renames=rn)
        s=summarize(res,st,c['name'],R,T,od,'Transplant'+c['id'])
        s.update(id=c['id'],name=c['name'],manual_edits=len(st['manual']))
        json.dump(st,open(os.path.join(od,'state.json'),'w'),indent=1)
        json.dump(s,open(os.path.join(od,'result.json'),'w'),indent=1,ensure_ascii=False)
        print(c['id'],s['ok'],s['ndecl'],s['rounds'],s['secs'],s['fix_categories'],[e['msg'][:200] for e in s['errors'][:2]],flush=True)
if __name__=='__main__': main()
