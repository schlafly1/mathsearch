"""Definition substitution: replace project-local declarations of a slice by existing target (Mathlib) ones and
drop the sub-slice they pulled in.  Sources of matches:
  1. name: same full name, the name with the project root stripped (FLT.Foo.bar -> Foo.bar), or a deprecated alias chain;
     theorems and Prop-valued instances are accepted on name alone (proof irrelevance; the compiler verifies),
     defs/structures only if the pretty-printed types agree after namespace normalization.
  2. upstream analysis duplicates (../upstream/data/<repo>/analysis.jsonl class duplicate/upstreamed_since_pin, tier<=2).
  3. Prop-instance probe: drop every Prop-valued project instance at once, compile, restore those whose class shows up
     in a `failed to synthesize` error, repeat (<=4 rounds)."""
import json,os,re,subprocess
from .slicer import slice_decl
from .fixer import ident_re

LOOKUP=os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),'lean','Lookup.lean')

def lookup(T,names,od):
    if not names: return {}
    inp=os.path.join(od,'lookup_in.txt'); out=os.path.join(od,'lookup_out.tsv')
    open(inp,'w').write('\n'.join(sorted(set(names)))+'\n')
    env=dict(os.environ,LEAN_PATH=T.leanpath)
    subprocess.run(['bash','-c',f'ulimit -s unlimited; exec {T.lean} --run {LOOKUP} {inp} {out} Mathlib'],capture_output=True,text=True,env=env,timeout=1800)
    res={}
    if os.path.exists(out):
        for l in open(out):
            p=l.rstrip('\n').split('\t')
            if len(p)>=4: res[p[0]]=dict(kind=p[1],module=p[2],pp=p[3])
    return res

def norm_pp(s,prefixes):
    s=re.sub(r'\s+',' ',s or '').strip()
    for p in prefixes: s=re.sub(r'(?<![\w.])'+re.escape(p)+r'\.','',s)
    return s

def text_repl(R,d,new):
    """regex for the ways the project name d can be written: full name, dotted suffixes, bare last part if unique"""
    parts=d.split('.')
    alts=['.'.join(parts[i:]) for i in range(len(parts)-1)]
    if len([x for x in R.find_decl(parts[-1]) if not x.startswith('_private')])<=2: alts.append(parts[-1])
    if not alts: alts=[d]
    return ['*',r"(?<![\w.'])(?:_root_\.)?(?:"+'|'.join(re.escape(a) for a in alts)+r")(?![\w'])",new,'re']

def substitute(T,R,name,state,od,ns,log,rn,analysis=None,probe=True):
    from .pipeline import run_fix_loop
    own0,_,_,order0=slice_decl(R,name,state.get('extra',[]))
    rep=dict(before=len(own0),before_mods=len(order0),matches=[],probe=[])
    D=R.D
    # 1. name candidates
    cand={}
    for d in sorted(own0-{name}):
        if d.startswith('_private.') or D[d].get('inst'): continue
        names=[d]+[d[len(p)+1:] for p in R.prefixes if d.startswith(p+'.')]
        f=rn.final(d)
        if f!=d: names.append(f)
        for n in names:
            if rn.exists is not None and n in rn.exists: cand[d]=n; break
    # 2. upstream-analysis duplicates
    if analysis and os.path.exists(analysis):
        for l in open(analysis):
            a=json.loads(l)
            if a['name'] in own0 and a['name']!=name and a.get('class') in('duplicate','upstreamed_since_pin'):
                nb=[x for x in a.get('neighbours',[]) if x.get('tier',9)<=2]
                if nb: cand.setdefault(a['name'],nb[0]['name'])
    info=lookup(T,list(cand.values()),od)
    for d,n in cand.items():
        t=info.get(n)
        if not t: continue
        kd=D[d]['k']; same=norm_pp(D[d].get('pp',''),R.prefixes)==norm_pp(t['pp'],R.prefixes) if D[d].get('pp') else None
        ok=(kd=='thm' and t['kind']=='thm') or (same is True and kd==t['kind'])
        rep['matches'].append(dict(project=d,target=n,kind=kd,target_kind=t['kind'],types_equal=same,used=ok))
        if ok:
            state['subst'][d]=n
            if n!=d: state['repl'].append(text_repl(R,d,n))
            state['actions'].append(f'subst {d} -> Mathlib {n}')
    # 3. Prop-instance probe
    if probe:
        own1,_,_,_=slice_decl(R,name,state.get('extra',[]),state['subst'].keys())
        P=[d for d in own1 if D[d].get('inst') and D[d]['k']=='thm' and d!=name]
        for d in P: state['subst'][d]=''
        for rnd in range(4):
            res=run_fix_loop(T,R,name,state,od,ns=ns,log=log,renames=rn,stage=f'probe{rnd}-',max_rounds=6)
            bad=[]
            for e in res['errs']:
                m=re.search(r"failed to synthesize(?: instance of type class)?\s+(?:\([^)]*\)\s*→\s*)*@?([\w.']+)",e['msg'])
                if m:
                    cls=m.group(1)
                    hit=[d for d in P if state['subst'].get(d)=='' and any(c==cls or c.rsplit('.',1)[-1]==cls.rsplit('.',1)[-1] for c in D[d]['c'])]
                    if not hit:
                        # the class itself is provided; a dropped instance it depends on is missing: match on the goal's types
                        toks=set(x.rsplit('.',1)[-1] for x in re.findall(r"[\w.']+",e['msg'].split('Hint')[0]))-{cls,'x','K','failed','to','synthesize','instance','of','type','class'}
                        hit=[d for d in P if state['subst'].get(d)=='' and toks & set(c.rsplit('.',1)[-1] for c in D[d]['c'] if c not in D)]
                    bad+=hit
            if not bad: break
            for d in set(bad): state['subst'].pop(d,None); rep['probe'].append(dict(instance=d,restored_round=rnd))
        if res['errs'] and not bad and P:
            # a non-synthesis failure after dropping instances (e.g. `simp` lost a lemma it found through the instance):
            # re-run with the instances back; keep the drops only if that run fails the same way (the error is not ours)
            back=[d for d in P if state['subst'].get(d)=='']
            for d in back: state['subst'].pop(d,None)
            res2=run_fix_loop(T,R,name,state,od,ns=ns,log=log,renames=rn,stage='probe-check-',max_rounds=6)
            if res2['errs'] and res2['errs'][0]['msg'][:200]==res['errs'][0]['msg'][:200]:
                for d in back: state['subst'][d]=''
            else:
                rep['probe_reverted']=back
        dropped=[d for d in P if state['subst'].get(d)=='']
        rep['probe_dropped']=dropped
        for d in dropped: state['actions'].append(f'subst instance {d} -> found by Mathlib instance search')
    own2,_,_,order2=slice_decl(R,name,state.get('extra',[]),state['subst'].keys())
    rep['after']=len(own2); rep['after_mods']=len(order2)
    rep['summary']=f"slice {rep['before']} -> {rep['after']} decls ({len([m for m in rep['matches'] if m['used']])} name/duplicate matches, {len(rep.get('probe_dropped',[]))} instances dropped)"
    return rep
