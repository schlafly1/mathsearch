"""Run a list of cases: python3 -m transplant.batch <cases.json> <workdir> [--imports original|mathlib] [--subst] [--repair N] [ids...]
Each case: {id, name, repo, decls, manual?}. Writes <workdir>/<id>/{src,lib,compile.log,state.json,result.json}."""
import json,os,sys,argparse
from .slicer import Repo
from .target import Target
from .pipeline import new_state,run_fix_loop,summarize
from .fixer import Renames

def run_case(c,work,T,rn,imports='original',subst=False,repair=0,repos={}):
    key=(c['repo'],c['decls'])
    if key not in repos: repos[key]=Repo(c['repo'],c['decls'])
    R=repos[key]
    od=os.path.join(work,c['id']); os.makedirs(od,exist_ok=True)
    ns='Transplant'+c['id']
    st=new_state(); st['imports']=imports
    man=json.load(open(c['manual'])) if c.get('manual') and os.path.exists(c['manual']) else []
    st['manual']=[e for e in man if e[0]!='__extra__']
    st['extra']=[e[1] for e in man if e[0]=='__extra__']
    if c.get('agent') and os.path.exists(c['agent']): st['agent']=json.load(open(c['agent']))
    log=open(os.path.join(od,'compile.log'),'w')
    out={'id':c['id'],'name':c['name'],'manual_edits':len(man),'agent_edits':len(st.get('agent',[]))}
    if subst:
        from .subst import substitute
        out['subst']=substitute(T,R,c['name'],st,od,ns,log,rn,analysis=c.get('analysis'))
    res=run_fix_loop(T,R,c['name'],st,od,ns=ns,log=log,renames=rn)
    if res['bad'] is not None and repair:
        from .repair import repair_loop
        out['repair']=repair_loop(T,R,c['name'],st,od,ns,log,rn,res,max_iter=repair)
        res=out['repair'].pop('_res')
    s=summarize(res,st,c['name'],R,T,od,ns); s.update(out)
    json.dump(st,open(os.path.join(od,'state.json'),'w'),indent=1)
    json.dump(s,open(os.path.join(od,'result.json'),'w'),indent=1,ensure_ascii=False)
    return s

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('cases'); ap.add_argument('work'); ap.add_argument('ids',nargs='*')
    ap.add_argument('--imports',default='original'); ap.add_argument('--subst',action='store_true'); ap.add_argument('--repair',type=int,default=0)
    ap.add_argument('--no-manual',action='store_true')
    a=ap.parse_args()
    T=Target('/workspace/leanmatch/env'); T.check(); rn=Renames()
    for c in json.load(open(a.cases)):
        if a.ids and c['id'] not in a.ids: continue
        if a.no_manual: c=dict(c,manual=None)
        s=run_case(c,a.work,T,rn,a.imports,a.subst,a.repair)
        print(c['id'],s['ok'],s['ndecl'],s['rounds'],s['secs'],s['fix_categories'],s.get('subst',{}).get('summary',''),[e['msg'][:200] for e in s['errors'][:2]],flush=True)
if __name__=='__main__': main()
