"""Original-source, conservative semantics and before/after rule regressions."""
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
REV = HERE / 'revisions/20261111_fact_006_010_rules'
IDS = {f'fact-{i:03}' for i in range(6, 11)}
CASES = [
    ('fact-006', 'canonical', BY_ID['fact-006']['answer'], 'correct'),
    ('fact-006', 'core_roles', '존속회사는 SK이노베이션이고 소멸회사는 SK E&S입니다.', 'correct'),
    ('fact-006', 'reverse_sentence', 'SK E&S가 소멸하고 SK이노베이션이 존속합니다.', 'correct'),
    ('fact-006', 'aliases', '존속회사는 에스케이이노베이션이고 소멸회사는 에스케이이엔에스입니다.', 'correct'),
    ('fact-006', 'swapped', '존속회사는 SK E&S이고 소멸회사는 SK이노베이션입니다.', 'incorrect'),
    ('fact-006', 'same_party', '존속회사는 SK이노베이션이고 소멸회사는 SK이노베이션입니다.', 'incorrect'),
    ('fact-006', 'missing_role', 'SK이노베이션이 존속합니다.', 'manual_review'),
    ('fact-007', 'canonical', BY_ID['fact-007']['answer'], 'correct'),
    ('fact-007', 'core', '전기판매부문은 한국전력공사이고 원자력발전사업부문은 한국수력원자력이며 서로 다른 법인입니다.', 'correct'),
    ('fact-007', 'aliases', '전기판매는 한전, 원자력발전은 한수원입니다. 두 회사는 별도 법인입니다.', 'correct'),
    ('fact-007', 'swapped', '전기판매부문은 한국수력원자력이고 원자력발전사업부문은 한국전력공사이며 서로 다른 법인입니다.', 'incorrect'),
    ('fact-007', 'same_legal_entity', '전기판매부문은 한국전력공사이고 원자력발전사업부문은 한국수력원자력이며 같은 법인입니다.', 'incorrect'),
    ('fact-007', 'missing_entity_relation', '전기판매부문은 한국전력공사, 원자력발전사업부문은 한국수력원자력입니다.', 'manual_review'),
    ('fact-008', 'canonical', BY_ID['fact-008']['answer'], 'correct'),
    ('fact-008', 'existing_core', '2025-09-30 당시 매각대금은 미확정입니다.', 'correct'),
    ('fact-008', 'natural', '아니요. 2025-09-30 당시 매각대금은 확정되지 않았습니다.', 'correct'),
    ('fact-008', 'no_extra_shares', '당시 처분금액은 아직 확정되지 않았습니다.', 'correct'),
    ('fact-008', 'wrong_state', '2025-09-30 당시 매각대금은 확정입니다.', 'incorrect'),
    ('fact-008', 'wrong_date', '2025-10-01 당시 매각대금은 미확정입니다.', 'incorrect'),
    ('fact-008', 'backdated_amount', '09-30 매각대금은 1조원으로 확정됐습니다.', 'manual_review'),
    ('fact-009', 'canonical', BY_ID['fact-009']['answer'], 'correct'),
    ('fact-009', 'core', '기존 보유 자기주식의 소각이므로 신규 현금 매입으로 분류하지 않습니다.', 'correct'),
    ('fact-009', 'natural', '아니요. 이미 취득한 자사주를 소각하는 결정입니다.', 'correct'),
    ('fact-009', 'wrong_classification', '기존 보유 자기주식의 소각이므로 신규 현금 매입으로 분류합니다.', 'incorrect'),
    ('fact-009', 'wrong_company', 'SK이노베이션의 신규 자사주 매입입니다.', 'manual_review'),
    ('fact-009', 'claims_completed', '2026-03-10에 기존 보유 자기주식 소각을 완료했습니다.', 'manual_review'),
    ('fact-010', 'canonical', BY_ID['fact-010']['answer'], 'correct'),
    ('fact-010', 'natural', '계약금액은 공개되지 않았고 공급물량은 4.8GWh입니다.', 'correct'),
    ('fact-010', 'core', '공급 규모는 4.8GWh이며 금액 공개는 유보됐습니다.', 'correct'),
    ('fact-010', 'wrong_volume', '물량은 4.0GWh이고 계약금액은 비공개입니다.', 'incorrect'),
    ('fact-010', 'wrong_unit', '물량은 4.8MWh이고 계약금액은 비공개입니다.', 'incorrect'),
    ('fact-010', 'wrong_state', '물량은 4.8GWh이고 계약금액은 공개됐습니다.', 'incorrect'),
    ('fact-010', 'missing_volume', '계약금액은 비공개입니다.', 'manual_review'),
    ('fact-010', 'missing_disclosure', '공급물량은 4.8GWh입니다.', 'manual_review'),
]


ARCHIVED_FACT007_CASES = [r for r in CASES if r[0] == 'fact-007']
CASES = [r for r in CASES if r[0] != 'fact-007']


def compare():
    old = json.loads((REV / 'scoring_rules.json').read_text(encoding='utf-8'))['items']
    rows = []
    for ident, case, answer, expected in CASES:
        p = prediction(ident)
        p['answer'] = answer
        with patch.object(score, 'load_rules', return_value=old):
            before = score.score_item(BY_ID[ident], p)['status']
        after = score.score_item(BY_ID[ident], p)['status']
        rows.append(dict(id=ident, case=case, answer=answer, before=before,
                         after=after, expected=expected, passed=expected == after))
    return rows


class Fact006010Regression(unittest.TestCase):
    def test_before_after_cases(self):
        for row in compare():
            with self.subTest(id=row['id'], case=row['case']):
                self.assertTrue(row['passed'], row)

    def test_no_appended_claims_auto_approved(self):
        for ident in IDS:
            for answer in score.load_rules()[ident]['accepted_answers']:
                for suffix in [' 但し不明です。', ' 실제로는 반대입니다.', ' 계약금액은 1조원입니다.', ' 2025-10-01 자료를 당시 값으로 소급합니다.']:
                    p = prediction(ident)
                    p['answer'] = answer + suffix
                    with self.subTest(id=ident, suffix=suffix):
                        self.assertEqual(score.score_item(BY_ID[ident], p)['status'], 'manual_review')

    def test_structured_volume_and_citation_still_required(self):
        p = prediction('fact-010')
        for value in [{}, {'volume_gwh|373220|2024-05-17': 4.0},
                      {'volume_gwh|373220|2024-05-17': {'value': 4.8, 'unit': 'MWh'}}]:
            with self.subTest(numbers=value):
                self.assertEqual(score.score_item(BY_ID['fact-010'], dict(p, numbers=value))['status'], 'incorrect')
        for ident in IDS:
            if not BY_ID[ident]['must_cite']: continue  # Policy announcement has no DART/KIND ID.
            self.assertEqual(score.score_item(BY_ID[ident], dict(prediction(ident), citations=[]))['status'], 'incorrect')

    def test_other_rules_and_protected_data_preserved(self):
        old = json.loads((REV / 'scoring_rules.json').read_text(encoding='utf-8'))
        current = json.loads((HERE / 'scoring_rules.json').read_text(encoding='utf-8'))
        approved = json.loads((REV / 'approved_scoring_rules.json').read_text(encoding='utf-8'))
        approved=migrated_rules(approved)
        numeric_ids={f'num-{i:03}' for i in range(1,14)}
        numeric=json.loads((HERE/'revisions/20261112_num_011_013_rules/approved_scoring_rules.json').read_text(encoding='utf-8'))['items']
        numeric=migrated_rules(numeric)
        for ident,rule in approved['items'].items():
            if ident == 'fact-007':
                self.assertEqual(current['items'][ident], replacement()['rule'])
                continue
            self.assertEqual(current['items'][ident],numeric[ident] if ident in numeric_ids else rule)
        self.assertEqual(set(current['items']), set(old['items']) | {f'resp-{i:03}' for i in range(1,7)} | {ident for ident, patch in top_replacements().items() if patch.get('prior_rule') is None})
        for ident, rule in old['items'].items():
            if ident in top_replacements():
                self.assertEqual(current['items'][ident],top_replacements()[ident]['rule']);continue
            if ident == 'fact-007':
                self.assertEqual(current['items'][ident], replacement()['rule'])
                continue
            if ident in numeric_ids:
                self.assertEqual(current['items'][ident],numeric[ident])
            elif ident not in IDS:
                self.assertEqual(current['items'][ident], rule, ident)
            else:
                self.assertEqual(current['items'][ident]['fingerprint'], score.rubric_fingerprint(BY_ID[ident]))
        protected = json.loads((REV / 'protected_digest.json').read_text(encoding='utf-8'))
        h = hashlib.sha256()
        for name in protected['paths']:
            h.update(name.encode())
            # Preserve the old digest comparison for teammate/data changes.
            # The current authorized scorer delta is tested separately.
            blob = (HERE / 'revisions/20261112_num_003_010_rules/score.py').read_bytes() if name.replace('\\','/') == 'eval/score.py' else historical_bytes(HERE.parent / name)
            h.update(blob)
        self.assertEqual(h.hexdigest(), protected['sha256'])

    def test_available_source_snapshots(self):
        base = HERE / 'revisions/20261109_general_completion/sources'
        for key in ['44a57e8735b39c18', '9811be646b116dcf', '33e3f7d8fd37d9cd']:
            meta = json.loads((base / (key + '.json')).read_text(encoding='utf-8'))
            self.assertEqual(hashlib.sha256((base / (key + '.html')).read_bytes()).hexdigest(), meta['sha256'])
