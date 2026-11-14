"""Official-source review 49-50; current boundary and conservative scoring."""
import csv
import hashlib
import json
import subprocess
import unittest
from decimal import Decimal
import score
from review_4950 import ROOT, REV, OUT, IDS
from review_4950_revision import replacements


class Review4950(unittest.TestCase):
    def test_only_last_two_rows_and_rules_changed(self):
        a=(REV/'before/eval/golden_set.jsonl').read_bytes().splitlines(keepends=True)
        from review_4042_revision import before as before4042
        b=before4042(ROOT/'eval/golden_set.jsonl').splitlines(keepends=True)
        self.assertEqual(len(b),50);self.assertEqual(a[:48],b[:48])
        self.assertEqual(sum(json.loads(r)['verified'] for r in b),41)
        old=json.loads((REV/'before/eval/scoring_rules.json').read_text(encoding='utf-8'))['items']
        now=json.loads(before4042(ROOT/'eval/scoring_rules.json'))['items']
        self.assertEqual({k:v for k,v in old.items() if k not in IDS},{k:v for k,v in now.items() if k not in IDS})
        for p in replacements().values():
            self.assertEqual(p['golden']['importance_approved'],'PENDING')
            self.assertEqual(p['golden']['materiality_recommendation'],'YES')
            self.assertEqual(p['golden']['human_final_answer_review_status'],'PENDING')
            self.assertEqual(p['rule']['fingerprint'],score.rubric_fingerprint(p['golden']))

    def test_approved_rejected_and_manual_variants(self):
        results=[]
        for ident,p in replacements().items():
            g=p['golden']
            def grade(a):return score.score_item(g,dict(id=ident,answer=a,numbers={},citations=g['must_cite'],refused=False))['status']
            for a in p['rule']['accepted_answers']:
                self.assertEqual(grade(a),'correct');results.append(dict(id=ident,answer=a,status='correct'))
            for a in p['negative_answers']:
                self.assertEqual(grade(a),'incorrect');results.append(dict(id=ident,answer=a,status='incorrect'))
            for a in [p['prior_golden']['answer'],g['answer']+' 因果効果が確定した。',g['answer'].replace('2023','2022').replace('2025','2024'),g['answer'].replace('원','달러',1),g['answer'].replace(g['answer_key'][0],'UNKNOWN',1),'확인이 필요합니다.']:
                self.assertEqual(grade(a),'manual_review');results.append(dict(id=ident,answer=a,status='manual_review'))
        # Results are asserted in memory; test execution does not rewrite evidence.
        self.assertEqual(len(results),25)

    def test_source_hashes_and_namespaces(self):
        for p in replacements().values():
            for e in p['golden']['evidence']:
                raw=(ROOT/'eval'/e['source_snapshot']).read_bytes()
                self.assertEqual(hashlib.sha256(raw).hexdigest(),e['source_sha256'])
                self.assertEqual(e['citation_namespace'],'DART')
                self.assertEqual(e['dart_rcept_no'],e['document_id'])

    def test_scope_total_and_tax_basis(self):
        self.assertEqual(29344000000+28480000000,57824000000)
        t=json.loads((OUT/'sources/20260515001572_section12.json').read_text(encoding='utf-8'))['text']
        for x in ['57,824,000,000','2026년 11월 30일','2024년 7월 23일','2025년 6월 20일']:self.assertIn(x,t)
        for key,token in [('20250620800077','VAT 포함'),('20240723800158','제세공과금')]:
            self.assertIn(token,json.loads((OUT/'sources'/f'{key}.json').read_text(encoding='utf-8'))['text'])

    def test_sale_receivable_and_cash_difference_not_invented(self):
        t=json.loads((OUT/'sources/20240419000675_section77.json').read_text(encoding='utf-8'))['text']
        for x in ['402,974','450,000','Soteria Bidco']:self.assertIn(x,t)
        t=json.loads((OUT/'sources/20260317000830_section75.json').read_text(encoding='utf-8'))['text']
        self.assertIn('전액 수취',t);self.assertIn('450,000',t)
        self.assertEqual(859974-(402974+450000),7000)
        self.assertIn('원인',replacements()['rej-010']['golden']['unresolved_supplement'])

    def test_bad_eda_chain_and_unique_ids(self):
        with (OUT/'economic_event_links.csv').open(encoding='utf-8-sig',newline='') as f:rows=list(csv.DictReader(f))
        bad=[r for r in rows if r['relationship']=='REJECTED_EDA_LINK_NANOENTEK_2022']
        self.assertEqual(len(bad),4)
        for r in bad:
            t=json.loads((OUT/'sources'/f"{r['document_id']}.json").read_text(encoding='utf-8'))['text']
            self.assertIn('나노엔텍',t);self.assertEqual(r['research_chain_root'],'')
        with (OUT/'event_registry_additions.csv').open(encoding='utf-8-sig',newline='') as f:ids=[r['event_id'] for r in csv.DictReader(f)]
        self.assertEqual(ids,['EV46','EV47']);self.assertEqual(len(set(ids)),2)

    def test_market_returns_and_publication_time(self):
        with (OUT/'market_observations.csv').open(encoding='utf-8-sig',newline='') as f:rows=list(csv.DictReader(f))
        for r in rows:
            s=(Decimal(r['close'])/Decimal(r['previous_close'])-1)*100
            m=(Decimal(r['market_close'])/Decimal(r['previous_market_close'])-1)*100
            self.assertEqual(s,Decimal(r['stock_return_pct']));self.assertEqual(s-m,Decimal(r['simple_market_adjusted_pp']))
            self.assertEqual(r['car_status'],'NOT_CALCULATED')
        for filename,token in [('listing_20250620_2.json','09:27'),('listing_20230302_3.json','07:37')]:
            d=json.loads((OUT/'sources'/filename).read_text(encoding='utf-8'));self.assertIn(token,d['rows'][0])

    @__import__("history_checks").historical
    def test_all_existing_inputs_and_current_index_preserved(self):
        changes=json.loads((REV/'authorized_changes.json').read_text(encoding='utf-8'))
        from review_4042_revision import before as before4042
        for name,h in json.loads((REV/'before_hashes.json').read_text(encoding='utf-8')).items():
            self.assertEqual(hashlib.sha256(before4042(ROOT/name)).hexdigest(),changes.get(name,{}).get('after_sha256',h),name)
        raw=subprocess.run(['git','diff','--cached','--binary'],cwd=ROOT,capture_output=True,check=True).stdout
        self.assertEqual(hashlib.sha256(raw).hexdigest(),(REV/'index_before_sha256.txt').read_text().strip())


if __name__=='__main__':unittest.main()
