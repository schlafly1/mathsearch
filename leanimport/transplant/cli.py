"""Lemma import assistant.

  python3 -m transplant.cli --repo <source repo> --decl <full name> --out <dir>
        [--target /workspace/leanmatch/env] [--decls deps.jsonl] [--build] [--imports original|mathlib]
        [--subst] [--analysis analysis.jsonl] [--repair N] [--manual edits.json] [--rounds N]

Produces <out>/src/<NS>/... (one file per source module in the slice), <out>/<Last>.lean (all modules
concatenated into one file, compiled as a check), <out>/report.md, <out>/result.json, <out>/state.json, <out>/compile.log."""
import argparse,json,os,re,subprocess,sys,time
from .slicer import Repo,repo_prefixes,IMP_RE
from .target import Target
from .pipeline import new_state,run_fix_loop,summarize
from .fixer import Renames,category

HERE=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def find_module(repo,decl,prefixes):
    """source-level guess of the module declaring `decl` (last component, then namespace check)"""
    last=re.escape(decl.rsplit('.',1)[-1])
    rx=re.compile(r'^\s*(?:@\[[^\]]*\]\s*)*(?:(?:private|protected|noncomputable|nonrec|public)\s+)*(?:theorem|lemma|def|abbrev|instance|structure|class|inductive)\s+(?:[\w.]*\.)?'+last+r'(?![\w\'])',re.M)
    hits=[]
    for p in prefixes:
        base=os.path.join(repo,p)
        for root,_,fs in os.walk(base):
            for f in fs:
                if f.endswith('.lean'):
                    path=os.path.join(root,f)
                    try: txt=open(path).read()
                    except Exception: continue
                    if rx.search(txt): hits.append(os.path.relpath(path,repo)[:-5].replace('/','.'))
    return hits

def build_and_extract(repo,decl,prefixes,out,log):
    """run the repo's own toolchain: cache get + build the declaring module + Deps.lean extraction"""
    env=dict(os.environ,PATH=os.path.expanduser('~/.elan/bin')+':'+os.environ['PATH'])
    mods=find_module(repo,decl,prefixes)
    if not mods: raise SystemExit(f'could not find a module declaring {decl} under {prefixes}')
    log.write(f'candidate modules: {mods}\n')
    def sh(cmd,timeout=7200):
        log.write(f'$ {cmd}\n'); log.flush()
        r=subprocess.run(['bash','-c',cmd],cwd=repo,env=env,capture_output=True,text=True,timeout=timeout)
        log.write(r.stdout[-4000:]+r.stderr[-4000:]+'\n'); return r.returncode
    if os.path.exists(os.path.join(repo,'.lake','packages','mathlib')) or 'mathlib' in open(os.path.join(repo,'lake-manifest.json')).read():
        sh('lake exe cache get')
    if sh('lake build '+' '.join(mods))!=0: raise SystemExit(f'lake build failed, see {out}/compile.log')
    deps=os.path.join(out,'deps.jsonl')
    sh(f'lake env lean --run {HERE}/lean/Deps.lean {deps} {",".join(mods)} {",".join(prefixes)}')
    if not os.path.exists(deps): raise SystemExit('dependency extraction failed')
    return deps

def combine(files,order,ns,out,last,T):
    """concatenate the slice modules into one file (each module body in its own section)"""
    imps=[];bodies=[]
    for m in order:
        p,rel,cmap=files[m]
        txt=open(p).read().split('\n')
        if txt and txt[0].strip()=='module': return None
        body=[]
        for l in txt:
            mm=IMP_RE.match(l)
            if mm:
                if not mm.group(2).startswith(ns+'.') and l.strip() not in imps: imps.append(l.strip())
            else: body.append(l)
        bodies.append(f'-- ===== from {m}\nsection\n'+'\n'.join(body).strip()+'\nend\n')
    path=os.path.join(out,last+'.lean')
    open(path,'w').write('\n'.join(imps)+'\n\n'+'\n'.join(bodies))
    rc,txt=T.run_file(path,os.path.join(out,'lib'))
    errs=[l for l in txt.split('\n') if ': error' in l]
    return dict(path=path,ok=(rc==0 and not errs),first_error=errs[0][:300] if errs else '')

def write_report(out,a,R,res,s,state,comb,T):
    L=[f"# Transplant report: `{a.decl}`",'',f"- source repo: `{R.path}`" + (f" @ `{a.commit}`" if a.commit else ''),
       f"- target: `{T.path}` ({T.toolchain})",f"- result: **{'compiles' if s['ok'] else 'does not compile'}**"+(' (sorry-free)' if s.get('sorry') is False else ''),
       f"- slice: {s['ndecl']} declarations in {s['nmods']} module(s), {s['slice_lines']} lines; kinds {s['kinds']}",
       f"- rounds {s['rounds']}, {s['secs']} s; imports mode `{state.get('imports')}`"]
    if 'subst' in s:
        L+=['',"## Definition substitution",'',f"- {s['subst']['summary']}"]
        for m in s['subst']['matches']:
            L.append(f"  - `{m['project']}` → `{m['target']}` ({m['kind']}, types equal: {m['types_equal']}, used: {m['used']})")
        for d in s['subst'].get('probe_dropped',[]): L.append(f"  - instance `{d}` dropped (Mathlib instance search finds it)")
    L+=['',"## Automatic fixes",'']
    cats={}
    for x in state['actions']: cats.setdefault(category(x),[]).append(x)
    if not cats: L.append('none')
    for k,v in cats.items():
        L.append(f"- **{k}** ({len(v)})")
        for x in v[:30]: L.append(f"  - {x[:200]}")
    if state.get('manual'): L+=['',f"## Manual edits ({len(state['manual'])})",'']+[f"- `{json.dumps(e,ensure_ascii=False)[:200]}`" for e in state['manual']]
    if state.get('repair_log'):
        L+=['',"## Repair loop",'']+[f"- iter {e['iter']} ({'kept' if e['kept'] else 'reverted'}): {e['edit'][:160]} — error was: {e['error'][:120].replace(chr(10),' ')}" for e in state['repair_log']]
    L+=['',"## Remaining errors",'']
    if not s['errors']: L.append('none')
    for e in s['errors']: L+=[f"- `{e['module']}` line {e['line']}:",'```',e['msg'][:800],'```']
    if s.get('axioms'): L+=['',"## Check",'','```',s['axioms'],'```']
    if comb: L+=['',"## Single-file version",'',f"- `{comb['path']}`: {'compiles' if comb['ok'] else 'fails: '+comb['first_error']}"]
    L+=['',"## Files",'',f"- per-module sources: `{out}/src/`",f"- compiler log: `{out}/compile.log`; state (all edits, reproducible): `{out}/state.json`"]
    open(os.path.join(out,'report.md'),'w').write('\n'.join(L)+'\n')

def main(argv=None):
    ap=argparse.ArgumentParser(prog='transplant.cli',description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--repo',required=True); ap.add_argument('--decl',required=True); ap.add_argument('--out',required=True)
    ap.add_argument('--target',default='/workspace/leanmatch/env')
    ap.add_argument('--decls',help='declaration table (.jsonl from lean/Deps.lean, or phase-1 .slim.json)')
    ap.add_argument('--build',action='store_true',help='build the declaring module in the source repo and extract the table')
    ap.add_argument('--prefix',help='comma-separated project root modules (default: from lakefile)')
    ap.add_argument('--imports',default='original',choices=['original','mathlib'])
    ap.add_argument('--subst',action='store_true'); ap.add_argument('--analysis')
    ap.add_argument('--repair',type=int,default=0,help='max repair-loop iterations (0 = off)')
    ap.add_argument('--manual',help='JSON list of [chunk-key|"*", old, new(, "re")] edits'); ap.add_argument('--rounds',type=int,default=15)
    ap.add_argument('--ns',default=None,help='namespace prefix for generated modules (default Transplant_<Last>)')
    a=ap.parse_args(argv)
    out=os.path.abspath(a.out); os.makedirs(out,exist_ok=True)
    log=open(os.path.join(out,'compile.log'),'w')
    prefixes=a.prefix.split(',') if a.prefix else repo_prefixes(a.repo)
    decls=a.decls or (os.path.join(out,'deps.jsonl') if os.path.exists(os.path.join(out,'deps.jsonl')) else None)
    if not decls:
        if not a.build: raise SystemExit('need --decls <table> or --build (builds the declaring module with the repo toolchain)')
        decls=build_and_extract(os.path.abspath(a.repo),a.decl,prefixes,out,log)
    try: a.commit=subprocess.run(['git','-C',a.repo,'rev-parse','--short','HEAD'],capture_output=True,text=True).stdout.strip()
    except Exception: a.commit=''
    R=Repo(a.repo,decls,prefixes)
    if a.decl not in R.D: raise SystemExit(f'{a.decl} not in the declaration table {decls}')
    T=Target(a.target); T.check(); rn=Renames()
    last=re.sub(r'\W','_',a.decl.rsplit('.',1)[-1]); ns=a.ns or 'Transplant_'+last
    st=new_state(); st['imports']=a.imports
    if a.manual:
        man=json.load(open(a.manual)); st['manual']=[e for e in man if e[0]!='__extra__']; st['extra']=[e[1] for e in man if e[0]=='__extra__']
    s={}
    if a.subst:
        from .subst import substitute
        s['subst']=substitute(T,R,a.decl,st,out,ns,log,rn,analysis=a.analysis)
    res=run_fix_loop(T,R,a.decl,st,out,ns=ns,log=log,renames=rn,max_rounds=a.rounds)
    if res['bad'] is not None and a.repair:
        from .repair import repair_loop
        rp=repair_loop(T,R,a.decl,st,out,ns,log,rn,res,max_iter=a.repair); res=rp.pop('_res'); s['repair']=rp
    summ=summarize(res,st,a.decl,R,T,out,ns); summ.update(s)
    comb=combine(res['files'],res['order'],ns,out,last,T) if summ['ok'] else None
    json.dump(st,open(os.path.join(out,'state.json'),'w'),indent=1,ensure_ascii=False)
    json.dump(dict(summ,single_file=comb),open(os.path.join(out,'result.json'),'w'),indent=1,ensure_ascii=False)
    write_report(out,a,R,res,summ,st,comb,T)
    print(f"{a.decl}: {'OK' if summ['ok'] else 'FAILED'}  slice {summ['ndecl']} decls/{summ['nmods']} modules  fixes {summ['fix_categories']}"
          + (f"  single file: {comb['path']} ({'ok' if comb['ok'] else 'fails'})" if comb else '') + f"\nreport: {out}/report.md")
    return 0 if summ['ok'] else 1
if __name__=='__main__': sys.exit(main())
