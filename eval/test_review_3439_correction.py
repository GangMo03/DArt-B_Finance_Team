"""Regression checks for evidence provenance and unadopted price candidates."""
import ast,json,unittest
import csv,io
from decimal import Decimal
from correct_review_3439 import ROOT,OUT,REV,AUDIT,EVENTS,FILES,rows,digest
from ev39_revision import before as ev39_before

# This suite replays the earlier all-withheld correction stage. The current EV39
# stage is tested separately; historical expected values/hashes stay unchanged.
def rows(path):
    return list(csv.DictReader(io.StringIO(ev39_before(path).decode('utf-8-sig'))))

class Review3439Correction(unittest.TestCase):
    @__import__("history_checks").historical
    def test_protected_files_exactly_preserved(self):
        hashes=json.loads((REV/'protected_hashes.json').read_text(encoding='utf-8'))
        for name,h in hashes.items():
            with self.subTest(file=name):self.assertEqual(digest(ev39_before(ROOT/name)),h)

    def test_only_six_event_rows_changed_and_revision_exact(self):
        ledger=json.loads((REV/'changes.json').read_text(encoding='utf-8'))
        for name in FILES:
            self.assertEqual(digest((REV/'before'/name).read_bytes()),ledger[name]['before_sha256'])
            self.assertEqual(digest(ev39_before(OUT/name)),ledger[name]['after_sha256'])
            if not name.endswith('.csv'):continue
            old=rows(REV/'before'/name);new=rows(OUT/name)
            self.assertEqual(len(old),len(new))
            for a,b in zip(old,new):
                if a['event_id'] not in EVENTS:
                    self.assertEqual(a,{k:b[k] for k in a})

    def test_golden_50_core_verification_and_approval_separate(self):
        gs=list(map(json.loads,ev39_before(ROOT/'eval/golden_set.jsonl').decode('utf-8').splitlines()))
        self.assertEqual(len(gs),50);self.assertEqual(sum(g['verified'] for g in gs),31)
        for i,g in enumerate(gs[33:39],34):
            self.assertEqual(g['event_ids'],['EV'+str(i)])
            self.assertEqual(g['importance_approved'],'YES')
            self.assertEqual(g['verified'],i<39)

    def test_no_conflicting_price_adopted(self):
        for r in rows(OUT/'market_observations.csv'):
            if r['event_id'] not in EVENTS:continue
            for key in ['stock_return','market_return','market_adjusted_return']:self.assertEqual(r[key],'')
            self.assertEqual(r['car_status'],'NOT_CALCULATED')
            self.assertEqual(r['causal_attribution'],'NOT_ESTABLISHED')
        r=next(r for r in rows(OUT/'market_observations.csv') if r['observation_id']=='EV39-3439-2026-09-15')
        self.assertEqual(r['local_end_close_krw'],'20950');self.assertEqual(r['competing_close_krw'],'20700')
        self.assertEqual(r['official_close_krw'],'')
        self.assertLess(abs(Decimal(r['competing_return_percent'])-(Decimal(20700)/Decimal(22100)-1)*100),Decimal('1e-20'))

    def test_candidates_have_actual_saved_price_and_index_sources(self):
        source={}
        for name in ['additional_access_attempts.json','benchmark_access_attempts.json']:
            for a in json.loads((AUDIT/name).read_text(encoding='utf-8')):
                if a.get('http_status')!=200 or not a['name'].startswith('naver_'):continue
                raw=(AUDIT/'sources'/(a['name']+'.bin')).read_bytes();self.assertEqual(digest(raw),a['sha256'])
                code=a['name'].split('_')[1]
                for x in ast.literal_eval(a['text'].strip())[1:]:source[(code,x[0])]=Decimal(str(x[4]))
        matched=0
        for r in rows(OUT/'market_observations.csv'):
            if r['event_id'] not in EVENTS or not r.get('portal_stock_return_percent'):continue
            matched+=1;date=r['end_date'].replace('-','');start=r['start_date'].replace('-','')
            stock=(source[(r['stock_code'],date)]/source[(r['stock_code'],start)]-1)*100
            index=(source[(r['benchmark'],date)]/source[(r['benchmark'],start)]-1)*100
            self.assertEqual(Decimal(r['portal_stock_return_percent']),stock)
            self.assertEqual(Decimal(r['portal_market_return_percent']),index)
            self.assertLess(abs(Decimal(r['portal_market_adjusted_candidate_pp'])-(stock-index)),Decimal('1e-20'))
        self.assertEqual(matched,17)

    def test_krx_login_failure_not_success_and_media_not_primary(self):
        data=json.loads((AUDIT/'access_attempts.json').read_text(encoding='utf-8'))
        blocked=[a for a in data if a['name'].startswith('krx_')]
        self.assertEqual(len(blocked),4)
        for a in blocked:self.assertEqual(a['access_status'],'AUTHENTICATION_REQUIRED_NO_BYPASS')
        for a in data:
            if 'file' in a:self.assertEqual(digest((ROOT/a['file']).read_bytes()),a['sha256'])
        ir=json.loads((AUDIT/'shi_ir_text.json').read_text(encoding='utf-8'))
        self.assertEqual(len(ir['pages']),21);self.assertGreater(ir['publication_date'],'2026-09-14')

    def test_lgd_difference_preserved_not_repaired(self):
        r=rows(OUT/'lgd_amount_reconciliation.csv')
        self.assertEqual(sum(int(x['closing_187_56']) for x in r[:3]),int(r[3]['closing_187_56']))
        self.assertEqual(sum(int(x['closing_200_82']) for x in r[:3])-int(r[3]['closing_200_82']),1)
        a=json.loads((AUDIT/'lgd_rounding_analysis.json').read_text(encoding='utf-8'))
        self.assertNotEqual(a['rows'][0]['half_up_from_rounded_old_krw'],a['rows'][0]['source_new_fx_krw'])
        # Existence of overlapping rounding intervals is not proof of the publisher's algorithm.
        ratio=Decimal('200.82')/Decimal('187.56')
        for x in r[:3]:
            old=Decimal(x['closing_187_56']);new=Decimal(x['closing_200_82'])
            self.assertLess(max((old-Decimal('.5'))*ratio,new-Decimal('.5')),min((old+Decimal('.5'))*ratio,new+Decimal('.5')))

if __name__=='__main__':unittest.main(verbosity=2)
