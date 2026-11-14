"""Current EV39 facts, session-aware return and exact 49-item preservation."""
import csv,hashlib,io,json,unittest
from decimal import Decimal,ROUND_HALF_UP
import score
from ev39_revision import ROOT,REV
from review_41_revision import before as position41_before
from update_ev39_regular_session import OUT,NEW,ANSWER,VARIANT,QUESTION

def rows(p):
    with p.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def gold():return next(g for g in score.read_jsonl(ROOT/'eval/golden_set.jsonl') if g['id']=='resp-006')
def pred(a):return dict(id='resp-006',answer=a,citations=['20260914800075'],numbers={},refused=False)

class EV39RegularSession(unittest.TestCase):
    @__import__("history_checks").historical
    def test_49_questions_and_rules_preserved(self):
        old=(REV/'before/eval/golden_set.jsonl').read_bytes().splitlines(keepends=True);new=position41_before(ROOT/'eval/golden_set.jsonl').splitlines(keepends=True)
        self.assertEqual(len(new),50)
        for a,b in zip(old,new):
            if json.loads(a)['id']!='resp-006':self.assertEqual(a,b)
        a=json.loads((REV/'before/eval/scoring_rules.json').read_text(encoding='utf-8'))['items'];b=json.loads(position41_before(ROOT/'eval/scoring_rules.json'))['items']
        self.assertEqual(set(a),set(b))
        for k in a:
            if k!='resp-006':self.assertEqual(a[k],b[k])
        for name,h in json.loads((REV/'protected_hashes.json').read_text(encoding='utf-8')).items():self.assertEqual(hashlib.sha256(position41_before(ROOT/name)).hexdigest(),h,name)

    def test_only_ev39_csv_rows_change(self):
        for path in OUT.glob('*.csv'):
            saved=REV/'before'/path.relative_to(ROOT)
            if not saved.exists():continue
            a=rows(saved);b=rows(path);self.assertEqual(len(a),len(b))
            for x,y in zip(a,b):
                if x.get('event_id')!='EV39' and x.get('question_id')!='resp-006':
                    self.assertEqual(x,{k:y[k] for k in x},path.name)
                    self.assertTrue(all(v=='' for k,v in y.items() if k not in x))

    def test_direct_official_body_covers_new_core(self):
        g=gold();self.assertEqual(g['question'],QUESTION);self.assertTrue(g['verified']);self.assertEqual(g['event_ids'],['EV39'])
        self.assertEqual(g['importance_approved'],'YES');self.assertEqual(g['human_final_answer_review_status'],'PENDING')
        meta=next(x for x in json.loads((NEW/'source_checks.json').read_text(encoding='utf-8')) if x['name']=='dart_body')
        self.assertEqual(meta['http_status'],200)
        self.assertEqual(hashlib.sha256((NEW/'sources/dart_body.html').read_bytes()).hexdigest(),g['evidence'][0]['source_sha256'])
        for t in ['LNG운반선 4척','1,407,800,000,000','13.2','2026-09-11','2029-09-28','계약금','선급금','공사진척에 따른 수금']:self.assertIn(t,meta['text'])
        self.assertIn('2026.09.14',meta['text'])

    def test_complete_answers_pass_without_six_ship_context(self):
        for a in [ANSWER,VARIANT,'공개 내용을 정리하면 다음과 같습니다. '+ANSWER]:self.assertEqual(score.score_item(gold(),pred(a))['status'],'correct')
        self.assertNotIn('6척',gold()['answer'])
        # This assertion describes the EV39 revision, before the authorized 41 migration.
        self.assertEqual(sum(json.loads(line)['verified'] for line in position41_before(ROOT/'eval/golden_set.jsonl').splitlines()),32)

    def test_errors_omissions_and_extra_claims_never_pass(self):
        for token in ['4척','1,407,800,000,000','13.2%','2026-09-11','2026-09-14','2029-09-28','계약금·선급금이 있으며','공사진척']:
            for changed in [ANSWER.replace(token,'불명확'),ANSWER.replace(token,'다른값')]:self.assertFalse(score.score_item(gold(),pred(changed))['correct'],token)
        old=json.loads((REV/'replacement.json').read_text(encoding='utf-8'))['before_golden']['answer']
        self.assertEqual(score.score_item(gold(),pred(old))['status'],'incorrect')
        for a in [ANSWER+' 실제로는 계약금이 없다.',ANSWER+' 전체 6척 계약금액은 99조원이다.',ANSWER.replace('체결일은 2026-09-11','체결일은 2026-09-14')]:self.assertFalse(score.score_item(gold(),pred(a))['correct'])
        self.assertEqual(score.score_item(gold(),pred('계약 조건은 위와 같습니다.'))['status'],'manual_review')

    def test_regular_price_kept_separate_from_unknown_session(self):
        r=next(r for r in rows(OUT/'market_observations.csv') if r['observation_id']=='EV39-3439-2026-09-15')
        self.assertEqual(r['regular_session_close_krw'],'20950');self.assertEqual(r['regular_session_close_time'],'15:30:00+09:00')
        self.assertEqual(r['competing_close_krw'],'20700');self.assertEqual(r['aftermarket_final_trade_krw'],'')
        self.assertEqual(r['competing_price_basis'],'UNKNOWN_NOT_PROVEN_AFTERMARKET');self.assertEqual(r['official_close_krw'],'')
        ret=(Decimal(20950)/Decimal(22100)-1)*100
        self.assertEqual(Decimal(r['stock_return']),ret.quantize(Decimal('.01'),rounding=ROUND_HALF_UP))
        market=(Decimal('6627.26')/Decimal('6684.37')-1)*100
        self.assertEqual(Decimal(r['market_adjusted_return']),(ret-market).quantize(Decimal('.01'),rounding=ROUND_HALF_UP))
        self.assertEqual(r['car_status'],'NOT_CALCULATED')
        self.assertEqual(r['causal_attribution'],'NOT_ESTABLISHED')

    def test_six_ships_preserved_only_as_media_supplement(self):
        s=json.loads((NEW/'supplementary_six_ships.json').read_text(encoding='utf-8'))
        self.assertEqual(s['total_ships'],6);self.assertFalse(s['company_original_verified']);self.assertFalse(s['required_for_core_answer'])
        self.assertEqual(s['reported_krw'],1647600000000)

if __name__=='__main__':unittest.main(verbosity=2)
