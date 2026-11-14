"""Current-question regressions, independently of preserved historical fixtures."""
import json, unittest
from copy import deepcopy
import score
from review_2432 import ROOT,OUT,REV,IDS,ALL_IDS,read
from review_revision import top_archived_scorer,top_archived_item,top_archived_prediction

def data():return json.loads((REV/'replacements.json').read_text(encoding='utf-8'))
def prediction(g,answer):return dict(id=g['id'],answer=answer,numbers={},citations=__import__('citation_sources').required_citations(g),refused=False)

class Review2432Regression(unittest.TestCase):
 def test_current_answers_and_variants(self):
  for ident,p in data().items():
   for a in p['rule']['accepted_answers']:
    with self.subTest(id=ident,answer=a):self.assertEqual(score.score_item(p['golden'],prediction(p['golden'],a))['status'],'correct' if p['golden']['verified'] else 'manual_review')

 def test_incomplete_and_unknown_expressions_require_review(self):
  for ident,p in data().items():
   for a in ['일부 숫자만 확인했습니다.','날짜는 맞습니다.',p['golden']['answer']+' 실제로는 반대입니다.']:
    with self.subTest(id=ident):self.assertEqual(score.score_item(p['golden'],prediction(p['golden'],a))['status'],'manual_review')

 def test_wrong_state_not_approved(self):
  for ident,p in data().items():
   self.assertEqual(score.score_item(p['golden'],prediction(p['golden'],p['wrong_state_answer']))['status'],'incorrect' if p['golden']['verified'] else 'manual_review',ident)

 def test_old_answers_not_accepted_and_historical_fixture_preserved(self):
  before=top_archived_scorer()
  for ident,p in data().items():
   g=p['golden'];old=top_archived_item(ident);pred=top_archived_prediction(ident)
   self.assertTrue(before.score_item(old,pred)['correct'],ident)
   self.assertFalse(score.score_item(g,prediction(g,old['answer']))['correct'],ident)

 def test_mutated_numbers_dates_and_subjects_never_approved(self):
  for ident,p in data().items():
   a=p['golden']['answer']
   for changed in [a.replace('2023','2022').replace('2024','2021').replace('2025','2020').replace('2026','2019'),a+' 계약금액은 당기 확정 이익이다.',a+' 다른 기업의 계약이다.']:
    self.assertFalse(score.score_item(p['golden'],prediction(p['golden'],changed))['correct'],ident)

 def test_required_elements_missing_never_auto_approved(self):
  for ident,p in data().items():
   for token in p['golden']['answer_key']:
    a=p['golden']['answer']
    if token not in a:continue
    with self.subTest(id=ident,omitted=token):self.assertFalse(score.score_item(p['golden'],prediction(p['golden'],a.replace(token,'불명확',1)))['correct'])

 @__import__("history_checks").historical
 def test_nine_approvals_and_ktg_preserved(self):
  approvals=read(OUT/'question_importance_approvals.csv')
  self.assertEqual({r['question_id'] for r in approvals},set(ALL_IDS));self.assertTrue(all(r['importance_approved']=='YES' for r in approvals))
  for name in ['golden_set.jsonl','scoring_rules.json']:
   old=(REV/'before/eval'/name).read_text(encoding='utf-8');now=(ROOT/'eval'/name).read_text(encoding='utf-8')
   if name.endswith('jsonl'):
    extract=lambda t:next(l for l in t.splitlines() if json.loads(l)['id']=='list-003')
    self.assertEqual(extract(old),extract(now))
   else:self.assertEqual(json.loads(old)['items']['list-003'],json.loads(now)['items']['list-003'])

 def test_integrity_ids_scope_and_source_snapshots(self):
  from validate_review_2432 import check
  self.assertEqual(check()['status'],'PASS')

if __name__=='__main__':unittest.main(verbosity=2)
