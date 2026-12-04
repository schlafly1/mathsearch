"""Slice -> generate -> compile -> auto-fix loop, with optional definition substitution and repair."""
import json,os,re,time
from .slicer import generate
from .fixer import auto_fix,Renames,category

def new_state(): return dict(drop_ctx=[],drop_decl=[],repl=[],actions=[],manual=[],repair=[],extra=[],subst={})

def compile_all(T,R,name,state,outdir,ns,log,rnd):
    files,info,order=generate(R,name,state,outdir,ns,imports=state.get('imports','mathlib'),has_module=T.has_module,find_moved=T.find_moved)
    tries=[]; depinfo=None
    hp=os.path.join(outdir,'hashes.json')
    H=json.load(open(hp)) if os.path.exists(hp) else {}
    import hashlib
    cur={}
    for m in order:
        p,rel,cmap=files[m]
        txt=open(p).read()
        h=hashlib.sha1((txt+''.join(cur.get(d,'') for d in order if f'import {ns}.{d}' in txt)).encode()).hexdigest()
        cur[m]=h
        olean=os.path.join(outdir,'lib',rel[:-5]+'.olean')
        if H.get(m)==h and os.path.exists(olean):
            continue  # unchanged since its last clean compile
        H.pop(m,None)
        rc,msgs,out,dt=T.compile(os.path.join(outdir,'src'),os.path.join(outdir,'lib'),p,rel)
        log.write(f'--- round {rnd} {m} rc={rc} {dt:.0f}s\n{out}\n'); log.flush()
        for x in msgs:
            if x['sev']=='info' and 'Try this:' in x['msg']:
                k=next((c[2] for c in cmap if c[0]<=x['line']<=c[1]),None)
                tries.append(dict(module=m,key=k,line=x['line'],msg=x['msg']))
        errs=[x for x in msgs if x['sev']=='error']
        deps=[x for x in msgs if 'deprecated' in x['msg']]
        if not errs and rc==0:
            H[m]=h; json.dump(H,open(hp,'w'))
        if errs or rc!=0:
            return dict(tries=tries,files=files,info=info,order=order,bad=m,cmap=cmap,msgs=msgs,errs=errs or [dict(line=0,col=0,sev='error',msg=out[-600:])],deps=deps)
        if deps and depinfo is None: depinfo=(m,cmap,deps)
    r=dict(tries=tries,files=files,info=info,order=order,bad=None,errs=[],deps=[])
    if depinfo: r.update(dep_mod=depinfo[0],cmap=depinfo[1],deps=depinfo[2])
    return r

def run_fix_loop(T,R,name,state,outdir,ns='Transplant',max_rounds=15,log=None,renames=None,stage='auto'):
    renames=renames or Renames()
    t0=time.time(); res=None
    for rnd in range(max_rounds):
        res=compile_all(T,R,name,state,outdir,ns,log,f'{stage}{rnd}')
        if res['bad'] is None and not res['deps']: break
        acted=auto_fix(state,res['cmap'],res['errs'] if res['errs'] else res['deps'],R,renames)
        if not acted: break   # errors left for repair, or only deprecation warnings we cannot fix
    res['rounds']=rnd+1; res['secs']=round(time.time()-t0)
    return res

def check_axioms(T,name,mod,outdir,ns):
    chk=os.path.join(outdir,'Check.lean')
    open(chk,'w').write(f'import {ns}.{mod}\n#print axioms {name}\n#check @{name}\n')
    rc,out=T.run_file(chk,os.path.join(outdir,'lib'))
    return out.strip()[:1500]

def summarize(res,state,name,R,T,outdir,ns):
    out=dict(ok=res['bad'] is None,rounds=res.get('rounds'),secs=res.get('secs'),ndecl=res['info']['ndecl'],nmods=len(res['info']['mods']),
             slice_lines=res['info']['lines'],kinds=res['info']['kinds'],actions=list(state['actions']),
             errors=[dict(module=res['bad'],line=e['line'],msg=e['msg'][:600]) for e in res['errs'][:5]])
    cats={}
    for a in state['actions']: cats[category(a)]=cats.get(category(a),0)+1
    out['fix_categories']=cats
    if out['ok']:
        ax=check_axioms(T,name,R.D[name]['m'],outdir,ns)
        out['axioms']=ax; out['sorry']='sorryAx' in ax
        if 'depends on axioms' not in ax and 'does not depend on any axioms' not in ax:
            out['ok']=False; out['errors']=[dict(module='Check.lean',line=0,msg='final check failed: '+ax[:500])]
    return out
