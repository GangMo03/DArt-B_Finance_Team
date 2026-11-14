"""HMM same-event chain, attribution, temporal boundary and preservation tests."""
import hashlib
import json
import subprocess
import unittest
from decimal import Decimal
from unittest.mock import patch
import score
from hmm_final_revision import ROOT, REV, OUT, replacements


def prediction(g, answer=None):
    return dict(id=g['id'], answer=g['answer'] if answer is None else answer,
                citations=g['must_cite'], refused=False,
                numbers={f"{n['metric']}|{n.get('stock_code') or n.get('corp_code')}|{n['period']}": n['value'] for n in g.get('numbers', [])})


class HMMFinal(unittest.TestCase):
    def test_other_49_rows_rules_and_approvals(self):
        old = (REV/'before/eval/golden_set.jsonl').read_bytes().splitlines(keepends=True)
        now = __import__('v1_revision').before(ROOT/'eval/golden_set.jsonl').splitlines(keepends=True)
        self.assertEqual(len(now), 50)
        self.assertEqual(sum(json.loads(x)['verified'] for x in now), 50)
        ar = json.loads((REV/'before/eval/scoring_rules.json').read_text(encoding='utf-8'))['items']
        br = json.loads(__import__('v1_revision').before(ROOT/'eval/scoring_rules.json'))['items']
        for a, b in zip(old, now):
            ga, gb = json.loads(a), json.loads(b)
            if ga['id'] != 'num-013':
                self.assertEqual(a, b); self.assertEqual(ar[ga['id']], br[ga['id']])
            else:
                for k in ['id','type','question','event_ids','group_ids','sample_ids','as_of','numbers','importance_approved','human_materiality_approved','human_final_answer_review_status','human_approval_scope']:
                    self.assertEqual(ga.get(k), gb.get(k), k)
        g = replacements()['num-013']['golden']
        self.assertEqual(g['human_final_answer_review_status'], 'PENDING')
        self.assertEqual(br['num-013']['fingerprint'], score.rubric_fingerprint(g))

    def test_correct_wrong_unknown_and_required_citations(self):
        p = replacements()['num-013']; g = p['golden']
        for a in p['rule']['accepted_answers']:
            self.assertEqual(score.score_item(g, prediction(g, a))['status'], 'correct')
        for a in p['negative_answers']:
            self.assertEqual(score.score_item(g, prediction(g, a))['status'], 'incorrect')
        for a in [g['answer']+' 추가적인 전망이 있습니다.', '4조원 4.697조원 8척 25년', g['answer']+' 모두 신규 이익이다.']:
            self.assertEqual(score.score_item(g, prediction(g, a))['status'], 'manual_review')
        for receipt in g['must_cite']:
            pred = prediction(g); pred['citations'] = [r for r in g['must_cite'] if r != receipt]
            self.assertEqual(score.score_item(g, pred)['status'], 'incorrect')
        pred = prediction(g); pred['numbers'] = {}
        self.assertEqual(score.score_item(g, pred)['status'], 'incorrect')

    def test_original_sources_and_chain(self):
        g = replacements()['num-013']['golden']
        for e in g['evidence']:
            if not e['information_id'].startswith('EV13-FINAL-'): continue
            self.assertEqual(hashlib.sha256((ROOT/'eval'/e['source_snapshot']).read_bytes()).hexdigest(), e['source_sha256'])
            self.assertLessEqual(e['published_date'], g['as_of'])
            if e['citation_namespace'] == 'DART': self.assertEqual(e['document_id'], e['dart_rcept_no'])
            else: self.assertIsNone(e['dart_rcept_no'])
        source = lambda n: json.loads((OUT/'sources'/f'{n}.json').read_text(encoding='utf-8'))['text']
        for term in ['2026.07.09', '2026.08.07', '확정공시']: self.assertIn(term, source('20260908800128'))
        self.assertIn('뉴스 제공 HMM', source('hmm_distributed'))
        self.assertIn('성사되면', source('maeil_online'))
        self.assertEqual(Decimal('4697159508000')-Decimal('4000000000000'), Decimal('697159508000'))

    def test_eda_identity_and_no_backdating(self):
        d = json.loads((OUT/'eda_scope_check.json').read_text(encoding='utf-8'))
        self.assertEqual(d['cutoff'], '2026-06-30')
        self.assertEqual(d['decision'], 'A_POST_CUTOFF_SOURCE_VALIDATION_ONLY')
        self.assertEqual(d['company']['stock_code'], '011200')
        self.assertEqual(d['related_investment']['rcept_no'], '20260624800682')
        self.assertEqual(d['contract_receipts_present'], [])
        self.assertEqual(d['metadata_contract_receipts_present'], [])
        self.assertFalse(d['attach_investment_car_to_contract'])
        self.assertEqual(d['original_event']['reference_date'], '2026-09-08')
        g = replacements()['num-013']['golden']
        self.assertEqual(g['as_of'], '2026-09-08')
        self.assertEqual(len(g['information_ids']), len(set(g['information_ids'])))

    @__import__("history_checks").historical
    def test_before_after_and_protected_files_index(self):
        p = replacements()['num-013']
        for a in p['rule']['accepted_answers']:
            with patch.object(score, 'load_rules', return_value={'num-013': p['prior_rule']}):
                self.assertEqual(score.score_item(p['prior_golden'], prediction(p['prior_golden'], a))['status'], 'manual_review')
            self.assertEqual(score.score_item(p['golden'], prediction(p['golden'], a))['status'], 'correct')
        base = json.loads((REV/'before_hashes.json').read_text(encoding='utf-8'))
        ledger = json.loads((REV/'authorized_changes.json').read_text(encoding='utf-8'))
        for n, h in base.items():
            self.assertEqual(hashlib.sha256((ROOT/n).read_bytes()).hexdigest(), ledger.get(n, {}).get('after_sha256', h), n)
        self.assertEqual(hashlib.sha256(subprocess.check_output(['git','diff','--cached','--binary'], cwd=ROOT)).hexdigest(), (REV/'index_sha256.txt').read_text().strip())


if __name__ == '__main__': unittest.main()
