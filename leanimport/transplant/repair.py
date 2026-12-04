"""Bounded automated repair loop (the "repair agent"): compile, take the first error, try targeted edits in order,
keep an edit only if it makes progress (the first error moves later or disappears). Every attempted edit is logged
in state['repair_log']; kept edits are state['repair'] entries (line-level replacements, reproducible)."""
import re,os,json
from .pipeline import run_fix_loop

RT='set_option backward.isDefEq.respectTransparency false in'
TACTIC_END=re.compile(r'\s*(<;>|;|$)')

def _line_edit(key,old_line,new_line):
    return [key,'^'+re.escape(old_line)+'$',new_line.replace('\\','\\\\'),'re','once']

def _locate(res,err):
    for a,b,key,t,ol,tx in res['cmap']:
        if a<=err['line']<=b:
            lines=tx.split('\n'); i=err['line']-a
            return key,t,lines,i
    return None,None,None,None

def _tactic_at(line,col):
    """the tactic text starting at col up to `;`, `<;>` or end of line"""
    rest=line[col:]
    depth=0;j=0
    while j<len(rest):
        ch=rest[j]
        if ch in '([{⟨': depth+=1
        elif ch in ')]}⟩': depth-=1
        elif depth==0 and (rest.startswith(';',j) or rest.startswith('<;>',j)): break
        j+=1
    return rest[:j].rstrip()

def _term_at(line,col):
    """source term starting at col: balanced brackets, stops at depth-0 space, `:` or closing bracket"""
    depth=0;j=col
    while j<len(line):
        ch=line[j]
        if ch in '([{⟨': depth+=1
        elif ch in ')]}⟩':
            if depth==0: break
            depth-=1
        elif depth==0 and (ch.isspace() or ch in ':,'): break
        j+=1
    return line[col:j]

def candidates(res,err,state):
    """yield (description, edit) pairs for the first error, most targeted first"""
    key,t,lines,i=_locate(res,err)
    if key is None: return
    msg=err['msg']; line=lines[i]; col=err.get('col',0)
    first=lines[0]
    def prefix(opt):
        return (f'prefix decl with `{opt}`',[key,'\\A',opt.replace('\\','\\\\')+'\n','re','once'])
    head_has=lambda s: any(s in l for l in lines[:6])
    if 'failed to synthesize' in msg or 'Type mismatch' in msg or 'type mismatch' in msg or 'is not definitionally equal' in msg:
        if not head_has(RT): yield prefix(RT)
    m=re.search(r"has type\s+(.+?) → Prop\s+but is expected to have type\s+Set ",msg,re.S)
    if m:
        term=_term_at(line,col)
        if term:
            mm=re.fullmatch(r'\((.*) : (Set\b.*)\)',term)
            new=f'(Set.ofPred ({mm.group(1)}) : {mm.group(2)})' if mm else (f'Set.ofPred {term}' if re.fullmatch(r'[\w.\']+',term) else f'Set.ofPred ({term})')
            if 'Set.ofPred' not in term:
                yield (f'Set is a structure now: wrap `{term}` in Set.ofPred',_line_edit(key,line,line.replace(term,new,1)))
    if ('failed to synthesize' in msg or 'Type mismatch' in msg) and head_has(RT):
        # the opposite knob: with respectTransparency off, instances of def-synonyms (e.g. CStarMatrix := Matrix) can fire
        hl=next(l for l in lines[:6] if RT in l)
        yield (f'remove `{RT}` from decl',[key,'^'+re.escape(hl)+'\n','','re','once'])
    if 'failed to synthesize' in msg and not head_has('synthInstance.maxHeartbeats'):
        yield prefix('set_option synthInstance.maxHeartbeats 400000 in')
    if 'heartbeats' in msg or 'timeout' in msg:
        if not head_has('maxHeartbeats 0'): yield prefix('set_option maxHeartbeats 0 in')
    tac=_tactic_at(line,col) if col<len(line) else ''
    if tac:
        pre=line[:col]; post=line[col+len(tac):]
        if 'made no progress' in msg and re.match(r'(simp|dsimp|simp_all|norm_num|rw|simp only)\b',tac):
            yield (f'drop no-op `{tac[:60]}`',_line_edit(key,line,(pre+'skip'+post)))
        if re.match(r'(simp|simp only|dsimp|simp_all|field_simp|norm_num)\b',tac) and 'made no progress' not in msg:
            yield (f'`{tac[:40]}` -> simp_all',_line_edit(key,line,pre+'simp_all'+post))
        if re.match(r'(simp|simp only|rw|exact|apply|linarith|omega|positivity|ring|aesop|fun_prop|continuity|measurability|norm_num|nlinarith|gcongr)\b',tac):
            for alt in ('first | '+tac+' | simp_all | aesop','aesop','exact?'):
                yield (f'`{tac[:40]}` -> `{alt[:60]}`',_line_edit(key,line,pre+'('+alt+')'+post if alt.startswith('first') else pre+alt+post))
    if 'unsolved goals' in msg and t=='decl':
        # close the remaining goal after the failing block
        nxt=i
        ind=re.match(r'\s*',line).group(0)
        yield ('append `all_goals aesop` after failing tactic',_line_edit(key,line,line+'\n'+ind+'all_goals aesop'))

def _norm(m): return re.sub(r'\?\w+\.\d+','?m',m)[:300]
def _pos(r):
    """(module index, chunk index, offset of the error line from the chunk end) of the first error"""
    e=r['errs'][0]; mi=r['order'].index(r['bad'])
    for ci,(a,b,key,t,ol,tx) in enumerate(r['cmap']):
        if a<=e['line']<=b: return (mi,ci,e['line']-b)
    return (mi,-1,0)
def progress(old,new):
    """success, or the first error moved to a later module/chunk, or to a later line counted from the chunk end
    (robust to inserted lines), or the same spot with a different message and no more errors"""
    if new['bad'] is None: return True
    if not new['errs'] or not old['errs']: return False
    po,pn=_pos(old),_pos(new)
    if pn[:2]!=po[:2]: return pn[:2]>po[:2]
    if pn[2]!=po[2]: return pn[2]>po[2]
    return _norm(new['errs'][0]['msg'])!=_norm(old['errs'][0]['msg']) and len(new['errs'])<=len(old['errs'])

def resolve_exactq(res,state):
    """turn an `exact?` suggestion (info 'Try this: ...') into the concrete proof term"""
    return None

def repair_loop(T,R,name,state,od,ns,log,rn,res,max_iter=12):
    state.setdefault('repair_log',[])
    tried=set(); it=0; rescued=False
    while res['bad'] is not None and it<max_iter:
        err=res['errs'][0]
        progressed=False
        for desc,edit in candidates(res,err,state):
            sig=json.dumps(edit)
            if sig in tried: continue
            tried.add(sig); it+=1
            state['repair'].append(edit)
            new=run_fix_loop(T,R,name,state,od,ns=ns,log=log,renames=rn,stage=f'repair{it}-',max_rounds=4)
            ok=progress(res,new)
            entry=dict(iter=it,error=err['msg'][:200],module=res['bad'],line=err['line'],edit=desc,kept=bool(ok),
                       after=(None if new['bad'] is None else new['errs'][0]['msg'][:160] if new['errs'] else ''))
            state['repair_log'].append(entry); log.write('REPAIR '+json.dumps(entry,ensure_ascii=False)+'\n'); log.flush()
            if ok:
                # an `exact?` edit that succeeded: replace it by the term Lean suggested, so the file is self-contained
                if 'exact?' in edit[2]:
                    sug=[x for x in new.get('tries',[]) if x['key']==edit[0]]
                    if sug:
                        term=re.sub(r'^.*?Try this:\s*(\[apply\]\s*)?','',sug[0]['msg'],flags=re.S).strip().split('\n')[0]
                        edit2=[edit[0],edit[1],edit[2].replace('exact?',term.replace('\\','\\\\')),'re','once']
                        state['repair'][-1]=edit2
                        new2=run_fix_loop(T,R,name,state,od,ns=ns,log=log,renames=rn,stage=f'repair{it}b-',max_rounds=4)
                        if progress(res,new2) or new2['bad'] is None: new=new2; entry['exact?']=term
                        else: state['repair'][-1]=edit
                res=new; progressed=True; break
            state['repair'].pop()
            if it>=max_iter: break
        if not progressed: break
    rescued=res['bad'] is None
    return dict(iterations=it,rescued=rescued,kept=[e for e in state['repair_log'] if e['kept']],tried=len(state['repair_log']),_res=res)
