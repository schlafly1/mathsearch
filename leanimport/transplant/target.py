"""The target Lean workspace (toolchain + Mathlib) and compilation against it."""
import os,re,subprocess,time
MSG_RE=re.compile(r'^(.*?\.lean):(\d+):(\d+): (error|warning|info)(?:\([^)]*\))?: ',re.M)

class Target:
    def __init__(self,path):
        self.path=os.path.abspath(path)
        tc=open(os.path.join(self.path,'lean-toolchain')).read().strip()
        self.toolchain=tc
        d=os.path.expanduser('~/.elan/toolchains/'+tc.replace('/','--').replace(':','---'))
        self.lean=os.path.join(d,'bin','lean')
        self.leanpath=self._leanpath(d)
    def _leanpath(self,tcdir):
        pk=os.path.join(self.path,'.lake','packages')
        ps=[os.path.join(pk,p,'.lake','build','lib','lean') for p in sorted(os.listdir(pk))] if os.path.isdir(pk) else []
        ps.append(os.path.join(self.path,'.lake','build','lib','lean'))
        ps.append(os.path.join(tcdir,'lib','lean'))
        return ':'.join(ps)
    def has_module(self,mod):
        rel=os.path.join(*mod.split('.'))+'.olean'
        return any(os.path.exists(os.path.join(d,rel)) for d in self.leanpath.split(':'))
    def find_moved(self,mod):
        """a deleted module's likely new home: unique target module with the same last component (same root)"""
        if not hasattr(self,'_bylast'):
            self._bylast={}
            for d in self.leanpath.split(':'):
                if '/mathlib/' not in d or not os.path.isdir(d): continue
                for root,_,fs in os.walk(d):
                    for f in fs:
                        if f.endswith('.olean'):
                            m=os.path.relpath(os.path.join(root,f),d)[:-6].replace('/','.')
                            self._bylast.setdefault(m.rsplit('.',1)[-1],[]).append(m)
        kids=sorted(m for ms in self._bylast.values() for m in ms if m.startswith(mod+'.') and m.count('.')==mod.count('.')+1)
        if kids: return kids  # module split into a directory: import its children
        c=[m for m in self._bylast.get(mod.rsplit('.',1)[-1],[]) if m.split('.')[0]==mod.split('.')[0]]
        return [c[0]] if len(c)==1 else None
    def check(self):
        ml=[p for p in self.leanpath.split(':') if '/mathlib/' in p]
        if ml and not os.path.exists(os.path.join(ml[0],'Mathlib.olean')):
            raise SystemExit(f'target Mathlib oleans missing under {ml[0]}: run `lake exe cache get` in {self.path}')
    def compile(self,srcroot,libroot,p,rel,timeout=3600):
        olean=os.path.join(libroot,rel[:-5]+'.olean'); os.makedirs(os.path.dirname(olean),exist_ok=True)
        env=dict(os.environ,LEAN_PATH=self.leanpath+':'+libroot)
        t=time.time()
        try:
            r=subprocess.run(['bash','-c',f'ulimit -s unlimited; exec {self.lean} -R {srcroot} -o {olean} -i {olean[:-6]}.ilean {p}'],capture_output=True,text=True,env=env,timeout=timeout)
            out=r.stdout+r.stderr; rc=r.returncode
        except subprocess.TimeoutExpired:
            out=f'{p}:1:0: error: timeout after {timeout}s'; rc=124
        return rc,parse_msgs(out),out,time.time()-t
    def run_file(self,p,libroot,timeout=1800):
        env=dict(os.environ,LEAN_PATH=self.leanpath+':'+libroot)
        r=subprocess.run(['bash','-c',f'ulimit -s unlimited; exec {self.lean} {p}'],capture_output=True,text=True,env=env,timeout=timeout)
        return r.returncode,r.stdout+r.stderr

def parse_msgs(out):
    msgs=[]; ms=list(MSG_RE.finditer(out))
    for i,m in enumerate(ms):
        end=ms[i+1].start() if i+1<len(ms) else len(out)
        msgs.append(dict(line=int(m.group(2)),col=int(m.group(3)),sev=m.group(4),msg=out[m.end():end].strip()))
    return msgs
