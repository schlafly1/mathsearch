import json,csv,re
cases={c['id']:c for c in json.load(open('cases.json'))}
rows=[]
for cid,c in cases.items():
    t=open(f'logs/{cid}.result.txt').read(); i=t.rfind('\n{\n')+1 if not t.startswith('{') else 0
    r=json.loads(t[i:])
    man=json.load(open(f'manual/{cid}.json')) if cid in('A5','A6','S1','S2','S3') else []
    acts=sorted(set(r['actions']))
    cat=lambda a: 'deprecation' if a.startswith('deprecation') else 'add-to-slice' if 'add to slice' in a else 'open-namespace' if 'namespace' in a else 'drop-context' if a.startswith('drop context') else 'already-in-mathlib' if a.startswith('already') else 'other'
    fixcats={}
    for a in acts: fixcats[cat(a)]=fixcats.get(cat(a),0)+1
    tier='A' if r['ok'] and not man else 'B' if r['ok'] else 'C'
    rows.append(dict(case=cid,source=c['repo'],declaration=c['name'],pick=c['pick'],slice_decls=r['ndecl'],modules=r['nmods'],slice_lines=r.get('slice_lines'),
        tier=tier,compiles=r['ok'],sorry_free=(r.get('sorry') is False) if r['ok'] else '',rounds=r['rounds'],secs=r['secs'],
        auto_fixes=';'.join(f'{k}:{v}' for k,v in fixcats.items()),manual_edits=len(man),
        failure_reason=(r['errors'][0][2].split('\n\nHint')[0].replace('\n',' ')[:200] if r['errors'] else '')))
w=csv.DictWriter(open('results.csv','w'),fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
for x in rows: print(x['case'],x['tier'],x['slice_decls'],x['auto_fixes'],x['failure_reason'][:80])
