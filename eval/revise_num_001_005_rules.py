"""Apply five scoped comparison rules using the unchanged v2.1 evaluator.

Money captures bind value and unit together. Only explicitly enumerated exact
conversions are accepted; structured numbers keep their existing gold contract.
"""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
REV = HERE / 'revisions/20261112_num_001_005_rules'
MONEY = r'\d+(?:\.\d+)?(?:조원|억원|만원|원)(?:/주)?'


def form(pattern, expected_groups, reason):
    return dict(pattern=pattern, expected_groups=expected_groups, reason=reason)


def main():
    path = HERE / 'scoring_rules.json'
    before = json.loads((REV / 'scoring_rules.json').read_text(encoding='utf-8'))
    current = json.loads(path.read_text(encoding='utf-8'))
    assert current == before, 'Refuse reapplication or unreviewed changes'
    rules = current['items']
    a = rules['num-001']
    a['required_relations'] = '2024-11 총 매입 계획 10조원 > 그중 최초 매입 후 2025-02 소각 규모 3조원. 전체 계획과 일부 이행을 구분; 별도 후속 약3조원 결정과 혼동 금지'
    a['accepted_answers'] += [
        '총 매입 계획 10조원이 그중 최초 매입·소각 규모 3조원보다 큽니다.',
        '총 매입 계획 100,000억원이 그중 최초 매입·소각 규모 30,000억원보다 큽니다.']
    a['statement_forms'] = [form(
        rf'(?:(?P<period>\d{{4}}년\d{{1,2}}월)발표한)?총매입(?P<state>계획|집행완료액)(?P<total>{MONEY})[은이]그중(?P<part>최초매입·소각규모|후속매입결정액)(?P<initial>{MONEY})보다(?P<relation>큽니다|작습니다|크다|작다)',
        dict(period=['2024년11월', None], state=['계획'],
             total=['10조원', '100000억원', '10000000000000원'], part=['최초매입·소각규모'],
             initial=['3조원', '30000억원', '3000000000000원'], relation=['큽니다', '크다']),
        '총 계획/최초 이행의 상태·시점·금액 단위와 비교 방향')]
    a = rules['num-002']
    a['accepted_answers'] += ['최종 확정가 14만원은 직전 예정가 14.62만원보다 낮습니다.',
                              '주당 최종 확정가 140,000원은 직전 예정가 146,200원보다 낮습니다.']
    a['statement_forms'] += [form(
        rf'(?:주당)?최종(?P<final_state>확정가|예정가)(?P<final>{MONEY})은직전(?P<prior_state>예정가|확정가)(?P<prior>{MONEY})보다(?P<relation>낮습니다|높습니다|낮다|높다)',
        dict(final_state=['확정가'], final=['140000원', '14만원', '140000원/주', '14만원/주'],
             prior_state=['예정가'], prior=['146200원', '14.62만원', '146200원/주', '14.62만원/주'],
             relation=['낮습니다', '낮다']), '주당 예정가/확정가 상태·금액 및 비교 방향')]
    a = rules['num-003']
    a['accepted_answers'] += ['취득 계획 기준 주주환원 약 0.7조원이 보상 약 0.3조원보다 큽니다.',
                              '취득 계획 기준 주주가치 제고 약 7,000억원이 주식기준보상 등 약 3,000억원보다 큽니다.']
    a['statement_forms'] = [form(
        rf'(?:(?P<period>\d{{4}}-\d{{2}}-\d{{2}}))?(?P<state>취득계획|집행완료액)기준(?P<lhs>주주환원|주주가치제고|보상|주식기준보상등)약(?P<shareholder>{MONEY})[이은](?P<rhs>보상|주식기준보상등|주주환원|주주가치제고)약(?P<compensation>{MONEY})보다(?P<relation>큽니다|작습니다|크다|작다)',
        dict(period=['2024-11-27', None], state=['취득계획'], lhs=['주주환원', '주주가치제고'],
             shareholder=['7000억원', '0.7조원', '700000000000원'], rhs=['보상', '주식기준보상등'],
             compensation=['3000억원', '0.3조원', '300000000000원'], relation=['큽니다', '크다']),
        '2024-11-27 취득 계획의 목적별 약 금액과 주체·방향; 완료액 아님')]
    a = rules['num-004']
    a['accepted_answers'] += [
        '2025-03-20 주주배정 조달 계획 약 3.6조원에서 2025-04-08 약 2.3조원으로 축소됐습니다.',
        '2025-03-20 주주배정 조달 계획 3.6000525조원에서 2025-04-08 2.3000208조원으로 축소됐습니다.']
    def rights_form(approx):
        mark = '약' if approx else ''
        amount = MONEY if approx else r'(?:\d+\.\d{7}조원|\d+\.\d{3}억원|\d{13}원)'
        return form(
            rf'(?P<prior_date>\d{{4}}-\d{{2}}-\d{{2}})(?P<scope>주주배정|제3자배정)조달(?P<state>계획|납입액){mark}(?P<prior>{amount})에서(?P<after_date>\d{{4}}-\d{{2}}-\d{{2}}){mark}(?P<after>{amount})으로(?P<relation>축소됐습니다|확대됐습니다)',
            dict(prior_date=['2025-03-20'], scope=['주주배정'], state=['계획'],
                 prior=['3.6조원', '36000억원'] if approx else ['3600052500000원', '36000.525억원', '3.6000525조원'],
                 after_date=['2025-04-08'],
                 after=['2.3조원', '23000억원'] if approx else ['2300020800000원', '23000.208억원', '2.3000208조원'],
                 relation=['축소됐습니다']),
            '주주배정 예정가 기준 계획 축소; 날짜·범위·계획 상태 구분, 약 표기와 정확액 분리')
    a['statement_forms'] = [rights_form(True), rights_form(False)]
    a = rules['num-005']
    a['accepted_answers'] += [
        '11-26 신재생 계약 4598.02988265억원이 11-10 데이터센터 2차 계약 1329.1019872억원보다 큽니다. 별도 계약입니다.',
        '신재생 계약 0.459802988265조원이 데이터센터 계약 0.13291019872조원보다 큽니다. 별도 계약입니다.']
    a['statement_forms'] += [form(
        rf'(?:(?P<renewable_date>(?:2025-)?\d{{2}}-\d{{2}}))?신재생계약(?P<renewable>{MONEY})[이은](?:(?P<dc_date>(?:2025-)?\d{{2}}-\d{{2}}))?데이터센터(?:2차)?계약(?P<dc>{MONEY})보다(?P<relation>큽니다|작습니다|크다|작다)\.별도계약입니다',
        dict(renewable_date=['11-26', '2025-11-26', None],
             renewable=['459802988265원', '4598.02988265억원', '0.459802988265조원'],
             dc_date=['11-10', '2025-11-10', None],
             dc=['132910198720원', '1329.1019872억원', '0.13291019872조원'], relation=['큽니다', '크다']),
        '11-26 신재생과 11-10 데이터센터 별도 계약의 정확 금액·날짜·방향')]
    ids = {f'num-{i:03}' for i in range(1, 6)}
    for ident, rule in before['items'].items():
        if ident not in ids:
            assert rules[ident] == rule, ident
        else:
            assert rules[ident]['fingerprint'] == rule['fingerprint']
            rules[ident]['basis'] += ' 2026-11-12 비교 주체·상태·시점 및 열거한 정확 단위환산 표현 보완. 구조화 수치의 기존 단위 계약 유지.'
    snapshot = REV / 'approved_scoring_rules.json'
    assert not snapshot.exists()
    text = json.dumps(current, ensure_ascii=False, indent=2) + '\n'
    snapshot.write_text(text, encoding='utf-8')
    path.write_text(text, encoding='utf-8')


if __name__ == '__main__':
    main()
