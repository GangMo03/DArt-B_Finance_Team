"""Position 41: economic identity, required facts, conservative scoring, preservation."""
import hashlib,json,unittest
from copy import deepcopy
import score
from review_41_revision import ROOT,REV,replacement
from review_4345_revision import before as position4345_before

class Position41Regression(unittest.TestCase):
 def test_only_position41_and_rule_changed(self):
  old=(REV/'before/eval/golden_set.jsonl').read_bytes().splitlines(keepends=True)
  now=position4345_before(ROOT/'eval/golden_set.jsonl').splitlines(keepends=True)
  self.assertEqual(len(now),50)
  for i,(a,b) in enumerate(zip(old,now)):
   if i!=40:self.assertEqual(a,b,i+1)
  rules=json.loads(position4345_before(ROOT/'eval/scoring_rules.json'))['items'];prior=json.loads((REV/'before/eval/scoring_rules.json').read_text(encoding='utf-8'))['items']
  self.assertEqual(set(rules),set(prior))
  for k,v in prior.items():
   if k!='rej-001':self.assertEqual(rules[k],v,k)
 def test_complete_answer_and_all_eight_requirements(self):
  g=replacement()['golden'];self.assertTrue(g['verified']);self.assertEqual(g['importance_approved'],'PENDING')
  p=dict(id=g['id'],answer=g['answer'],citations=g['must_cite'],numbers={},refused=False)
  self.assertEqual(score.score_item(g,p)['status'],'correct')
  for token in ['2025-05-07','11억 달러','1,569,260,000,000','1,660,670,000,000','달러 청구액 증액이 아니다','KCAB','지급의무 확정을 뜻하지 않는다','자회사']:
   with self.subTest(token=token):
    bad=dict(p,answer=p['answer'].replace(token,'알 수 없음'))
    self.assertFalse(score.score_item(g,bad)['correct'])
  for text in [replacement()['prior_golden']['answer'],replacement()['prior_rule']['accepted_answers'][0],g['answer']+' 실제로는 전액 확정 손실이다.','원화 청구액이 늘었으므로 달러 청구액도 증액됐다.']:
   self.assertEqual(score.score_item(g,dict(p,answer=text))['status'],'manual_review')
  self.assertEqual(score.score_item(g,dict(p,refused=True))['status'],'incorrect')
  self.assertEqual(score.score_item(g,dict(p,citations=[]))['status'],'incorrect')
 def test_single_dispute_and_eda_read_only(self):
  p=replacement();base=ROOT/'research/disclosure_features/event_market_review/updates_20261113_rej001'
  import csv
  with (base/'economic_event_links.csv').open(encoding='utf-8-sig') as f:rows=list(csv.DictReader(f))
  self.assertEqual(len(rows),5);self.assertEqual({r['event_id'] for r in rows},{p['event_id']})
  self.assertEqual({r['representative_rcept_no'] for r in rows},{'20250507800786'})
  d=json.loads((base/'eda_linkage.json').read_text(encoding='utf-8'))
  self.assertEqual((__import__('eda_fixture').verify_reference(d) or d['sha256']),d['sha256'])
  initial=next(x for x in d['rows'] if x['rcept_no']=='20250507800786')
  self.assertEqual([initial[k] for k in ['selected','original_candidate','parse_status','event_date']],[1,1,'ok','2025-05-08'])
  self.assertAlmostEqual(initial['car1']*100,4.72834808)
  self.assertAlmostEqual(initial['car5']*100,-1.54922849)
  self.assertAlmostEqual(initial['car20']*100,7.47575557)
  for e in p['golden']['evidence']:
   self.assertEqual(hashlib.sha256((ROOT/'eval'/e['source_snapshot']).read_bytes()).hexdigest(),e['source_sha256'])
  with (base/'information_registry_additions.csv').open(encoding='utf-8-sig') as f:infos=list(csv.DictReader(f))
  self.assertEqual({r['information_id'] for r in infos},set(p['golden']['information_ids']))
  with (base/'market_observations.csv').open(encoding='utf-8-sig') as f:market=next(csv.DictReader(f))
  from decimal import Decimal
  self.assertEqual(Decimal(market['stock_return_percent']),(Decimal(market['close_krw'])/Decimal(market['previous_close_krw'])-1)*100)
  self.assertEqual(Decimal(market['stock_return_percent'])-Decimal(market['market_return_percent']),Decimal(market['market_adjusted_return_pp']))
  self.assertEqual(market['car_status'],'NOT_CALCULATED')
 @__import__("history_checks").historical
 def test_protected_inputs_and_index(self):
  baseline=json.loads((REV/'before_hashes.json').read_text(encoding='utf-8'))
  allowed={'eval/golden_set.jsonl','eval/scoring_rules.json','eval/review_revision.py','eval/ev39_revision.py','eval/test_scoring.py','eval/test_ev39_regular_session.py','eval/validate_review_update.py','research/disclosure_features/event_market_review/current_review.json'}
  for n,h in baseline.items():
   if n not in allowed:self.assertEqual(hashlib.sha256(position4345_before(ROOT/n)).hexdigest(),h,n)
  import subprocess
  self.assertEqual(subprocess.check_output(['git','diff','--cached','--binary'],cwd=ROOT),(REV/'index_before.patch').read_bytes())

if __name__=='__main__':unittest.main()
