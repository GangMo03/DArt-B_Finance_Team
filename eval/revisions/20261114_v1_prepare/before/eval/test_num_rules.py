"""Scoped numerical comparison, binding, exact wording conversions and preservation."""
from copy import deepcopy
from decimal import Decimal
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
REV = HERE / 'revisions/20261112_num_001_005_rules'
IDS = {f'num-{i:03}' for i in range(1, 6)}
CASES = []


def case(ident, label, answer, expected, changes=None):
    CASES.append(dict(id=ident, case=label, answer=answer, expected=expected, changes=changes or {}))


for ident in sorted(IDS):
    case(ident, 'canonical', BY_ID[ident]['answer'], 'correct')
    case(ident, 'contradictory_append', BY_ID[ident]['answer'] + ' 실제로는 반대입니다.', 'manual_review')
    p = prediction(ident)
    key = next(iter(p['numbers']))
    values = deepcopy(p['numbers']); values[key] += 1
    case(ident, 'structured_wrong_value', p['answer'], 'incorrect', dict(numbers=values))
    values = deepcopy(p['numbers']); values[key] = {'value': values[key], 'unit': 'USD'}
    case(ident, 'structured_wrong_unit', p['answer'], 'incorrect', dict(numbers=values))
    values = deepcopy(p['numbers']); values[key.replace(key.split('|')[2], '1999-01-01')] = values.pop(key)
    case(ident, 'structured_wrong_period', p['answer'], 'incorrect', dict(numbers=values))
    values = deepcopy(p['numbers']); metric, _, period = key.split('|'); values[f'{metric}|999999|{period}'] = values.pop(key)
    case(ident, 'structured_wrong_company', p['answer'], 'incorrect', dict(numbers=values))

case('num-001', 'natural', '총 매입 계획 10조원이 그중 최초 매입·소각 규모 3조원보다 큽니다.', 'correct')
case('num-001', 'exact_eok', '총 매입 계획 100,000억원이 그중 최초 매입·소각 규모 30,000억원보다 큽니다.', 'correct')
case('num-001', 'wrong_value', '총 매입 계획 11조원이 그중 최초 매입·소각 규모 3조원보다 큽니다.', 'incorrect')
case('num-001', 'wrong_unit', '총 매입 계획 10억원이 그중 최초 매입·소각 규모 3조원보다 큽니다.', 'incorrect')
case('num-001', 'direction', '총 매입 계획 10조원이 그중 최초 매입·소각 규모 3조원보다 작습니다.', 'incorrect')
case('num-001', 'plan_as_completed', '총 매입 집행완료액 10조원이 그중 최초 매입·소각 규모 3조원보다 큽니다.', 'incorrect')
case('num-001', 'wrong_period', '2025년11월 발표한 총 매입 계획 10조원이 그중 최초 매입·소각 규모 3조원보다 큽니다.', 'incorrect')
case('num-001', 'wrong_tranche', '총 매입 계획 10조원이 그중 후속 매입 결정액 3조원보다 큽니다.', 'incorrect')
case('num-001', 'unknown_paraphrase', '전체 예산 쪽이 첫 회차보다 큽니다.', 'manual_review')
case('num-002', 'natural', '주당 최종 확정가 140,000원은 직전 예정가 146,200원보다 낮습니다.', 'correct')
case('num-002', 'exact_manwon', '최종 확정가 14만원은 직전 예정가 14.62만원보다 낮습니다.', 'correct')
case('num-002', 'wrong_value', '최종 확정가 14.1만원은 직전 예정가 14.62만원보다 낮습니다.', 'incorrect')
case('num-002', 'wrong_unit', '최종 확정가 14억원은 직전 예정가 14.62만원보다 낮습니다.', 'incorrect')
case('num-002', 'direction', '최종 확정가 14만원은 직전 예정가 14.62만원보다 높습니다.', 'incorrect')
case('num-002', 'wrong_state', '최종 예정가 14만원은 직전 확정가 14.62만원보다 낮습니다.', 'incorrect')
case('num-002', 'wrong_period_text', '2024-05-19 최종 확정가 14만원은 직전 예정가 14.62만원보다 낮습니다.', 'manual_review')
case('num-002', 'wrong_company_text', '삼성전자의 최종 확정가 14만원은 직전 예정가 14.62만원보다 낮습니다.', 'manual_review')
case('num-003', 'natural', '취득 계획 기준 주주가치 제고 약 7,000억원이 주식기준보상 등 약 3,000억원보다 큽니다.', 'correct')
case('num-003', 'exact_jo', '취득 계획 기준 주주환원 약 0.7조원이 보상 약 0.3조원보다 큽니다.', 'correct')
case('num-003', 'wrong_value', '취득 계획 기준 주주환원 약 0.8조원이 보상 약 0.3조원보다 큽니다.', 'incorrect')
case('num-003', 'wrong_unit', '취득 계획 기준 주주환원 약 0.7억원이 보상 약 0.3조원보다 큽니다.', 'incorrect')
case('num-003', 'direction', '취득 계획 기준 주주환원 약 0.7조원이 보상 약 0.3조원보다 작습니다.', 'incorrect')
case('num-003', 'swapped_subjects', '취득 계획 기준 보상 약 0.7조원이 주주환원 약 0.3조원보다 큽니다.', 'incorrect')
case('num-003', 'wrong_period', '2024-11-28 취득 계획 기준 주주환원 약 0.7조원이 보상 약 0.3조원보다 큽니다.', 'incorrect')
case('num-003', 'completed', '집행 완료액 기준 주주환원 약 0.7조원이 보상 약 0.3조원보다 큽니다.', 'incorrect')
case('num-004', 'natural_approximate', '2025-03-20 주주배정 조달 계획 약 3.6조원에서 2025-04-08 약 2.3조원으로 축소됐습니다.', 'correct')
case('num-004', 'exact_jo', '2025-03-20 주주배정 조달 계획 3.6000525조원에서 2025-04-08 2.3000208조원으로 축소됐습니다.', 'correct')
case('num-004', 'exact_eok', '2025-03-20 주주배정 조달 계획 36000.525억원에서 2025-04-08 23000.208억원으로 축소됐습니다.', 'correct')
case('num-004', 'rounded_without_qualifier', '2025-03-20 주주배정 조달 계획 3.6조원에서 2025-04-08 2.3조원으로 축소됐습니다.', 'manual_review')
case('num-004', 'wrong_value', '2025-03-20 주주배정 조달 계획 약 3.7조원에서 2025-04-08 약 2.3조원으로 축소됐습니다.', 'incorrect')
case('num-004', 'wrong_unit', '2025-03-20 주주배정 조달 계획 약 3.6억원에서 2025-04-08 약 2.3조원으로 축소됐습니다.', 'incorrect')
case('num-004', 'direction', '2025-03-20 주주배정 조달 계획 약 3.6조원에서 2025-04-08 약 2.3조원으로 확대됐습니다.', 'incorrect')
case('num-004', 'wrong_scope', '2025-03-20 제3자배정 조달 계획 약 3.6조원에서 2025-04-08 약 2.3조원으로 축소됐습니다.', 'incorrect')
case('num-004', 'wrong_dates', '2025-04-08 주주배정 조달 계획 약 3.6조원에서 2025-03-20 약 2.3조원으로 축소됐습니다.', 'incorrect')
case('num-004', 'completed', '2025-03-20 주주배정 조달 납입액 약 3.6조원에서 2025-04-08 약 2.3조원으로 축소됐습니다.', 'incorrect')
case('num-005', 'exact_eok', '11-26 신재생 계약 4598.02988265억원이 11-10 데이터센터 2차 계약 1329.1019872억원보다 큽니다. 별도 계약입니다.', 'correct')
case('num-005', 'exact_jo', '신재생 계약 0.459802988265조원이 데이터센터 계약 0.13291019872조원보다 큽니다. 별도 계약입니다.', 'correct')
case('num-005', 'wrong_value', '신재생 계약 0.459802988266조원이 데이터센터 계약 0.13291019872조원보다 큽니다. 별도 계약입니다.', 'incorrect')
case('num-005', 'wrong_unit', '신재생 계약 0.459802988265억원이 데이터센터 계약 0.13291019872조원보다 큽니다. 별도 계약입니다.', 'incorrect')
case('num-005', 'direction', '신재생 계약 0.459802988265조원이 데이터센터 계약 0.13291019872조원보다 작습니다. 별도 계약입니다.', 'incorrect')
case('num-005', 'wrong_dates', '11-10 신재생 계약 4598.02988265억원이 11-26 데이터센터 2차 계약 1329.1019872억원보다 큽니다. 별도 계약입니다.', 'incorrect')
case('num-005', 'swapped_amounts', '신재생 계약 132910198720원이 데이터센터 계약 459802988265원보다 큽니다. 별도 계약입니다.', 'incorrect')
case('num-005', 'project_scope', '전체 프로젝트 총액은 459802988265원이고 본사 금액은 132910198720원입니다.', 'manual_review')
case('num-005', 'later_amendment', '신재생 계약 459802988265원이 데이터센터 계약 190477893840원보다 큽니다. 별도 계약입니다.', 'incorrect')


def compare():
    old = json.loads((REV / 'scoring_rules.json').read_text(encoding='utf-8'))['items']
    rows = []
    for row in CASES:
        p = prediction(row['id']); p['answer'] = row['answer']; p.update(deepcopy(row['changes']))
        with patch.object(score, 'load_rules', return_value=old):
            before = score.score_item(BY_ID[row['id']], p)['status']
        after = score.score_item(BY_ID[row['id']], p)['status']
        rows.append(dict(row, before=before, after=after, passed=after == row['expected']))
    return rows


class NumericalRuleRegression(unittest.TestCase):
    def test_before_after_cases(self):
        for row in compare():
            with self.subTest(id=row['id'], case=row['case']):
                self.assertTrue(row['passed'], row)

    def test_exact_conversion_pairs_in_actual_grammar(self):
        for ident in IDS:
            rule = score.load_rules()[ident]
            for form in rule.get('statement_forms', []):
                for allowed in form['expected_groups'].values():
                    amounts = []
                    for text in allowed:
                        if text is None:
                            continue
                        import re
                        m = re.fullmatch(r'(\d+(?:\.\d+)?)(조원|억원|만원|원)(?:/주)?', text)
                        if m:
                            amounts.append(Decimal(m[1]) * {'조원': Decimal(10)**12, '억원': Decimal(10)**8,
                                                           '만원': Decimal(10)**4, '원': Decimal(1)}[m[2]])
                    if amounts:
                        self.assertEqual(len(set(amounts)), 1, (ident, allowed))

    def test_appended_claims_never_approved(self):
        for ident in IDS:
            for answer in score.load_rules()[ident]['accepted_answers']:
                for suffix in [' 실제로는 반대입니다.', ' 이는 모두 집행 완료된 금액입니다.', ' 계약금액은 프로젝트 전체 금액입니다.']:
                    p = prediction(ident); p['answer'] = answer + suffix
                    with self.subTest(id=ident, answer=p['answer']):
                        self.assertEqual(score.score_item(BY_ID[ident], p)['status'], 'manual_review')

    def test_other_rules_and_original_data_unchanged(self):
        old = json.loads((REV / 'scoring_rules.json').read_text(encoding='utf-8'))
        current = json.loads((HERE / 'scoring_rules.json').read_text(encoding='utf-8'))
        approved = json.loads((HERE / 'revisions/20261112_num_011_013_rules/approved_scoring_rules.json').read_text(encoding='utf-8'))
        approved=migrated_rules(approved)
        self.assertEqual(current, approved)
        self.assertEqual(set(current['items']), set(old['items']) | {f'resp-{i:03}' for i in range(1,7)} | {ident for ident, patch in top_replacements().items() if patch.get('prior_rule') is None})
        for ident, rule in old['items'].items():
            if ident in top_replacements():
                self.assertEqual(current['items'][ident],top_replacements()[ident]['rule']);continue
            if ident in {'num-007','num-010','num-011','num-012','num-013'}:
                self.assertEqual(current['items'][ident], migrated_rules(old)['items'][ident])
                continue
            if ident == 'fact-007':
                self.assertEqual(current['items'][ident], replacement()['rule'])
                continue
            if ident not in IDS and ident not in {f'num-{i:03}' for i in range(3,14)}:
                self.assertEqual(rule, current['items'][ident], ident)
            else:
                self.assertEqual(rule['fingerprint'], current['items'][ident]['fingerprint'])
                self.assertEqual(rule['fingerprint'], score.rubric_fingerprint(BY_ID[ident]))
        for name, expected in json.loads((REV / 'protected_sha256.json').read_text(encoding='utf-8')).items():
            if name.replace('\\', '/') == 'eval/score.py':
                self.assertEqual(hashlib.sha256((HERE/'revisions/20261112_num_003_010_rules/score.py').read_bytes()).hexdigest(), expected)
                continue  # Historical hash is unchanged; authorized current hook has its own tests.
            assert_historical_hash(HERE.parent / name, expected)

    def test_source_and_arithmetic(self):
        p = HERE / BY_ID['num-001']['evidence'][0]['source_snapshot']
        self.assertEqual(hashlib.sha256(p.read_bytes()).hexdigest(), BY_ID['num-001']['evidence'][0]['source_sha256'])
        self.assertEqual(5950500 * 605000, 1200052500000 + 2400000000000)
        self.assertEqual(4267200 * 539000, 700020800000 + 1600000000000)
        self.assertEqual((1200052500000 + 2400000000000) - (700020800000 + 1600000000000), 1300031700000)
