from copy import deepcopy
import json,unittest
import score
from validate_review_1117 import ROOT,OUT,REV,read,check
G=json.loads((REV/'replacement.json').read_text(encoding='utf-8'))
def pred(answer=None):
    g=G['golden']
    return dict(id='num-007',answer=answer or g['answer'],citations=g['must_cite'].copy(),numbers={f"{n['metric']}|{n['stock_code']}|{n['period']}":n['value'] for n in g['numbers']},refused=False)

class Review1117(unittest.TestCase):
    @__import__("history_checks").historical
    def test_preservation_linkage_and_counts(self):self.assertEqual(check()['status'],'PASS')
    def test_new_approved_answers_and_conversion(self):
        for a in score.load_rules()['num-007']['accepted_answers']:
            with self.subTest(answer=a):self.assertEqual(score.score_item(G['golden'],pred(a))['status'],'correct')
    def test_wrong_amount_direction_bound_sum_and_units(self):
        text='확정된 팹 건설 투자액 5296200000000원보다 장기 총투자 계획액 20000000000000원 이상이 더 큽니다. 건설비와 향후 장비투자를 포함하므로 합산하지 않습니다.'
        for a in [text.replace('5296200000000','5296200000001'),text.replace('20000000000000','19000000000000'),text.replace('이상','이하'),text.replace('큽니다','작습니다'),text.replace('합산하지 않습니다','합산합니다'),text.replace('5296200000000원','5296200000000조원')]:
            with self.subTest(answer=a):self.assertEqual(score.score_item(G['golden'],pred(a))['status'],'incorrect')
        p=pred();k=next(iter(p['numbers']));p['numbers'][k]={'value':5296200000000,'unit':'USD'}
        self.assertEqual(score.score_item(G['golden'],p)['status'],'incorrect')
    def test_unknown_missing_and_contradictory_claims_not_approved(self):
        for text in ['장기 총투자가 더 큽니다.',G['golden']['answer']+' 실제로는 모두 집행 완료했습니다.',G['golden']['answer']+' SK스퀘어가 직접 지출합니다.','2022년에 확정된 금액입니다.']:
            self.assertEqual(score.score_item(G['golden'],pred(text))['status'],'manual_review')
        p=pred();p['numbers']={};self.assertEqual(score.score_item(G['golden'],p)['status'],'incorrect')
    def test_retired_zinc_answers_are_not_current_answers(self):
        for text in G['prior_rule']['accepted_answers']:
            self.assertEqual(score.score_item(G['golden'],pred(text))['status'],'incorrect')
        self.assertEqual(G['prior_golden']['event_ids'],['EV12'])
    def test_verification_not_inherited_and_citation_limitation(self):
        self.assertEqual(score.score_item(dict(G['golden'],verified=False),pred())['status'],'manual_review')
        p=pred();p['citations'].append(G['golden']['evidence'][1]['url'])
        self.assertEqual(score.score_item(G['golden'],p)['status'],'incorrect')
    def test_zinc_counts_one_event_two_result_scopes(self):
        rows=read(OUT/'event_market_review.csv');self.assertEqual(sum(r['event_id']=='EV12' for r in rows),1)
        result=next(r for r in read(OUT/'publication_timeline.csv') if r['event_id']=='EV12' and r['stage_type']=='OFFER_RESULT')
        for s in ['3,623,075','4,140,657','2,040,030','2,331,302']:self.assertIn(s,result['content'])

if __name__=='__main__':unittest.main()
