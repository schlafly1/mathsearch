"""Dependency slice of a declaration in a Lean 4 repo, and generation of the transplanted modules."""
import json,os,re,glob
from .chunk import chunks

IMP_RE=re.compile(r'^((?:public\s+)?(?:meta\s+)?import\s+(?:all\s+)?)([\w.«»\']+)')
_KW=r'(?:theorem|lemma|def|abbrev|instance|structure|class|inductive|irreducible_def|opaque|axiom)'

def repo_prefixes(repo):
    """root module prefixes of a repo: lean_lib names / roots from lakefile.toml or lakefile.lean"""
    out=[]
    p=os.path.join(repo,'lakefile.toml')
    if os.path.exists(p):
        import tomllib
        t=tomllib.load(open(p,'rb'))
        for lib in t.get('lean_lib',[]):
            roots=lib.get('roots') or [lib['name']]
            out+= [r if isinstance(r,str) else r for r in roots]
    p=os.path.join(repo,'lakefile.lean')
    if os.path.exists(p):
        for m in re.finditer(r'lean_lib\s+«?([\w]+)»?',open(p).read()): out.append(m.group(1))
    return sorted(set(r.split('.')[0] for r in out))

def repo_options(repo):
    """semantic [leanOptions] of the source lakefile.toml -> set_option lines (pp/linter/weak skipped)"""
    import tomllib
    p=os.path.join(repo,'lakefile.toml')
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

class Repo:
    def __init__(self,path,decls,prefixes=None):
        self.path=os.path.abspath(path)
        self.prefixes=prefixes or repo_prefixes(self.path)
        self.D=load_decls(decls)
        self._imp={}; self._short=None
    def src(self,mod): return os.path.join(self.path,*mod.split('.'))+'.lean'
    def imports(self,mod):
        if mod not in self._imp:
            res=[]
            for l in open(self.src(mod)):
                m=IMP_RE.match(l)
                if m and m.group(2).split('.')[0] in self.prefixes: res.append(m.group(2))
            self._imp[mod]=res
        return self._imp[mod]
    def ext_imports(self,mod):
        """non-project imports of mod and of every project module it imports transitively"""
        res=[]
        for m in [mod]+sorted(self.reach(mod)):
            for l in open(self.src(m)):
                mm=IMP_RE.match(l)
                if mm and mm.group(2).split('.')[0] not in self.prefixes and mm.group(2) not in res: res.append(mm.group(2))
        return res
    def reach(self,mod):
        seen=set();st=[mod]
        while st:
            m=st.pop()
            for i in self.imports(m):
                if i not in seen: seen.add(i); st.append(i)
        return seen
    def private_line(self,n):
        m=re.match(r'_private\.(.+?)\.0\.(.+)$',n)
        if not m: return None
        mod,real=m.group(1),m.group(2)
        try: src=open(self.src(mod)).read().split('\n')
        except OSError: return None
        parts=real.split('.')
        for k in range(len(parts)):
            nm=re.escape('.'.join(parts[k:]))
            rx=re.compile(r'^\s*(?:@\[[^\]]*\]\s*)*(?:(?:private|protected|noncomputable|nonrec|partial|unsafe|public)\s+)*'+_KW+r'\s+'+nm+r'(?![\w.\'])')
            for i,l in enumerate(src):
                if rx.match(l): return i+1
        return None
    def owner(self,n):
        D=self.D; d=D.get(n)
        if d is not None and not d.get('l') and n.startswith('_private.') and not re.search(r'\.(_|match_|proof_|eq_|eq_def|induct)',n.split('.0.',1)[-1]):
            L=self.private_line(n)
            if L: d['l']=L; d['m']=n.split('.0.',1)[0][len('_private.'):]; return n
        cur=n
        while True:
            d=D.get(cur)
            if d and d.get('l'): return cur
            if '.' not in cur: return None
            cur=cur.rsplit('.',1)[0]
            if cur.startswith('_private.') and cur.count('.')<=3: return None
    def closure(self,target,stop=()):
        """source-level declarations needed by target; names in `stop` are treated as provided (substituted)"""
        D=self.D; seen=set();owners=set();stack=[target]
        while stack:
            n=stack.pop()
            if n in seen or n not in D: continue
            seen.add(n)
            o=self.owner(n)
            if o in stop and n!=target: continue
            if o: owners.add(o)
            if o and o not in seen: stack.append(o)
            stack.extend(c for c in D[n]['c'] if c in D)
            if D[n].get('k')=='induct': stack.extend(self.ctors(n))  # field types live in the constructors
        return owners
    def ctors(self,n):
        if not hasattr(self,'_ctors'):
            self._ctors={}
            for k,d in self.D.items():
                if d.get('k')=='ctor' and '.' in k: self._ctors.setdefault(k.rsplit('.',1)[0],[]).append(k)
        return self._ctors.get(n,[])
    def find_decl(self,ident):
        """project declarations named ident or ending in .ident"""
        if self._short is None:
            idx={}
            for n,d in self.D.items():
                if not d.get('l'): continue
                real=n.split('.0.',1)[1] if n.startswith('_private.') else n
                parts=real.split('.')
                for i in range(len(parts)): idx.setdefault('.'.join(parts[i:]),[]).append(n)
            self._short=idx
        return self._short.get(ident,[])

def load_decls(path):
    """decl table: .slim.json (phase 1) or Deps.lean/Upx.lean .jsonl -> name -> {k,m,l,c,pp,inst}"""
    if path.endswith('.json'): return json.load(open(path))
    D={}
    for l in open(path):
        d=json.loads(l)
        D[d['name']]=dict(k=d['kind'],m=d['module'],l=d.get('line') or None,c=sorted(set(d.get('tconsts',[]))|set(d.get('vconsts',[]))),pp=d.get('pp',''),inst=d.get('inst',False))
    return D

def simp_companions(R,own,stop=()):
    """project @[simp] lemmas in the slice's modules whose own closure stays inside the slice: `simp`/`dsimp` may need
    rfl-lemmas that leave no trace in proof terms"""
    mods=set(R.D[o]['m'] for o in own)
    add=set()
    for n,d in R.D.items():
        if d.get('m') in mods and d.get('k')=='thm' and d.get('l') and n not in own and not n.startswith('_private'):
            if not hasattr(R,'_simp'): R._simp={}
            key=(d['m'],d['l'])
            if key not in R._simp:
                try: line=open(R.src(d['m'])).read().split('\n')[d['l']-1:d['l']+1]
                except Exception: line=[]
                R._simp[key]=any('@[simp' in l for l in line)
            if R._simp[key]:
                c=R.closure(n,stop)
                if c-{n}<=own: add.add(n)
    return add

def slice_decl(R,name,extra=(),stop=()):
    own=R.closure(name,stop)
    for x in extra: own|=R.closure(x,stop)
    own|=simp_companions(R,own,stop)
    own-=set(s for s in stop if s!=name)
    bymod={}
    for o in own: bymod.setdefault(R.D[o]['m'],set()).add(R.D[o]['l'])
    deps={m:sorted(R.reach(m)&set(bymod)) for m in bymod}
    order=[];vis=set()
    def topo(m):
        if m in vis: return
        vis.add(m)
        for d in deps[m]: topo(d)
        order.append(m)
    for m in sorted(bymod): topo(m)
    return own,bymod,deps,order

def apply_repl(t,key,m,ents):
    for ent in ents:
        k,old,new=ent[:3]
        if not (k==key or k=='*' or k==m+':*'): continue
        if len(ent)>3 and ent[3]=='re': t=re.sub(old,new,t,count=1 if len(ent)>4 else 0,flags=re.M)
        else: t=t.replace(old,new)
    return t

def generate(R,name,state,outdir,ns='Transplant',header_extra=(),imports='mathlib',has_module=None,find_moved=None):
    """write <outdir>/<ns>/<Module>.lean for every module in the slice; returns files,info,order"""
    own,bymod,deps,order=slice_decl(R,name,state.get('extra',[]),state.get('subst',{}).keys())
    files={};info={'mods':order,'ndecl':len(own),'lines':0,'kinds':{},'decls':sorted(own)}
    for o in own: k=R.D[o]['k']; info['kinds'][k]=info['kinds'].get(k,0)+1
    opts=repo_options(R.path)
    for m in order:
        text=open(R.src(m)).read()
        lines,C=chunks(text)
        ismod=any(re.match(r'^module\s*$',l) for l in lines[:40])
        imp='public import ' if ismod else 'import '
        ext=['Mathlib']
        if imports=='original':
            ext=R.ext_imports(m)
            ext=ext+[x for x in state.get('add_imports',{}).get(m,[]) if x not in ext]
            im=state.get('import_map',{})
            ext=[y for x in ext for y in im.get(x,[x])]
            ext=list(dict.fromkeys(ext))
            if has_module and find_moved:
                for x in list(ext):
                    if not has_module(x):
                        y=find_moved(x)
                        if y:
                            i=ext.index(x); ext[i:i+1]=y; state.setdefault('moved',{})[x]=y
            if has_module and not all(has_module(x) for x in ext): ext=['Mathlib']+[x for x in ext if not x.startswith('Mathlib') and has_module(x)]
        hdr=(['module',''] if ismod else [])+[imp+x for x in ext]+[imp+f'{ns}.{d}' for d in deps[m]]
        hdr+=opts+list(header_extra)
        body=[];cmap=[]
        cur=len(hdr)+1
        for c in C:
            key=f"{m}:{c['a']+1}"
            if c['t'] in('drop','comment'): continue
            if c['t']=='decl':
                if not any(c['a']+1<=l<=c['b'] for l in bymod[m]): continue
                if key in state['drop_decl']: continue
            if c['t']=='ctx' and key in state['drop_ctx']: continue
            t=apply_repl(c['text'].rstrip('\n'),key,m,state['repl']+state.get('manual',[])+state.get('repair',[])+[e[:4] if len(e)>3 and e[3]=='re' else e[:3] for e in state.get('agent',[])])
            n=t.count('\n')+1
            cmap.append((cur,cur+n-1,key,c['t'],c['a']+1,t))
            body.append(t); cur+=n
            if c['t']=='decl': info['lines']+=n
        out='\n'.join(hdr)+'\n'+'\n'.join(body)+'\n'
        rel=f'{ns}/'+m.replace('.','/')+'.lean'
        p=os.path.join(outdir,'src',rel); os.makedirs(os.path.dirname(p),exist_ok=True)
        open(p,'w').write(out)
        files[m]=(p,rel,cmap)
    return files,info,order
