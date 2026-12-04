"""Collect result.json files of a work dir into a CSV: python3 -m transplant.tables <workdir> <out.csv> [tier-rules]"""
import json,os,sys,csv
def tier(r):
    if r['ok'] and not r.get('manual_edits') and not (r.get('repair') or {}).get('kept'): return 'A'
    if r['ok']: return 'B'
    return 'C'
def main():
    work,out=sys.argv[1:3]; rows=[]
    for cid in sorted(os.listdir(work),key=lambda x:(x[0],int(''.join(c for c in x if c.isdigit()) or 0))):
        p=os.path.join(work,cid,'result.json')
        if not os.path.exists(p): continue
        r=json.load(open(p))
        rows.append(dict(case=cid,declaration=r['name'],slice_decls=r['ndecl'],modules=r['nmods'],slice_lines=r['slice_lines'],tier=tier(r),
            compiles=r['ok'],sorry_free=(r.get('sorry') is False) if r['ok'] else '',rounds=r['rounds'],
            fixes=';'.join(f'{k}:{v}' for k,v in r['fix_categories'].items()),fix_detail=' | '.join(a[:120] for a in r['actions']),
            repair_kept=len((r.get('repair') or {}).get('kept',[])),subst=(r.get('subst') or {}).get('summary',''),
            failure=(r['errors'][0]['msg'].split('\n\nHint')[0].replace('\n',' ')[:220] if r['errors'] else '')))
    w=csv.DictWriter(open(out,'w'),fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    for x in rows: print(x['case'],x['tier'],x['slice_decls'],x['fixes'],x['failure'][:90])
if __name__=='__main__': main()
