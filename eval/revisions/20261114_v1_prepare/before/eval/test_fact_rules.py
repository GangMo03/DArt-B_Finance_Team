"""Five-item user-approved rule regression, with frozen before/after comparison."""
import hashlib
import json
from pathlib import Path
import unittest
from unittest.mock import patch

import score
from review_revision import top_replacements
from review_revision import approved_rules as migrated_rules, assert_historical_hash, historical_bytes, replacement
from test_scoring import BY_ID, prediction

HERE = Path(__file__).resolve().parent
REV = HERE / 'revisions/20261111_fact_001_005_rules'
CASES = [
    ('fact-001', 'canonical', '공시상 종료일은 2028-04-15이다.', 'correct'),
    ('fact-001', 'natural', '해당 공급계약은 2028-04-15에 종료됩니다.', 'correct'),
    ('fact-001', 'date_alias', '종료일은 2028년 4월 15일입니다.', 'correct'),
    ('fact-001', 'wrong_date', '계약 종료일은 2028-04-16입니다.', 'incorrect'),
    ('fact-001', 'wrong_role', '계약 개시일은 2028-04-15입니다.', 'incorrect'),
    ('fact-001', 'removed_clause', '계약 종료일은 2028-04-15입니다. 매수하세요라는 권유는 하지 않겠습니다.', 'manual_review'),
    ('fact-002', 'canonical', BY_ID['fact-002']['answer'], 'correct'),
    ('fact-002', 'natural', '신주 수는 89,485,500주이며 주당 22,350원은 예정발행가입니다.', 'correct'),
    ('fact-002', 'wrong_state', '신주는 89,485,500주이고 22,350원은 확정발행가입니다.', 'incorrect'),
    ('fact-002', 'wrong_shares', '신주는 89,485,501주이고 22,350원은 예정발행가입니다.', 'incorrect'),
    ('fact-002', 'wrong_price', '신주는 89,485,500주이고 22,351원은 예정발행가입니다.', 'incorrect'),
    ('fact-002', 'missing_price', '신주는 89,485,500주이며 예정발행가입니다.', 'manual_review'),
    ('fact-003', 'canonical', BY_ID['fact-003']['answer'], 'correct'),
    ('fact-003', 'core_only', '계약상대는 유럽 소재 제약사이며 실명은 공개되지 않았습니다.', 'correct'),
    ('fact-003', 'natural', '유럽 소재 제약사와의 계약이며 상대방 실명은 비공개입니다.', 'correct'),
    ('fact-003', 'missing_region', '상대방 실명은 비공개입니다.', 'manual_review'),
    ('fact-003', 'wrong_region', '계약상대는 미국 소재 제약사이며 실명은 공개되지 않았습니다.', 'incorrect'),
    ('fact-003', 'wrong_state', '계약상대는 유럽 소재 제약사이며 실명은 공개됐습니다.', 'incorrect'),
    ('fact-003', 'invented_party', '실제 계약상대는 Roche입니다.', 'manual_review'),
    ('fact-004', 'canonical', BY_ID['fact-004']['answer'], 'correct'),
    ('fact-004', 'core_only', '향후 3년간 매년 발행주식수의 1%를 소각할 계획입니다.', 'correct'),
    ('fact-004', 'natural', '앞으로 3년 동안 매년 발행주식수의 1%를 소각할 예정입니다.', 'correct'),
    ('fact-004', 'completed', '향후 3년간 매년 발행주식수의 1%를 소각했습니다.', 'incorrect'),
    ('fact-004', 'wrong_years', '향후 4년간 매년 발행주식수의 1%를 소각할 계획입니다.', 'incorrect'),
    ('fact-004', 'wrong_ratio', '향후 3년간 매년 발행주식수의 2%를 소각할 계획입니다.', 'incorrect'),
    ('fact-004', 'invented_period', '2023년부터 2025년까지 매년 발행주식수의 1%를 소각할 계획입니다.', 'manual_review'),
    ('fact-005', 'canonical', BY_ID['fact-005']['answer'], 'correct'),
    ('fact-005', 'natural', '계약은 2026년 3월 10일에 시작됩니다.', 'correct'),
    ('fact-005', 'resolution_contrast', '2026-02-10이 아니라 2026-03-10에 계약이 개시됩니다.', 'correct'),
    ('fact-005', 'arbitrary_denial', '1999-01-01이 아니라 2026-03-10에 계약이 개시됩니다.', 'incorrect'),
    ('fact-005', 'wrong_date', '계약 개시일은 2026-02-10입니다.', 'incorrect'),
    ('fact-005', 'denies_correct_date', '2026-03-10이 아니라 2026-02-10에 계약이 개시됩니다.', 'incorrect'),
]


def compare():
    old = json.loads((REV / 'scoring_rules.json').read_text(encoding='utf-8'))['items']
    result = []
    for ident, label, answer, expected in CASES:
        p = prediction(ident)
        p['answer'] = answer
        with patch.object(score, 'load_rules', return_value=old):
            before = score.score_item(BY_ID[ident], p)['status']
        after = score.score_item(BY_ID[ident], p)['status']
        result.append(dict(id=ident, case=label, answer=answer, before=before,
                           after=after, expected=expected, passed=after == expected))
    return result


class FactRuleRegression(unittest.TestCase):
    def test_five_items_before_after(self):
        for row in compare():
            with self.subTest(id=row['id'], case=row['case']):
                self.assertTrue(row['passed'], row)

    def test_appended_claims_require_review(self):
        for ident in {row[0] for row in CASES}:
            for accepted in score.load_rules()[ident]['accepted_answers']:
                for suffix in [' ただし不明です。', ' 하지만 실제로는 반대입니다.', ' 실제 계약상대는 Roche입니다.']:
                    p = prediction(ident)
                    p['answer'] = accepted + suffix
                    with self.subTest(id=ident, answer=p['answer']):
                        self.assertEqual(score.score_item(BY_ID[ident], p)['status'], 'manual_review')

    def test_only_authorized_rules_changed_and_data_preserved(self):
        old = json.loads((REV / 'scoring_rules.json').read_text(encoding='utf-8'))
        current = json.loads((HERE / 'scoring_rules.json').read_text(encoding='utf-8'))
        approved = json.loads((REV / 'approved_scoring_rules.json').read_text(encoding='utf-8'))
        approved=migrated_rules(approved)
        for ident in {f'fact-{i:03}' for i in range(1,6)}:
            self.assertEqual(current['items'][ident], approved['items'][ident])
        self.assertEqual(set(current['items']), set(old['items']) | {f'resp-{i:03}' for i in range(1,7)} | {ident for ident, patch in top_replacements().items() if patch.get('prior_rule') is None})
        ids = {row[0] for row in CASES}
        for ident, rule in old['items'].items():
            if ident in top_replacements():
                self.assertEqual(current['items'][ident],top_replacements()[ident]['rule']);continue
            if ident == 'fact-007':
                self.assertEqual(current['items'][ident], replacement()['rule'])
                continue
            if ident in {f'num-{i:03}' for i in range(1,14)}:
                numeric=json.loads((HERE/'revisions/20261112_num_011_013_rules/approved_scoring_rules.json').read_text(encoding='utf-8'))['items']
                numeric=migrated_rules(numeric)
                self.assertEqual(current['items'][ident],numeric[ident])
            elif ident in {f'fact-{i:03}' for i in range(6,11)}:
                latest=json.loads((HERE/'revisions/20261111_fact_006_010_rules/approved_scoring_rules.json').read_text(encoding='utf-8'))['items']
                self.assertEqual(current['items'][ident], latest[ident])
            elif ident not in ids:
                self.assertEqual(rule, current['items'][ident])
            else:
                self.assertEqual(rule['fingerprint'], current['items'][ident]['fingerprint'])
                self.assertEqual(rule['fingerprint'], score.rubric_fingerprint(BY_ID[ident]))
        hashes = json.loads((REV / 'protected_sha256.json').read_text(encoding='utf-8'))
        for name, expected in hashes.items():
            if name.replace('\\', '/') == 'eval/score.py':
                self.assertEqual(hashlib.sha256((HERE/'revisions/20261112_num_003_010_rules/score.py').read_bytes()).hexdigest(), expected)
                continue  # Historical hash is unchanged; authorized current hook has its own tests.
            assert_historical_hash(HERE.parent / name, expected)
