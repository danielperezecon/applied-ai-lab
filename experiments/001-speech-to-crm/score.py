"""Score a complete paired run. No network, no dependencies."""
import csv,json,re,sys,collections,pathlib,math
P=pathlib.Path(__file__).parent
FIELDS=('company','seats','budget_eur','commitment_date','commitment')
ARMS=('oracle','baseline','gemini')
def tokens(s):
 return re.findall(r'\w+',s.casefold())
def distance(a,b):
 d=list(range(len(b)+1))
 for i,x in enumerate(a,1):
  e=[i]
  for j,y in enumerate(b,1): e.append(min(e[-1]+1,d[j]+1,d[j-1]+(x!=y)))
  d=e
 return d[-1]
def equal(k,x,y):
 if x is None or y is None: return x is y
 if k in ('seats','budget_eur'): return type(x) in (int,float) and x==y
 return isinstance(x,str) and x.strip().casefold()==y.casefold()
def score(truth,record):
 return {k:k in record and equal(k,record[k],truth[k]) for k in FIELDS}
def main(path):
 fixtures={x['id']:x for x in json.loads((P/'fixtures.json').read_text())}
 with open(path,newline='') as f: rows=list(csv.DictReader(f))
 seen=set(); result=[]
 for r in rows:
  key=r['id'],r['arm']; assert key[0] in fixtures and key[1] in ARMS and key not in seen,key; seen.add(key)
  assert r['status'] in ('ok','asr_failed','extraction_failed'),f'Unfilled or invalid status: {key}'
  if r['arm']=='oracle': assert r['status']!='asr_failed' and r['transcript']==fixtures[key[0]]['reference'],key
  if r['status']!='asr_failed': assert r['transcript'].strip(),key
  if r['status']=='ok':
   record=json.loads(r['record_json']); assert isinstance(record,dict),key
  else: record={}
  ref=fixtures[key[0]]['reference']; hyp=r['transcript'] if r['status']!='asr_failed' else ''
  checks=score(fixtures[key[0]]['truth'],record)
  valid=set(record)==set(FIELDS)
  result.append(dict(id=key[0],arm=key[1],group=fixtures[key[0]]['group'],status=r['status'],surface_word_edits=distance(tokens(ref),tokens(hyp)),reference_words=len(tokens(ref)),**{k+'_correct':int(v) for k,v in checks.items()},record_correct=int(all(checks.values()) and valid),missing_fields=sum(k not in record for k in FIELDS),wrong_fields=sum(k in record and not v for k,v in checks.items()),unexpected_fields=len(set(record)-set(FIELDS))))
 assert seen=={(i,a) for i in fixtures for a in ARMS},'Missing rows'
 out=pathlib.Path(path).resolve().parent/'scored.csv'
 with out.open('w',newline='') as f:
  w=csv.DictWriter(f,fieldnames=list(result[0])); w.writeheader(); w.writerows(result)
 for arm in ARMS:
  rr=[x for x in result if x['arm']==arm]; n=len(rr); c=sum(sum(x[k+'_correct'] for k in FIELDS) for x in rr); full=sum(x['record_correct'] for x in rr); edits=sum(x['surface_word_edits'] for x in rr); words=sum(x['reference_words'] for x in rr)
  print(f'{arm}: surface WER {edits/words:.1%}; fields {c}/{n*len(FIELDS)}; complete records {full}/{n}; failed runs {sum(x["status"]!="ok" for x in rr)}')
 print('Per-case results:',out)
if __name__=='__main__':
 if '--self-test' in sys.argv:
  t=dict(company='Velmora',seats=15,budget_eur=None,commitment_date=None,commitment=None)
  assert all(score(t,t).values()); assert not score(t,{**t,'seats':50})['seats']; assert not score(t,{k:v for k,v in t.items() if k!='budget_eur'})['budget_eur']; assert distance(tokens('fifteen seats'),tokens('fifty seats'))==1; assert distance(tokens('a b'),[])==2; assert not equal('seats',True,1); print('Six scorer checks passed (synthetic unit tests only).')
 else: main(sys.argv[1] if len(sys.argv)>1 else P/'runs.csv')
