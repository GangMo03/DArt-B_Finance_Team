from copy import deepcopy
import json,unittest
import score
from validate_review_1823 import ROOT,OUT,REV,IDS,read,check
P=json.loads((REV/'replacements.json').read_text(encoding='utf-8'))
def pred(i,text=None):
    g=P[i]['golden']
    return dict(id=i,answer=text or g['answer'],citations=__import__('citation_sources').required_citations(g),numbers={f"{n['metric']}|{n['stock_code']}|{n['period']}":n['value'] for n in g['numbers']},refused=False)

class Review1823(unittest.TestCase):
    @__import__("history_checks").historical
    def test_integrity_46_questions_and_prior17_preserved(self):self.assertEqual(check()['status'],'PASS')
    def test_source_checked_answers_and_exact_conversion(self):
        for i in ['num-010','num-011','num-012']:
            for text in P[i]['rule']['accepted_answers']:
                with self.subTest(id=i,answer=text):self.assertEqual(score.score_item(P[i]['golden'],pred(i,text))['status'],'correct')
    def test_old_answers_not_reused(self):
        for i,r in P.items():
            for text in r['prior_rule']['accepted_answers']:
                with self.subTest(id=i,answer=text):self.assertNotEqual(score.score_item(r['golden'],pred(i,text))['status'],'correct')
    def test_cet1_binding_thresholds_and_extra_claims(self):
        text=P['num-010']['golden']['answer']
        for old,new in [('13%','13.5%'),('13.5%','13%'),('초과하는','이하인'),('다음 연도','당해연도')]:
            self.assertEqual(score.score_item(P['num-010']['golden'],pred('num-010',text.replace(old,new)))['status'],'incorrect')
        for text in ['13%와 13.5%입니다.',text+' 추가로 모든 자본을 지급합니다.']:
            self.assertEqual(score.score_item(P['num-010']['golden'],pred('num-010',text))['status'],'manual_review')
        p=pred('num-010');k=next(iter(p['numbers']));p['numbers'][k]+=0.001
        self.assertEqual(score.score_item(P['num-010']['golden'],p)['status'],'incorrect')
    def test_cash_state_inclusion_and_structured_units(self):
        for i,text in [('num-011','기보유분 255,428주와 신규 취득 완료 1,691,425주를 소각했습니다.'),('num-011','두 소각 방식 모두 신규 현금 지출이 없습니다.'),('num-012','인수가액과 총투입을 합하여 1조1600억원입니다.'),('num-012','초기 운영비는 정확히 2400억원입니다.')]:
            self.assertNotEqual(score.score_item(P[i]['golden'],pred(i,text))['status'],'correct')
        for i in ['num-010','num-011','num-012']:
            p=pred(i);k=next(iter(p['numbers']));p['numbers'][k]={'value':p['numbers'][k],'unit':'USD'}
            self.assertEqual(score.score_item(P[i]['golden'],p)['status'],'incorrect')
        for i in IDS:
            p=pred(i);p['answer']+=' 반대로 이미 전액 집행됐습니다.'
            self.assertNotEqual(score.score_item(P[i]['golden'],p)['status'],'correct')
    def test_unverified_hmm_and_materiality_never_promoted(self):
        g=P['num-013']['golden'];self.assertFalse(g['verified'])
        for text in [g['answer'],g['answer'].replace('25년','30년'),g['answer'].replace('미확정','확정'),g['answer'].replace('2030년','2026년'),'약4조원에서확정4.7조원입니다.']:
            self.assertEqual(score.score_item(g,pred('num-013',text))['status'],'manual_review')
        rows=read(OUT/'event_market_review.csv');self.assertEqual(sum(r['human_materiality_approved']=='PENDING' for r in rows),6)
    def test_company_source_citation_limitation_not_faked(self):
        g=P['num-012']['golden'];self.assertEqual(g['must_cite'],[]);self.assertIsNone(g['evidence'][0]['document_id'])
        p=pred('num-012');p['citations']=[g['evidence'][0]['url']]
        self.assertEqual(score.score_item(g,p)['status'],'correct')
    def test_prior_events_retained_and_cash_not_annual_revenue(self):
        active={r['event_id'] for r in read(OUT/'active_events.csv')}
        self.assertTrue({'EV01','EV02','EV04','EV08','EV13','EV21','EV22','EV23','EV24','EV25'}<=active)
        self.assertEqual(len(active),24)
        rows=read(OUT/'publication_timeline.csv');signed=next(r for r in rows if r['event_id']=='EV16' and r['stage_type']=='CONTRACT_SIGNED_NOT_PUBLICATION')
        self.assertEqual(signed['publication_date'],'');self.assertEqual(signed['occurrence_date'],'2026-09-09')

if __name__=='__main__':unittest.main()
