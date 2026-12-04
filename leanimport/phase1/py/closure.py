import json,functools,re
_cache={}
def load(repo):
    if repo not in _cache:
        _cache[repo]=json.load(open(f'/workspace/leanmatch/transplant/data/{repo}.slim.json')); _cache[repo]['__repo__']=repo
    return _cache[repo]
_KW=r'(?:theorem|lemma|def|abbrev|instance|structure|class|inductive|irreducible_def|opaque|axiom)'
def private_line(D,n):
    """private decls were extracted as 'internal' without a line: find the declaration in the module source"""
    m=re.match(r'_private\.(.+?)\.0\.(.+)$',n)
    if not m: return None
    mod,real=m.group(1),m.group(2)
    repo=D.get('__repo__')
    try: src=open(f'/workspace/leanmatch/upstream/repos/{repo}/'+mod.replace('.','/')+'.lean').read().split('\n')
    except OSError: return None
    parts=real.split('.')
    for k in range(len(parts)):
        nm=re.escape('.'.join(parts[k:]))
        rx=re.compile(r'^\s*(?:@\[[^\]]*\]\s*)*(?:(?:private|protected|noncomputable|nonrec|partial|unsafe|public)\s+)*'+_KW+r'\s+'+nm+r'(?![\w.\'])')
        for i,l in enumerate(src):
            if rx.match(l): return i+1
    return None
def owner(D,n):
    """map an (auxiliary/internal) constant to the source-level declaration that generates it"""
    cur=n
    d=D.get(n)
    if d is not None and not d.get('l') and n.startswith('_private.') and not re.search(r'\.(_|match_|proof_|eq_|eq_def|induct)',n.split('.0.',1)[-1]):
        L=private_line(D,n)
        if L: d['l']=L; d['m']=n.split('.0.',1)[0][len('_private.'):]; return n
    while True:
        d=D.get(cur)
        if d and d.get('l'): return cur
        if '.' not in cur: return None
        cur=cur.rsplit('.',1)[0]
        if cur.startswith('_private.') and cur.count('.')<=3: return None
def closure(repo,target):
    D=load(repo)
    seen=set();owners=set();stack=[target]
    while stack:
        n=stack.pop()
        if n in seen or n not in D: continue
        seen.add(n)
        o=owner(D,n)
        if o: owners.add(o)
        if o and o not in seen: stack.append(o)
        stack.extend(c for c in D[n]['c'] if c in D)
    return owners
