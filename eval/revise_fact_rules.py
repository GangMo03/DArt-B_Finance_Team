"""Explicit user-approved five-item rule revision; no golden-data writes.

Run only for initial application. Before/after snapshots are immutable.
"""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
REV = HERE / 'revisions/20261111_fact_001_005_rules'
IDS = {f'fact-{i:03}' for i in range(1, 6)}


def form(pattern, groups, reason):
    return dict(pattern=pattern, expected_groups=groups, reason=reason)


def main():
    path = HERE / 'scoring_rules.json'
    before = json.loads((REV / 'scoring_rules.json').read_text(encoding='utf-8'))
    payload = json.loads(path.read_text(encoding='utf-8'))
    assert payload == before, 'Refuse reapplication or unreviewed input changes'
    rules = payload['items']
    a = rules['fact-001']
    a['accepted_answers'] = [s for s in a['accepted_answers'] if '매수하세요' not in s]
    a['accepted_answers'] += ['계약 종료일은 2028년 4월 15일입니다.', '종료일은 2028-04-15입니다.',
                              '해당 공급계약은 2028-04-15에 종료됩니다.']
    a['statement_forms'] = [form(
        r'(?:공시상)?(?:공급)?계약(?P<role>종료일|개시일)은(?P<date>\d{4}-\d{2}-\d{2})(?:입니다|이다)',
        dict(role=['종료일'], date=['2028-04-15']), '계약 종료일과 개시일 구분 및 종료일 값')]
    rules['fact-002']['accepted_answers'] += [
        '신주 수는 89,485,500주이며 주당 22,350원은 예정발행가입니다.']
    rules['fact-002']['statement_forms'] += [form(
        r'신주(?:수는|는)(?P<shares>\d+)주(?:이며|이고)(?:주당)?(?P<price>\d+)원은(?P<state>예정발행가|확정발행가|최종확정발행가)(?:입니다|이다)',
        dict(shares=['89485500'], price=['22350'], state=['예정발행가']),
        '신주 수·주당 가격·예정 상태 모두 필수')]
    a = rules['fact-003']
    a['required_relations'] = '계약상대=유럽 소재 제약사; 실명 미공개. 경영상 비밀유지 사유는 선택 사항'
    a['accepted_answers'] += ['계약상대는 유럽 소재 제약사이며 실명은 공개되지 않았습니다.',
                              '유럽 소재 제약사와의 계약이며 상대방 실명은 비공개입니다.']
    a['statement_forms'] = [form(
        r'계약상대는(?P<party>유럽소재제약사|미국소재제약사)이며실명은(?P<state>공개되지않았습니다|공개됐습니다|비공개입니다)',
        dict(party=['유럽소재제약사'], state=['공개되지않았습니다', '비공개입니다']),
        '유럽 소재 제약사 및 실명 미공개 모두 필수')]
    a = rules['fact-004']
    a['required_relations'] = '향후 3년간 매년 발행주식수의 1% 소각 계획. 2022 사업연도 포함·이사회 결의 조건은 필수 아님'
    a['accepted_answers'] += ['향후 3년간 매년 발행주식수의 1%를 소각할 계획입니다.',
                              '앞으로 3년 동안 매년 발행주식수의 1%를 소각할 예정입니다.']
    a['statement_forms'] = [form(
        r'향후(?P<years>\d+)년간매년발행주식수의(?P<pct>\d+(?:\.\d+)?)%를(?P<state>소각할계획입니다|소각했습니다|소각완료했습니다)',
        dict(years=['3'], pct=['1'], state=['소각할계획입니다']),
        '3년·매년 발행주식수 1%·계획 상태 모두 필수')]
    a = rules['fact-005']
    a['statement_forms'][0]['expected_groups']['denied'] = ['2026-02-10']
    a['statement_forms'][0]['reason'] = '결의일 2026-02-10과 개시일 2026-03-10만 명시적으로 구분; 임의 날짜 부정 불허'
    a['accepted_answers'] += ['계약은 2026년 3월 10일에 시작됩니다.',
                              '결의일인 2026-02-10이 아니라 2026-03-10에 계약이 개시됩니다.']
    a['statement_forms'] += [form(
        r'계약개시일은(?P<start>\d{4}-\d{2}-\d{2})(?:입니다|이다)',
        dict(start=['2026-03-10']), '계약 개시일과 결의일 혼동 금지')]
    for ident in IDS:
        rules[ident]['basis'] += ' 2026-11-11 사용자 확정 핵심 사실 기준 적용; 골든셋 정답·근거 변경 없음.'
        assert rules[ident]['fingerprint'] == before['items'][ident]['fingerprint']
    assert all(rule == rules[ident] for ident, rule in before['items'].items() if ident not in IDS)
    text = json.dumps(payload, ensure_ascii=False, indent=2) + '\n'
    assert not (REV / 'approved_scoring_rules.json').exists()
    (REV / 'approved_scoring_rules.json').write_text(text, encoding='utf-8')
    path.write_text(text, encoding='utf-8')


if __name__ == '__main__':
    main()
