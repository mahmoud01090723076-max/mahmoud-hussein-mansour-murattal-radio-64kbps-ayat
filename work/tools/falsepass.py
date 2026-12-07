import json,os,re,sys
sys.path.insert(0,'/tmp/w13/bin')
import rule122 as R
ROOT='/tmp/w13'
ref=R.load_ref()
rows=[]
for s in ('018','019','020'):
    d=json.load(open(os.path.join(ROOT,'work','spans_%s.json'%s),encoding='utf-8'))
    for r in d['files']:
        n=r['file']
        if n.endswith('000'): continue
        tk=R.tokens(n,'mainread_std')
        if not tk: continue
        s_,a_=int(n[:3]),int(n[3:])
        nxt=ref.get('%03d%03d'%(s_,a_+1),'')
        nxt=[x for x in nxt.split() if R.norm(x)]
        if not nxt: continue
        last_norm=R.norm(tk[-1]); exp_nxt=R.norm(nxt[-1])
        match = last_norm==exp_nxt or R.imlai(last_norm,exp_nxt) or R.lev(last_norm,exp_nxt)<=1 or (last_norm and (last_norm in exp_nxt or exp_nxt in last_norm))
        rows.append((n,match,len(exp_nxt)))
tot=len(rows); bad=[r for r in rows if r[1]]; short=[r for r in bad if r[2]<=3]
print('rows scored',tot)
print('not distinguishable from the next ayah by this test:',len(bad),'of',tot)
print('of those, through a next-ayah edge word of three letters or fewer:',len(short),[r[0] for r in short])
json.dump({'rows_scored':tot,'indistinguishable':len(bad),'short_edge':len(short),
           'indistinguishable_files':[r[0] for r in bad],'short_edge_files':[r[0] for r in short],
           'instrument':'standard whole-file read, rules 110-115 classes, next-ayah last word as expected'},
          open('/tmp/w13/work/falsepass_018_020.json','w'),ensure_ascii=False,indent=1)
