"""Current three-item source closure and immutable historical replay boundary."""
import hashlib
import json
import subprocess
import unittest
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch
import score
from close_three import OUT, IDS
from close_three_revision import ROOT, REV, replacements
from close_four_revision import before as four_before


def prediction(g, text=None):
    return dict(id=g['id'], answer=g['answer'] if text is None else text,
                citations=g['must_cite'], refused=False,
                numbers={f"{n['metric']}|{n.get('stock_code') or n.get('corp_code')}|{n['period']}":n['value'] for n in g.get('numbers',[])})


class CloseThree(unittest.TestCase):
    def test_other_47_rows_rules_and_approval_preserved(self):
        old=(REV/'before/eval/golden_set.jsonl').read_bytes().splitlines(keepends=True)
        now=four_before(ROOT/'eval/golden_set.jsonl').splitlines(keepends=True)
        self.assertEqual(len(now),50);self.assertEqual(sum(json.loads(x)['verified'] for x in now),45)
        oldrules=json.loads((REV/'before/eval/scoring_rules.json').read_text(encoding='utf-8'))['items']
        newrules=json.loads(four_before(ROOT/'eval/scoring_rules.json'))['items']
        for a,b in zip(old,now):
            ga,gb=json.loads(a),json.loads(b)
            if ga['id'] not in IDS:self.assertEqual(a,b);self.assertEqual(oldrules[ga['id']],newrules[ga['id']])
            else:
                for k in ['question','event_ids','group_ids','sample_ids','as_of','importance_approved','human_materiality_approved','human_final_answer_review_status','human_approval_scope']:
                    self.assertEqual(ga.get(k),gb.get(k), (ga['id'],k))
        self.assertEqual(len({x['id'] for x in map(json.loads,now)}),50)
        from review_revision import current_verified_count
        self.assertEqual(current_verified_count(),sum(g['verified'] for g in score.read_jsonl(ROOT/'eval/golden_set.jsonl')))

    def test_exact_answers_wrong_facts_and_unknown_prose(self):
        for ident,p in replacements().items():
            g=p['golden'];expected='manual_review' if ident=='num-013' else 'correct'
            for a in p['rule']['accepted_answers']:
                self.assertEqual(score.score_item(g,prediction(g,a))['status'],expected)
            for a in p['negative_answers']:
                r=score.score_item(g,prediction(g,a));self.assertFalse(r['correct'])
                if g['verified']:self.assertEqual(r['status'],'incorrect')
            for a in [g['answer']+' 결과에 대한 추가 해석이 있습니다.',g['answer']+' 모두 신규 현금 지출이다.', '39.87% 7,807,563 25년']:
                self.assertEqual(score.score_item(g,prediction(g,a))['status'],'manual_review')
            p0=prediction(g);p0['citations']=[]
            self.assertEqual(score.score_item(g,p0)['status'],'incorrect')

    def test_original_source_hashes_and_dates(self):
        for p in replacements().values():
            g=p['golden']
            for e in g['evidence']:
                if '-CLOSE-' not in e['information_id']:continue
                self.assertEqual(hashlib.sha256((ROOT/'eval'/e['source_snapshot']).read_bytes()).hexdigest(),e['source_sha256'])
                self.assertLessEqual(e['published_date'],g['as_of'])
                if e['citation_namespace']=='DART':self.assertEqual(e['dart_rcept_no'],e['document_id'])
                elif e['citation_namespace']=='KIND_document':self.assertIsNone(e['dart_rcept_no'])
        self.assertFalse(replacements()['num-013']['golden']['verified'])
        self.assertNotIn('2023-03-12',replacements()['list-001']['golden']['answer_key'])
        self.assertNotIn('20260312000856',replacements()['list-002']['golden']['must_cite'])

    def test_tender_and_cancellation_arithmetic(self):
        self.assertEqual(4166821+4166820,8333641)
        self.assertEqual(4946821+4554220,9501041)
        self.assertEqual(1167400+8333641,9501041)
        self.assertEqual(Decimal('20.76')+Decimal('19.11'),Decimal('39.87'))
        self.assertGreater(18880227,8333641)
        self.assertEqual(5918674+1888889,7807563)
        for name,terms in [('20230328000300',['18,880,227','8,333,641','9,501,041','39.87%']),('20230216800001',['24,718,099','159,835','5년']),('20250814003110_section7',['7,807,563','소각하였습니다']),('20260128800545',['2026-03-13','298,000'])]:
            t=json.loads((OUT/'sources'/f'{name}.json').read_text(encoding='utf-8'))['text']
            for term in terms:self.assertIn(term,t)

    @__import__("history_checks").historical
    def test_baseline_files_and_index(self):
        ledger=json.loads((REV/'authorized_changes.json').read_text(encoding='utf-8'))
        for n,h in json.loads((REV/'before_hashes.json').read_text(encoding='utf-8')).items():
            self.assertEqual(hashlib.sha256(four_before(ROOT/n)).hexdigest(),ledger.get(n,{}).get('after_sha256',h),n)
        self.assertEqual(hashlib.sha256(subprocess.check_output(['git','diff','--cached','--binary'],cwd=ROOT)).hexdigest(),(REV/'index_before_sha256.txt').read_text().strip())

    def test_before_after_are_recorded(self):
        cases=[]
        oldrules=json.loads((REV/'before/eval/scoring_rules.json').read_text(encoding='utf-8'))['items']
        for ident,p in replacements().items():
            for label,a in [('canonical',p['golden']['answer']),('extra_clause',p['golden']['answer']+' すべて完了。'),*[(f'negative_{i}',x) for i,x in enumerate(p['negative_answers'])]]:
                pred=prediction(p['golden'],a)
                with patch.object(score,'load_rules',return_value=oldrules):before=score.score_item(p['prior_golden'],pred)
                after=score.score_item(p['golden'],pred)
                cases.append(dict(item_id=ident,label=label,prediction=pred,before=before,after=after))
        # No file writes in tests; the command-line validation runner records the same cases.
        saved=json.loads((OUT/'grading_comparison.json').read_text(encoding='utf-8'))
        self.assertEqual(cases,saved)


if __name__=='__main__':unittest.main()
