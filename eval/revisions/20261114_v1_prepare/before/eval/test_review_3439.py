"""Six replacement questions: scope, dates, conditions and old CAR answers."""
import json,unittest
import score
from review_3439 import ROOT,OUT,REV,IDS,read

def patches():return json.loads((REV/'replacements.json').read_text(encoding='utf-8'))
def prediction(g,a):return dict(id=g['id'],answer=a,citations=g['must_cite'],numbers={},refused=False)

class Review3439Regression(unittest.TestCase):
 def test_complete_answers_and_natural_variant(self):
  for i,p in patches().items():
   for a in p['rule']['accepted_answers']:
    with self.subTest(id=i):self.assertEqual(score.score_item(p['golden'],prediction(p['golden'],a))['status'],'correct' if p['golden']['verified'] else 'manual_review')
 def test_scope_conditions_old_company_car_and_causality(self):
  for i,p in patches().items():
   for a in p['negative_answers']:
    with self.subTest(id=i,answer=a):self.assertEqual(score.score_item(p['golden'],prediction(p['golden'],a))['status'],'incorrect' if p['golden']['verified'] else 'manual_review')
 def test_missing_numbers_dates_and_unknown_append(self):
  for i,p in patches().items():
   g=p['golden']
   for token in g['answer_key']:
    if token in g['answer']:self.assertFalse(score.score_item(g,prediction(g,g['answer'].replace(token,'불명확',1)))['correct'],(i,token))
   self.assertEqual(score.score_item(g,prediction(g,g['answer']+' 실제로는 반대입니다.'))['status'],'manual_review')
 def test_type_and_verification_are_separate(self):
  for i,p in patches().items():
   g=p['golden'];self.assertNotEqual(g['type'],'이벤트반응');self.assertEqual(g['importance_approved'],'YES');self.assertNotIn('answer_status',g)
  self.assertFalse(patches()['resp-006']['golden']['verified'])
 def test_unverified_six_ship_total_never_auto_passes(self):
  g=patches()['resp-006']['golden'];self.assertEqual(score.score_item(g,prediction(g,g['answer']))['status'],'manual_review')
 def test_alteogen_uses_kosdaq_and_missing_series_not_inferred(self):
  for r in read(OUT/'market_observations.csv'):
   if '-3439-' not in r['observation_id']:continue
   if r['event_id']=='EV35':self.assertEqual(r['benchmark'],'KOSDAQ')
   if r['event_id'] in ['EV36','EV37','EV38']:self.assertFalse(r.get('stock_return'))
   self.assertEqual(r['car_status'],'NOT_CALCULATED')
 def test_full_preservation_and_linkage(self):
  from validate_review_3439 import check
  r=check();self.assertEqual(r['unchanged_question_and_rule_count'],44);self.assertEqual(r['active_after'],38)
 def test_wrong_dates_units_and_extra_subjects_never_pass(self):
  for i,p in patches().items():
   g=p['golden'];a=g['answer']
   bad_dates=a.replace('2024','2021').replace('2025','2022').replace('2026','2023')
   bad_units=a.replace('달러','원') if '달러' in a else a.replace('원','달러')
   for invalid in [bad_dates,bad_units,a+' 계약상대방은 다른 회사이다.']:
    with self.subTest(id=i):self.assertFalse(score.score_item(g,prediction(g,invalid))['correct'])
 def test_market_claim_disagreement_is_not_confirmed(self):
  # Replay the earlier unadopted stage; current session adoption has its own tests.
  import csv,io
  from ev39_revision import before
  row=next(r for r in csv.DictReader(io.StringIO(before(OUT/'market_observations.csv').decode('utf-8-sig'))) if r['observation_id']=='EV39-3439-2026-09-15')
  self.assertEqual(row['user_stock_return'],'-6.33')
  self.assertNotEqual(row['stock_return'],row['user_stock_return'])
  self.assertEqual(row['verification_status'],'USER_LOCAL_DISAGREEMENT_PENDING')

if __name__=='__main__':unittest.main(verbosity=2)
