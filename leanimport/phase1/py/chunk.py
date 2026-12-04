"""Split a Lean 4 source file into top-level command chunks (by column-0 keywords, comment-aware)."""
import re
MODS=r'(?:(?:@\[[^\]]*\]|public|private|protected|noncomputable|nonrec|partial|unsafe|scoped|local|meta)\s+)*'
DECL_KW=r'(theorem|lemma|def|abbrev|instance|structure|class|inductive|irreducible_def|opaque|axiom|example|alias|coinductive)\b'
CTX_KW=r'(namespace|section|end|open|variable|universe|set_option|include|omit|attribute|notation|infix|infixl|infixr|prefix|postfix|macro|macro_rules|syntax|elab|elab_rules|declare_syntax_cat|initialize|register_simp_attr|export|deriving|suppress_compilation|unseal|seal|mutual|add_decl_doc|assert_not_exists|unif_hint|run_cmd|library_note|compile_inductive|recall)\b'
HEAD_RE=re.compile(r'^'+MODS+r'(?:'+DECL_KW+r'|'+CTX_KW+r')')
DROP_RE=re.compile(r'^(#|import\b|public import\b|import all\b|module\s*$|module\b)')
PREFIX_IN=re.compile(r'^(set_option|open|variable|include|omit|attribute)\b.*\bin\s*(--.*)?$')

def comment_delta(line, depth):
    """return new block-comment depth after scanning line; also whether line starts at depth 0"""
    i=0; n=len(line); instr=False
    while i<n:
        c=line[i]
        if depth==0 and instr:
            if c=='\\': i+=2; continue
            if c=='"': instr=False
            i+=1; continue
        if line.startswith('/-',i): depth+=1; i+=2; continue
        if depth>0 and line.startswith('-/',i): depth-=1; i+=2; continue
        if depth==0:
            if line.startswith('--',i): break
            if c=='"': instr=True
        i+=1
    return depth

def chunks(text):
    lines=text.split('\n')
    starts=[]  # (lineidx, type)
    depth=0
    for i,l in enumerate(lines):
        d0=depth
        depth=comment_delta(l,depth)
        if d0>0: continue
        if not l or l[0].isspace(): continue
        if l.startswith('/--'): starts.append((i,'doc')); continue
        if l.startswith('/-'): starts.append((i,'comment')); continue
        if l.startswith('--'): continue
        if DROP_RE.match(l): starts.append((i,'drop')); continue
        if PREFIX_IN.match(l): starts.append((i,'prefix')); continue
        m=HEAD_RE.match(l)
        if m:
            if m.group(1):
                starts.append((i,'drop' if m.group(1)=='example' else 'decl'))
            else:
                # 'noncomputable section' / 'public section' are context
                starts.append((i,'ctx'))
            continue
        if l.strip() and re.fullmatch(MODS,l.strip()+' '): starts.append((i,'prefix')); continue  # modifier-only line
        # other col-0 lines (|, where, termination_by, ...) are continuations
    out=[]
    for k,(i,t) in enumerate(starts):
        j=starts[k+1][0] if k+1<len(starts) else len(lines)
        out.append(dict(a=i,b=j,t=t,text='\n'.join(lines[i:j])))
    # multi-line `variable ... in` / `open ... in`: also a prefix of the next command
    for c in out:
        if c['t']=='ctx' and re.match(r'^(set_option|open|variable|include|omit|attribute)\b',c['text']):
            body='\n'.join(l for l in c['text'].split('\n') if not l.strip().startswith('--')).rstrip()
            if re.search(r'\bin$',body): c['t']='prefix'
    # merge doc/prefix chunks into following decl/ctx chunk
    merged=[];pend=[]
    for c in out:
        if c['t'] in('doc','prefix'): pend.append(c); continue
        if pend:
            if c['t'] in('decl','ctx'):
                c=dict(a=pend[0]['a'],b=c['b'],t=c['t'],text='\n'.join([p['text'] for p in pend]+[c['text']]))
            else:
                merged.extend(dict(p,t='drop') for p in pend)
            pend=[]
        merged.append(c)
    merged.extend(dict(p,t='drop') for p in pend)
    return lines,merged
