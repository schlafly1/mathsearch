"""Lemma transplant driver.
usage: python3 py/transplant.py <case_id> [--max-rounds N]
Reads cases.json; slices the source repo; writes out/<id>/Transplant/<id>/...; compiles against the
target Mathlib (../env); applies automatic fixes; records state in out/<id>/state.json and log in logs/<id>.log."""
import json,os,re,subprocess,sys,time
sys.path.insert(0,os.path.dirname(__file__))
from closure import load,closure
from chunk import chunks
ROOT='/workspace/leanmatch/transplant'
REPOS='/workspace/leanmatch/upstream/repos'
LEANPATH=open(f'{ROOT}/data/leanpath.txt').read().strip()
LEAN=os.path.expanduser('~/.elan/toolchains/leanprover--lean4---v4.36.0/bin/lean')
PREFIX={'FLT':('FLT','FermatsLastTheorem'),'carleson':('Carleson',),'Lean-Atiyah-Singer':('AtiyahSinger',)}
IMP_RE=re.compile(r'^((?:public\s+)?(?:meta\s+)?import\s+(?:all\s+)?)([\w.«»\']+)')

def src_path(repo,mod): return f'{REPOS}/{repo}/'+mod.replace('.','/')+'.lean'
_imp={}
def imports(repo,mod):
    if (repo,mod) not in _imp:
        res=[]
        for l in open(src_path(repo,mod)):
            m=IMP_RE.match(l)
            if m and m.group(2).split('.')[0] in PREFIX[repo]: res.append(m.group(2))
        _imp[(repo,mod)]=res
    return _imp[(repo,mod)]
def reach(repo,mod):
    seen=set();st=[mod]
    while st:
        m=st.pop()
        for i in imports(repo,m):
            if i not in seen: seen.add(i); st.append(i)
    return seen

def slice_case(case,extra=()):
    repo=case['repo']; D=load(repo)
    own=closure(repo,case['name'])
    for x in extra: own|=closure(repo,x)
    bymod={}
    for o in own: bymod.setdefault(D[o]['m'],set()).add(D[o]['l'])
    deps={m:sorted(reach(repo,m)&set(bymod)) for m in bymod}
    order=[];vis=set()
    def topo(m):
        if m in vis: return
        vis.add(m)
        for d in deps[m]: topo(d)
        order.append(m)
    for m in sorted(bymod): topo(m)
    return own,bymod,deps,order

def repo_options(repo):
    """semantics-affecting [leanOptions] of the source repo's lakefile.toml (linters/pp skipped) -> set_option lines"""
    import tomllib
    p=f'{REPOS}/{repo}/lakefile.toml'
    if not os.path.exists(p): return []
    o=tomllib.load(open(p,'rb')).get('leanOptions',{})
    flat={}
    def walk(pre,d):
        for k,v in d.items():
            if isinstance(v,dict): walk(pre+k+'.',v)
            else: flat[pre+k]=v
    walk('',o)
    out=[]
    for k,v in flat.items():
        if k.startswith(('weak.','pp.','linter.','warn.')): continue
        if isinstance(v,str): v='"'+v+'"'
        out.append(f'set_option {k} {str(v).lower() if isinstance(v,bool) else v}')
    return out

def gen(case,state):
    cid=case['id']; repo=case['repo']
    own,bymod,deps,order=slice_case(case,state.get('extra',[]))
    files={};info={'mods':order,'ndecl':len(own),'lines':0,'kinds':{}}
    D=load(repo)
    for o in own: k=D[o]['k']; info['kinds'][k]=info['kinds'].get(k,0)+1
    for m in order:
        text=open(src_path(repo,m)).read()
        lines,C=chunks(text)
        ismod=any(re.match(r'^module\s*$',l) for l in lines[:40])
        hdr=(['module',''] if ismod else [])+[('public import Mathlib' if ismod else 'import Mathlib')]
        hdr+=[(('public import ' if ismod else 'import ')+f'Transplant.{cid}.{d}') for d in deps[m]]
        hdr+=repo_options(repo)
        body=[];cmap=[]  # cmap: (out_line_start, out_line_end, chunk_key, type)
        cur=len(hdr)+1
        for c in C:
            key=f"{m}:{c['a']+1}"
            if c['t'] in('drop','comment'): continue
            if c['t']=='decl':
                if not any(c['a']+1<=l<=c['b'] for l in bymod[m]): continue
                if key in state['drop_decl']: continue
            if c['t']=='ctx' and key in state['drop_ctx']: continue
            t=c['text'].rstrip('\n')
            for ent in state['repl']+state.get('manual',[]):
                k,old,new=ent[:3]
                if not (k==key or k=='*' or k==m+':*'): continue
                if len(ent)>3 and ent[3]=='re': t=re.sub(old,new,t,count=1 if len(ent)>4 else 0,flags=re.M)
                else: t=t.replace(old,new)
            n=t.count('\n')+1
            cmap.append((cur,cur+n-1,key,c['t'],c['a']+1,t))
            body.append(t); cur+=n
            if c['t']=='decl': info['lines']+=n
        out='\n'.join(hdr)+'\n'+'\n'.join(body)+'\n'
        rel=f'Transplant/{cid}/'+m.replace('.','/')+'.lean'
        p=f'{ROOT}/out/{cid}/{rel}'; os.makedirs(os.path.dirname(p),exist_ok=True)
        open(p,'w').write(out)
        files[m]=(p,rel,cmap)
    return files,info,order

MSG_RE=re.compile(r'^(.*?\.lean):(\d+):(\d+): (error|warning)(?:\([^)]*\))?: ',re.M)
def compile_mod(cid,p,rel):
    olean=f'{ROOT}/lib/'+rel[:-5]+'.olean'; os.makedirs(os.path.dirname(olean),exist_ok=True)
    env=dict(os.environ,LEAN_PATH=LEANPATH+':'+ROOT+'/lib')
    t=time.time()
    r=subprocess.run(['bash','-c',f'ulimit -s unlimited; exec {LEAN} -R {ROOT}/out/{cid} -o {olean} -i {olean[:-6]}.ilean {p}'],capture_output=True,text=True,env=env,timeout=3600)
    out=r.stdout+r.stderr
    msgs=[]
    ms=list(MSG_RE.finditer(out))
    for i,m in enumerate(ms):
        end=ms[i+1].start() if i+1<len(ms) else len(out)
        msgs.append(dict(line=int(m.group(2)),sev=m.group(4),msg=out[m.end():end].strip()))
    return r.returncode,msgs,out,time.time()-t

DEP_RE=re.compile(r"`([^`]+)` has been deprecated[^`]*?[Uu]se `([^`]+)`( instead)?")
_short={}
def find_project_decl(repo,ident):
    """project declarations whose name is ident or ends with .ident (used when a name is referenced only
    syntactically, e.g. an rfl-lemma in `simp only [...]`, which leaves no trace in the proof term)"""
    if repo not in _short:
        idx={}
        D=load(repo)
        for n,d in D.items():
            if n=='__repo__' or not d.get('l'): continue
            real=n.split('.0.',1)[1] if n.startswith('_private.') else n
            parts=real.split('.')
            for i in range(len(parts)): idx.setdefault('.'.join(parts[i:]),[]).append(n)
        _short[repo]=idx
    return _short[repo].get(ident,[])

def auto_fix(state,cmap,msgs,log,repo=None):
    def chunk_of(line):
        for a,b,key,t,ol,_tx in cmap:
            if a<=line<=b: return key,t,line-a
        return None,None,None
    acted=False
    for e in msgs:
        key,t,_=chunk_of(e['line'])
        if key and 'chunk' not in e:
            e['chunk']=next((x[5] for x in cmap if x[2]==key),'')
        m=DEP_RE.search(e['msg'])
        if m and key:
            old,new=m.group(1),m.group(2)
            # replace the identifier as written (full name or any dotted suffix of it) by the new full name
            parts=old.split('.')
            alts='|'.join(re.escape('.'.join(parts[i:])) for i in range(len(parts)))
            ent=[key,r"(?<![\w.'])(?:_root_\.)?(?:"+alts+r")(?![\w'])",new,'re']
            if ent not in state['repl']:
                state['repl'].append(ent)
                state['actions'].append(f'deprecation {old} -> {new}'); acted=True
            continue
        if e['sev']!='error' or not key: continue
        mm=re.search(r"Unknown (?:identifier|constant) `([^`]+)`",e['msg'])
        if mm and repo and t=='decl':
            allhits=find_project_decl(repo,mm.group(1))
            hits=[h for h in allhits if h not in state.setdefault('extra',[])]
            if hits and len(allhits)<=3:
                state['extra']+=hits; state['actions'].append(f'add to slice (name used only syntactically): {",".join(hits)}'); acted=True; continue
            if allhits and len(allhits)<=3: continue
        mm=re.search(r"unknown namespace [`']([^`']+)[`']",e['msg'])
        if mm and t=='ctx' and key not in state['drop_ctx']:
            # namespace only existed for project declarations outside the slice: remove it from the `open`
            # (or drop the whole command if nothing else would be left / explicit-names form)
            ns=mm.group(1); txt=[c for c in cmap if c[2]==key]
            ent=[key,r"(?<=\s)"+re.escape(ns)+r"(?=[ \t]|$)","",'re','once']
            body=e.get('chunk','')
            if ent not in state['repl'] and not re.search(re.escape(ns)+r"\s*\(",body) and \
               len([w for w in re.sub(r"\s+in\s*$","",body.split('--')[0].strip()).split()[1:] if w!='scoped'])>=2:
                state['repl'].append(ent); state['actions'].append(f'open: remove unknown namespace {ns}')
            else:
                state['drop_ctx'].append(key); state['actions'].append(f'drop open of unknown namespace {ns}')
            acted=True; continue
        mm=re.search(r"'([^']+)' has already been declared",e['msg'])
        if mm and t=='decl' and key not in state['drop_decl']:
            state['drop_decl'].append(key); state['actions'].append(f'already in Mathlib: use Mathlib {mm.group(1)}'); acted=True; continue
        if t=='ctx' and key not in state['drop_ctx']:
            state['drop_ctx'].append(key); state['actions'].append(f'drop context cmd {key}: {e["msg"][:80]}'); acted=True; continue
    return acted

def run(cid,max_rounds=12,manual_only=False):
    cases={c['id']:c for c in json.load(open(f'{ROOT}/cases.json'))}
    case=cases[cid]
    sp=f'{ROOT}/out/{cid}/state.json'
    state=json.load(open(sp)) if os.path.exists(sp) else dict(drop_ctx=[],drop_decl=[],repl=[],actions=[],manual=[])
    mp=f'{ROOT}/manual/{cid}.json'
    if os.path.exists(mp):
        man=json.load(open(mp))
        state['manual']=[e for e in man if e[0]!='__extra__']
        for e in man:
            if e[0]=='__extra__' and e[1] not in state.setdefault('extra',[]): state['extra'].append(e[1]); state['actions'].append(f'MANUAL add to slice: {e[1]}')
    log=open(f'{ROOT}/logs/{cid}.log','a'); t0=time.time(); ok=False; lastmsgs=[]
    for rnd in range(max_rounds):
        files,info,order=gen(case,state)
        bad=None; warn_acted=False
        for m in order:
            p,rel,cmap=files[m]
            rc,msgs,out,dt=compile_mod(cid,p,rel)
            log.write(f'--- round {rnd} {m} rc={rc} {dt:.0f}s\n{out}\n'); log.flush()
            errs=[x for x in msgs if x['sev']=='error']
            if not manual_only and auto_fix(state,cmap,[x for x in msgs if 'deprecated' in x['msg']] if not errs else msgs,log,case['repo']):
                warn_acted=True
                if errs: bad=m; break
            if errs or rc!=0: bad=m; lastmsgs=[dict(x,mod=m) for x in errs][:8] or [dict(line=0,sev='error',msg=out[-500:],mod=m)]; break
        json.dump(state,open(sp,'w'),indent=1)
        if bad is None and not warn_acted: ok=True; break
        if bad is not None and lastmsgs and (manual_only or not warn_acted): break
        lastmsgs=[]
    # final checks
    res=dict(id=cid,ok=ok,rounds=rnd+1,secs=round(time.time()-t0),actions=state['actions'],manual_edits=len(state['manual']),
             ndecl=info['ndecl'],nmods=len(info['mods']),slice_lines=info['lines'],kinds=info['kinds'],errors=[(x.get('mod'),x['line'],x['msg'][:300]) for x in lastmsgs])
    if ok:
        tm=case['module'] if 'module' in case else load(case['repo'])[case['name']]['m']
        chk=f'{ROOT}/out/{cid}/Check.lean'
        open(chk,'w').write(f'import Transplant.{cid}.{tm}\n#print axioms {case["name"]}\n#check @{case["name"]}\n')
        env=dict(os.environ,LEAN_PATH=LEANPATH+':'+ROOT+'/lib')
        r=subprocess.run(['bash','-c',f'ulimit -s unlimited; exec {LEAN} {chk}'],capture_output=True,text=True,env=env)
        res['axioms']=r.stdout.strip()[:600]; res['sorry']='sorryAx' in r.stdout
    json.dump(res,open(f'{ROOT}/out/{cid}/result.json','w'),indent=1,ensure_ascii=False)
    print(json.dumps(res,ensure_ascii=False,indent=1))
if __name__=='__main__':
    a=sys.argv[1:]
    run(a[0],manual_only='--manual-only' in a)
