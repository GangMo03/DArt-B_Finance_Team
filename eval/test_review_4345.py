"""43–45: source provenance, scope/status mistakes, exact preservation and CLI."""
import csv,hashlib,json,subprocess,sys,tempfile,unittest
from copy import deepcopy
from decimal import Decimal
import score
from review_4345 import ROOT,REV,OUT,IDS
from review_4345_revision import replacements
from review_4648_revision import before as before4648

def read(path):
 with path.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def pred(g,a):return dict(id=g['id'],answer=a,citations=g['must_cite'].copy(),numbers={},refused=False)

class Review4345(unittest.TestCase):
 def test_only_three_items_and_rules_change(self):
  a=(REV/'before/eval/golden_set.jsonl').read_bytes().splitlines(keepends=True);b=before4648(ROOT/'eval/golden_set.jsonl').splitlines(keepends=True)
  self.assertEqual(len(a),50);self.assertEqual(len(b),50)
  p=replacements()
  for i,(old,new) in enumerate(zip(a,b)):
   if i not in [42,43,44]:self.assertEqual(old,new,i+1)
   else:self.assertEqual(json.loads(new),p[json.loads(new)['id']]['golden'])
  old=json.loads((REV/'before/eval/scoring_rules.json').read_text(encoding='utf-8'))['items'];now=json.loads(before4648(ROOT/'eval/scoring_rules.json'))['items']
  for ident in old:
   if ident not in IDS:self.assertEqual(old[ident],now[ident],ident)
  self.assertEqual(set(old),set(now))
  self.assertEqual(json.loads(a[40]),json.loads(b[40]))
 def test_approved_complete_and_variant_or_verified_gate(self):
  for ident,p in replacements().items():
   g=p['golden'];self.assertEqual(g['importance_approved'],'YES');self.assertEqual(g['human_final_answer_review_status'],'PENDING')
   self.assertEqual(score.rubric_fingerprint(g),p['rule']['fingerprint'])
   for answer in p['rule']['accepted_answers']:
    with self.subTest(id=ident):self.assertEqual(score.score_item(g,pred(g,answer))['status'],'correct' if g['verified'] else 'manual_review')
   for key in g['answer_key']:
    if key in g['answer']:self.assertFalse(score.score_item(g,pred(g,g['answer'].replace(key,'UNKNOWN',1)))['correct'],(ident,key))
   for answer in p['negative_answers']:
    self.assertEqual(score.score_item(g,pred(g,answer))['status'],'incorrect' if g['verified'] else 'manual_review')
   wrong_unit=g['answer'].replace('원','달러') if '원' in g['answer'] else g['answer'].replace('2.5422618주','2.5422618원')
   self.assertNotEqual(wrong_unit,g['answer'])
   wrong_date=g['answer'].replace('2025','2022').replace('2024','2021').replace('2026','2023')
   self.assertNotEqual(wrong_date,g['answer'])
   for answer in [p['prior_golden']['answer'],g['answer']+' 실제로는 모두 반대다.',wrong_date,wrong_unit]:
    self.assertFalse(score.score_item(g,pred(g,answer))['correct'],ident)
 def test_official_source_bytes_and_scope(self):
  for p in replacements().values():
   for e in p['golden']['evidence']:
    self.assertEqual(hashlib.sha256((ROOT/'eval'/e['source_snapshot']).read_bytes()).hexdigest(),e['source_sha256'])
    self.assertTrue(e['url'].startswith('https://dart.fss.or.kr/'))
    self.assertLessEqual(e['published_date'],p['golden']['as_of'])
  usa=json.loads((OUT/'sources/20251124800400.json').read_text(encoding='utf-8'))['text']
  hde=json.loads((OUT/'sources/20251124800414.json').read_text(encoding='utf-8'))['text']
  actual=json.loads((OUT/'sources/hanwha_2025_related_parties.json').read_text(encoding='utf-8'))['text']
  self.assertIn('427,910,400,000',usa);self.assertIn('427,910,400,000',hde);self.assertIn('37.50',hde)
  self.assertIn('2025년 12월 22일',actual);self.assertIn('29,070',actual)
  later=json.loads((OUT/'sources/20251223800556.json').read_text(encoding='utf-8'))['text'];self.assertIn('2025-12-23',later)
 def test_naver_direction_schedules_and_uncompleted_state(self):
  p=replacements()['rej-004'];g=p['golden'];a=g['answer']
  for wrong in [a.replace('두나무 1주당 네이버파이낸셜','네이버파이낸셜 1주당 두나무'),a.replace('2027-03-31','2026-03-31'),a+' NAVER의 현금 전액 인수가 완료됐다.']:
   self.assertFalse(score.score_item(g,pred(g,wrong))['correct'])
  m=json.loads((OUT/'sources/20261007800306.json').read_text(encoding='utf-8'));self.assertIn('2027-02-26',m['text']);self.assertIn('2027-03-31',m['text'])
  stages=[x for x in read(OUT/'publication_timeline.csv') if x['event_id']==g['event_ids'][0] and x['after_eda_cutoff']=='YES']
  self.assertEqual({s['dart_rcept_no'] for s in stages},{'20260706800561','20261007800306'})
 def test_zinc_calculation_withdrawal_and_bad_eda_root(self):
  self.assertEqual(3732650*670000,2500875500000)
  self.assertEqual(135052488000+2300000000000+65823012000,2500875500000)
  # Historical unverified state remains in the original migration record.
  p=json.loads((REV/'replacements.json').read_text(encoding='utf-8'))['rej-005'];self.assertFalse(p['golden']['verified'])
  self.assertIsNone(p['golden']['verified_by'])
  links=read(OUT/'economic_event_links.csv');r=[x for x in links if x['dart_rcept_no'] in ['20241113000148','20241114000001']]
  self.assertEqual(len(r),2)
  self.assertEqual({x['eda_chain_root'] for x in r},{'20241108000441'})
  self.assertEqual({x['research_chain_root'] for x in r},{'20241030000098'})
  self.assertNotIn('20241108000441',{x['dart_rcept_no'] for x in links})
  text=json.loads((OUT/'sources/20241211800806.json').read_text(encoding='utf-8'))['text'];self.assertIn('6.5',text);self.assertIn('7.5',text)
 def test_registry_inheritance_and_distinct_funding_route(self):
  rows=read(OUT/'event_registry_additions.csv');ids={r['event_id'] for r in rows};self.assertEqual(len(ids),3);self.assertNotIn('EV40',ids)
  manifest=json.loads((OUT/'review_manifest.json').read_text(encoding='utf-8'));self.assertEqual(manifest['parent_directory'],'updates_20261113_rej001')
  info={r['information_id']:r['event_id'] for r in read(OUT/'information_registry_additions.csv')}
  for p in replacements().values():
   for iid in p['golden']['information_ids']:self.assertEqual(info[iid],p['golden']['event_ids'][0])
  separate=[r for r in read(OUT/'economic_event_links.csv') if r['relationship']=='RELATED_DISTINCT_INVESTMENT_ROUTE_NOT_SAME_FUNDS']
  self.assertEqual({r['research_chain_root'] for r in separate},{'20251124800444'})
 def test_market_arithmetic_and_car_unchanged(self):
  for r in read(OUT/'market_observations.csv'):
   raw=json.loads((ROOT/r['stock_source']).read_text(encoding='utf-8'))['rows'][1:]
   previous,current=r['previous_trading_date'].replace('-',''),r['trading_date'].replace('-','')
   self.assertIn((previous,current),[(a[0],b[0]) for a,b in zip(raw,raw[1:])])
   self.assertEqual(Decimal(r['stock_return_percent']),(Decimal(r['close_candidate_krw'])/Decimal(r['previous_close_candidate_krw'])-1)*100)
   self.assertEqual(Decimal(r['market_adjusted_return_pp']),Decimal(r['stock_return_percent'])-Decimal(r['market_return_percent']))
   self.assertEqual(r['car_status'],'NOT_CALCULATED');self.assertEqual(r['regular_session_close_confirmed_krw'],'')
  d=json.loads((OUT/'eda_linkage.json').read_text(encoding='utf-8'))
  self.assertEqual((__import__('eda_fixture').verify_reference(d) or d['sha256']),d['sha256'])
 @__import__("history_checks").historical
 def test_inputs_index_and_cli(self):
  changed=json.loads((REV/'authorized_changes.json').read_text(encoding='utf-8'))
  from review_45_revision import before as before45
  for n,h in json.loads((REV/'before_hashes.json').read_text(encoding='utf-8')).items():
   if n not in changed:self.assertEqual(hashlib.sha256(before45(ROOT/n)).hexdigest(),h,n)
  self.assertEqual(subprocess.check_output(['git','diff','--cached','--binary'],cwd=ROOT),(REV/'index_before.patch').read_bytes())
  with tempfile.TemporaryDirectory() as tmp:
   folder=__import__('pathlib').Path(tmp);ps=folder/'p.jsonl';result=folder/'out.json'
   ps.write_text(''.join(json.dumps(pred(p['golden'],p['golden']['answer']),ensure_ascii=False)+'\n' for p in replacements().values()),encoding='utf-8')
   r=subprocess.run([sys.executable,'-B',str(ROOT/'eval/score.py'),'--golden',str(ROOT/'eval/golden_set.jsonl'),'--pred',str(ps),'--scope','all','--out',str(folder/'out.md'),'--json-out',str(result)],cwd=ROOT,capture_output=True)
   self.assertEqual(r.returncode,0,r.stderr)
   rows={r['id']:r for r in json.loads(result.read_text(encoding='utf-8'))['rows']}
   for k,p in replacements().items():self.assertEqual(rows[k]['status'],'correct' if p['golden']['verified'] else 'manual_review')

if __name__=='__main__':unittest.main()
