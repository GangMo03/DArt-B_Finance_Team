"""Current fact007 policy, seven materiality approvals and preserved old work."""
from copy import deepcopy
import json
from unittest.mock import patch
import unittest

import score
from review_revision import ROOT,REV,replacement
from validate_review_update import check

def prediction():
    g=replacement()['golden']
    return dict(id='fact-007',answer=g['answer'],numbers={},citations=__import__('citation_sources').required_citations(g),refused=False)

class ReviewUpdateRegression(unittest.TestCase):
    @__import__("history_checks").historical
    def test_current_consistency_and_original_preservation(self):
        self.assertEqual(check()['status'],'PASS')

    def test_new_fact007_both_required_facts(self):
        g=replacement()['golden'];p=prediction()
        for text in [g['answer'],'평균 인상률은 9.7%이고 시행일은 2024-10-24입니다.',
                     '평균 9.7% 인상하며 2024년 10월 24일부터 시행합니다.',
                     '산업용 전기요금을 평균 9.7퍼센트 인상하며 2024-10-24부터 적용합니다.']:
            with self.subTest(answer=text):self.assertEqual(score.score_item(g,dict(p,answer=text))['status'],'correct')
        for text in ['평균 인상률은 9.8%이고 시행일은 2024-10-24입니다.',
                     '평균 인상률은 9.7%이고 시행일은 2024-10-23입니다.',
                     '산업용 전기요금을 평균 9.7% 인하하며 2024-10-24부터 적용합니다.',
                     '산업용 전기요금을 평균 9.7%p 인상하며 2024-10-24부터 적용합니다.']:
            with self.subTest(answer=text):self.assertEqual(score.score_item(g,dict(p,answer=text))['status'],'incorrect')
        for text in ['평균 9.7% 인상합니다.','2024-10-24부터 시행합니다.',g['answer']+' 실제로는 주택용 요금입니다.']:
            with self.subTest(answer=text):self.assertEqual(score.score_item(g,dict(p,answer=text))['status'],'manual_review')

    def test_old_answers_no_longer_approved(self):
        old=json.loads((REV/'before/eval/scoring_rules.json').read_text(encoding='utf-8'))['items']['fact-007']
        for answer in old['accepted_answers']:
            self.assertEqual(score.score_item(replacement()['golden'],dict(prediction(),answer=answer))['status'],'incorrect')

    def test_historical_business_segment_cases_are_only_historical(self):
        import test_fact_006_010_rules as historical
        old_rows=score.read_jsonl(REV/'before/eval/golden_set.jsonl');g=next(r for r in old_rows if r['id']=='fact-007')
        rules=json.loads((REV/'before/eval/scoring_rules.json').read_text(encoding='utf-8'))['items']
        with patch.object(score,'load_rules',return_value=rules):
            for ident,label,answer,expected in historical.ARCHIVED_FACT007_CASES:
                if label=='canonical':answer=g['answer']
                p=dict(prediction(),answer=answer,citations=__import__('citation_sources').required_citations(g))
                self.assertEqual(score.score_item(g,p)['status'],expected,label)

    def test_new_source_verification_not_inherited_and_citation_limit_explicit(self):
        g=replacement()['golden']
        self.assertEqual(g['verified_date'],'2026-11-12')
        self.assertEqual(g['human_final_answer_review_status'],'PENDING')
        self.assertEqual(g['event_ids'],['EV21']);self.assertFalse(g['must_cite'])
        self.assertIsNone(g['evidence'][0]['dart_rcept_no'])
        self.assertEqual(score.score_item(dict(g,verified=False),prediction())['status'],'manual_review')
        # Checked policy URL is now supported through an explicit source group.
        self.assertEqual(score.score_item(g,dict(prediction(),citations=[g['evidence'][0]['url']]))['status'],'correct')

if __name__=='__main__':unittest.main()
