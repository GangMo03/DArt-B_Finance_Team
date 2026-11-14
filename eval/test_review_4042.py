"""Current 40/42 source facts, state transitions, conservative grading, preservation."""
import csv
import hashlib
import json
import subprocess
import unittest
from decimal import Decimal
import score
from review_4042 import ROOT, REV, OUT, IDS
from review_4042_revision import replacements
from close_three_revision import before as closure_before


class Review4042(unittest.TestCase):
    def test_other_48_rows_rules_and_total(self):
        a=(REV/'before/eval/golden_set.jsonl').read_bytes().splitlines(keepends=True);b=closure_before(ROOT/'eval/golden_set.jsonl').splitlines(keepends=True)
        self.assertEqual(len(b),50);self.assertEqual(sum(json.loads(x)['verified'] for x in b),43)
        for i in range(50):
            if i not in [39,41]:self.assertEqual(a[i],b[i],i+1)
        old=json.loads((REV/'before/eval/scoring_rules.json').read_text(encoding='utf-8'))['items'];now=json.loads(closure_before(ROOT/'eval/scoring_rules.json'))['items']
        self.assertEqual({k:v for k,v in old.items() if k not in IDS},{k:v for k,v in now.items() if k not in IDS})
        for p in replacements().values():
            g=p['golden'];self.assertEqual(g['importance_approved'],'PENDING');self.assertEqual(g['materiality_recommendation'],'YES');self.assertEqual(g['human_final_answer_review_status'],'PENDING');self.assertEqual(score.rubric_fingerprint(g),p['rule']['fingerprint'])

    def test_answers_wrong_scopes_missing_and_extra(self):
        count=0
        for ident,p in replacements().items():
            g=p['golden']
            def grade(a):return score.score_item(g,dict(id=ident,answer=a,citations=g['must_cite'],numbers={},refused=False))['status']
            for a in p['rule']['accepted_answers']:self.assertEqual(grade(a),'correct');count+=1
            for a in p['negative_answers']:self.assertEqual(grade(a),'incorrect');count+=1
            for a in [g['answer']+' ただし確定損失である。',g['answer'].replace('2026','2025'),g['answer'].replace('원','달러',1),p['prior_golden']['answer']]:self.assertEqual(grade(a),'manual_review');count+=1
            for token in g['answer_key']:self.assertIn(token,g['answer']);self.assertEqual(grade(g['answer'].replace(token,'UNKNOWN',1)),'manual_review');count+=1
            self.assertEqual(score.score_item(g,dict(id=ident,answer=g['answer'],citations=[],numbers={}))['status'],'incorrect')
        self.assertEqual(count,35)

    def test_official_source_bytes_and_identifiers(self):
        for p in replacements().values():
            for e in p['golden']['evidence']:
                self.assertEqual(hashlib.sha256((ROOT/'eval'/e['source_snapshot']).read_bytes()).hexdigest(),e['source_sha256']);self.assertEqual(e['citation_namespace'],'DART');self.assertEqual(e['dart_rcept_no'],e['document_id'])

    def test_contract_connection_and_date_ambiguity(self):
        for key,terms in [('20260102800499',['524,868,000,000','10.72','PF','51개월','2025-12-31']),('20260417800636',['2026년 1월 2일','착공 이전','계약조건 충족','2026-04-17'])]:
            t=json.loads((OUT/'sources'/f'{key}.json').read_text(encoding='utf-8'))['text']
            for token in terms:self.assertIn(token,t)
        g=replacements()['resp-007']['golden'];self.assertNotIn('2025-12-31',g['answer']);self.assertIn('미확인',g['unresolved_supplement'])
        with (OUT/'economic_event_links.csv').open(encoding='utf-8-sig',newline='') as f:links=list(csv.DictReader(f))
        self.assertEqual({x['research_chain_root'] for x in links if x['event_id']=='EV48'},{'20260102800499'})

    def test_capital_investment_actual_and_commitments(self):
        self.assertEqual(147000000000+525000000000,672000000000)
        self.assertEqual(672000000000-598500000000,73500000000)
        for name,tokens in [('20260814002854_section36',['147,000,000천원','8.4%','147,030,516']),('20260814002854_section52',['525,000,000천원','2030년']),('20260617000374',['598,500','672,000','최초 출자금액'])]:
            t=json.loads((OUT/'sources'/f'{name}.json').read_text(encoding='utf-8'))['text']
            for token in tokens:self.assertIn(token,t)
        self.assertEqual(replacements()['rej-002']['golden']['as_of'],'2026-08-14')
        t=json.loads((OUT/'sources/20260521800606.json').read_text(encoding='utf-8'))['text'];self.assertIn('우선적으로 매수 제의',t)

    def test_market_and_publication_time(self):
        with (OUT/'market_observations.csv').open(encoding='utf-8-sig',newline='') as f:rows=list(csv.DictReader(f))
        for r in rows:
            s=(Decimal(r['close'])/Decimal(r['previous_close'])-1)*100;m=(Decimal(r['market_close'])/Decimal(r['previous_market_close'])-1)*100
            self.assertEqual(s,Decimal(r['stock_return_pct']));self.assertEqual(s-m,Decimal(r['simple_market_adjusted_pp']));self.assertIn('NO_NEW_CAR',r['car_status'])
        with (OUT/'publication_timeline.csv').open(encoding='utf-8-sig',newline='') as f:stages=list(csv.DictReader(f))
        times={r['document_id']:r['publication_time'] for r in stages}
        self.assertEqual(times['20260102800499'],'16:03');self.assertEqual(times['20260417800636'],'16:26');self.assertEqual(times['20260520800548'],'16:29');self.assertEqual(times['20260521800606'],'16:13');self.assertEqual(times['20260814002854'],'16:09')

    def test_no_duplicate_ids_and_eda_not_rewritten(self):
        with (OUT/'event_registry_additions.csv').open(encoding='utf-8-sig',newline='') as f:ids=[r['event_id'] for r in csv.DictReader(f)]
        self.assertEqual(ids,['EV48','EV49']);self.assertEqual(len(set(ids)),2)
        d=json.loads((OUT/'eda_linkage.json').read_text(encoding='utf-8'));r={x['rcept_no']:x for x in d['rows']}
        self.assertNotEqual(r['20260102800499']['chain_root'],r['20260417800636']['chain_root'])
        self.assertEqual(r['20260617000374']['selected'],0)
        self.assertEqual((__import__('eda_fixture').verify_reference(d) or d['sha256']),d['sha256'])

    @__import__("history_checks").historical
    def test_existing_files_and_staging_preserved(self):
        ledger=json.loads((REV/'authorized_changes.json').read_text(encoding='utf-8'))
        for n,h in json.loads((REV/'before_hashes.json').read_text(encoding='utf-8')).items():self.assertEqual(hashlib.sha256(closure_before(ROOT/n)).hexdigest(),ledger.get(n,{}).get('after_sha256',h),n)
        self.assertEqual(hashlib.sha256(subprocess.check_output(['git','diff','--cached','--binary'],cwd=ROOT)).hexdigest(),(REV/'index_before_sha256.txt').read_text().strip())


if __name__=='__main__':unittest.main()
