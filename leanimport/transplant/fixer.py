"""Automatic fixes driven by compiler messages. Each fix is recorded in state['actions'] with a category:
deprecation, rename-table, field-rename, slice-add, open-namespace, drop-context, already-in-mathlib, syntax."""
import os,re
HERE=os.path.dirname(os.path.abspath(__file__))
DATA=os.path.join(os.path.dirname(HERE),'data')
DEP_RE=re.compile(r"`([^`]+)` has been deprecated[^`]*?[Uu]se `([^`]+)`( instead)?")

class Renames:
    """old -> new Mathlib names: deprecated aliases in the target and in source-pin Mathlib environments
    (data/renames_*.tsv, from lean/Renames.lean), chained, kept only if the final name exists in the target."""
    def __init__(self,files=None,target_names=None):
        files=files or sorted(os.path.join(DATA,f) for f in os.listdir(DATA) if f.startswith('renames_') and f.endswith('.tsv'))
        self.m={}
        for f in files:
            for l in open(f):
                p=l.rstrip('\n').split('\t')
                if len(p)>=2 and p[1] and p[0]!=p[1]: self.m.setdefault(p[0],p[1])
        tn=target_names or os.path.join(DATA,'target_names.tsv')
        self.modof={}
        if os.path.exists(tn):
            for l in open(tn):
                p=l.rstrip('\n').split('\t')
                if len(p)>=3: self.modof[p[0]]=p[2]
        self.exists=set(self.modof) if self.modof else None
        self.bylast={}
        for o in self.m: self.bylast.setdefault(o.rsplit('.',1)[-1],[]).append(o)
    def final(self,n):
        seen=set()
        while n in self.m and n not in seen: seen.add(n); n=self.m[n]
        return n
    def resolve(self,ident):
        """ident as written (maybe namespace-relative): unique target name it was renamed to, or None"""
        cands=set()
        for o in self.bylast.get(ident.rsplit('.',1)[-1],[]):
            if o==ident or o.endswith('.'+ident):
                if self.exists is not None and o in self.exists: continue  # still exists: not the problem
                f=self.final(o)
                if self.exists is None or f in self.exists: cands.add((o,f))
        news=set(f for _,f in cands)
        return (sorted(cands)[0][0],news.pop()) if len(news)==1 else None
    def field(self,fld):
        """field `fld` (last component) renamed uniformly -> new last component"""
        news=set()
        for o in self.bylast.get(fld,[]):
            if self.exists is not None and o in self.exists: continue
            f=self.final(o)
            if self.exists is None or f in self.exists: news.add(f.rsplit('.',1)[-1])
        news.discard(fld)
        return news.pop() if len(news)==1 else None

def ident_re(old):
    parts=old.split('.')
    alts='|'.join(re.escape('.'.join(parts[i:])) for i in range(len(parts)))
    return r"(?<![\w.'])(?:_root_\.)?(?:"+alts+r")(?![\w'])"

def add(state,ent,action):
    if ent in state['repl']: return False
    state['repl'].append(ent); state['actions'].append(action); return True

def auto_fix(state,cmap,msgs,R=None,renames=None):
    def chunk_of(line):
        for a,b,key,t,ol,tx in cmap:
            if a<=line<=b: return key,t,tx
        return None,None,''
    acted=False
    for e in msgs:
        mm=re.search(r"'([\w.]+)' has been deprecated: please replace this import by\s+((?:import [\w.]+\s*)+)",e['msg'])
        if mm:
            news=re.findall(r'import ([\w.]+)',mm.group(2))
            if state.setdefault('import_map',{}).get(mm.group(1))!=news:
                state['import_map'][mm.group(1)]=news; state['actions'].append(f'module-rename import {mm.group(1)} -> {", ".join(news)}'); acted=True
            continue
        key,t,body=chunk_of(e['line'])
        m=DEP_RE.search(e['msg'])
        if m and key:
            old,new=m.group(1),m.group(2)
            acted|=add(state,[key,ident_re(old),new,'re'],f'deprecation {old} -> {new}')
            continue
        if e['sev']!='error' or not key: continue
        msg=e['msg']
        mm=re.search(r"Unknown (?:identifier|constant) `([^`]+)`",msg)
        if mm and t=='decl' and renames is not None and state.get('imports')=='original':
            nm=mm.group(1).replace('_root_.','')
            mod=renames.modof.get(nm)
            cm=key.rsplit(':',1)[0]
            if mod and mod in state.setdefault('add_imports',{}).setdefault(cm,[]):
                # imported but still unknown: the written name resolved differently in the source (namespace/alias change)
                last=nm.rsplit('.',1)[-1]
                ent=[key,r"(?<![\w.'])[\w.']*\."+re.escape(last)+r"(?![\w'])",nm,'re']
                if add(state,ent,f'rename-resolve written *.{last} -> {nm}'): acted=True; continue
            if mod and mod not in state['add_imports'][cm]:
                state['add_imports'][cm].append(mod); state['actions'].append(f'missing-import {nm} lives in {mod}'); acted=True; continue
        if mm and t=='decl':
            ident=mm.group(1).replace('_root_.','')
            if R is not None:
                allhits=R.find_decl(ident)
                hits=[h for h in allhits if h not in state.setdefault('extra',[])]
                if hits and len(allhits)<=3:
                    state['extra']+=hits; state['actions'].append(f'slice-add (name used only syntactically): {",".join(hits)}'); acted=True; continue
            if renames is not None:
                r=renames.resolve(ident)
                if r:
                    old,new=r
                    if add(state,[key,r"(?<![\w.'])(?:_root_\.)?"+re.escape(ident)+r"(?![\w'])",new,'re'],f'rename-table {old} -> {new}'):
                        acted=True; continue
        mm=re.search(r"Invalid field `([^`]+)`|The environment does not contain `[^`]*\.([^`.]+)`|unknown constant '[^']*\.([^'.]+)'",msg)
        if mm and t=='decl' and renames is not None:
            fld=next(g for g in mm.groups() if g)
            nf=renames.field(fld)
            if nf and add(state,[key,r"(?<=\.)"+re.escape(fld)+r"(?![\w'])",nf,'re'],f'field-rename .{fld} -> .{nf}'):
                acted=True; continue
        mm=re.search(r"`([^`]+)` is not a field of structure `([^`]+)`",msg)
        if mm and t=='decl':
            miss=[re.search(r"Fields missing: `([^`]+)`$",x['msg']) for x in msgs if chunk_of(x['line'])[0]==key]
            miss=[x.group(1) for x in miss if x]
            if len(set(miss))==1:
                o,nw=mm.group(1),miss[0]
                if add(state,[key,r"(?<![\w.'])"+re.escape(o)+r"(?=\s|$)",nw,'re'],f'field-rename structure field {o} -> {nw} ({mm.group(2)})'):
                    acted=True; continue
        mm=re.search(r"Case tag `([^`]+)` not found\.(?:.|\n)*?only available case tag is `([^`]+)`",msg)
        if mm and t=='decl':
            o,nw=mm.group(1),mm.group(2)
            if add(state,[key,r"(\bcase\s+)"+re.escape(o)+r"(?![\w'])",r"\g<1>"+nw,'re'],f'case-name case {o} -> {nw}'):
                acted=True; continue
        mm=re.search(r"Invalid alternative name `([^`]+)`: Expected `([^`]+)`",msg)
        if mm and t=='decl':
            o,nw=mm.group(1),mm.group(2)
            if add(state,[key,r"(\|\s*)"+re.escape(o)+r"(?![\w'])",r"\g<1>"+nw,'re'],f'case-name {o} -> {nw}'):
                acted=True; continue
        mm=re.search(r"Unknown identifier `([^`]+)`",msg)
        if mm and t=='ctx' and R is not None and re.match(r'(?:@\[[^\]]*\]\s*)?(?:(?:scoped|local)\s+)*(notation|infix|infixl|infixr|prefix|postfix|macro|syntax|macro_rules|elab)\b',re.sub(r'^/--.*?-/\s*','',body.lstrip(),flags=re.S)):
            # a notation needs its declaration (notation uses are syntactic, so the closure cannot see them)
            allhits=R.find_decl(mm.group(1))
            hits=[h for h in allhits if h not in state.setdefault('extra',[])]
            if hits and len(allhits)<=3:
                state['extra']+=hits; state['actions'].append(f'slice-add (needed by context command {key}): {",".join(hits)}'); acted=True; continue
        mm=re.search(r"unknown namespace [`']([^`']+)[`']",msg)
        if mm and t=='ctx' and key not in state['drop_ctx']:
            ns=mm.group(1)
            ent=[key,r"(?<=\s)"+re.escape(ns)+r"(?=[ \t]|$)","",'re','once']
            if ent not in state['repl'] and not re.search(re.escape(ns)+r"\s*\(",body) and \
               len([w for w in re.sub(r"\s+in\s*$","",body.split('--')[0].strip()).split()[1:] if w!='scoped'])>=2:
                state['repl'].append(ent); state['actions'].append(f'open-namespace: remove {ns}')
            else:
                state['drop_ctx'].append(key); state['actions'].append(f'open-namespace: drop open of {ns}')
            acted=True; continue
        mm=re.search(r"[`']([^`']+)[`'] has already been declared",msg)
        if mm and t=='decl' and state.get('imports')=='mathlib':
            # `import Mathlib` brings in a different declaration of the same name: import only what the source imported
            state['imports']='original'; state['actions'].append(f'import-clash: {mm.group(1)} exists in full Mathlib; switch to the source modules\' own imports'); acted=True; continue
        if mm and t=='decl' and key not in state['drop_decl']:
            state['drop_decl'].append(key); state['actions'].append(f'already-in-mathlib: use Mathlib {mm.group(1)}'); acted=True; continue
        if t=='ctx' and key not in state['drop_ctx']:
            state['drop_ctx'].append(key); state['actions'].append(f'drop-context {key}: {msg[:80]}'); acted=True; continue
    return acted

def category(a):
    return a.split(' ',1)[0].rstrip(':')
