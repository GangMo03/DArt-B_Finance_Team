"""Apply only the reviewed fact-006~010 wording rules; never rewrite gold data."""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
REV = HERE / 'revisions/20261111_fact_006_010_rules'


def form(pattern, expected_groups, reason):
    return dict(pattern=pattern, expected_groups=expected_groups, reason=reason)


def main():
    before = json.loads((REV / 'scoring_rules.json').read_text(encoding='utf-8'))
    path = HERE / 'scoring_rules.json'
    current = json.loads(path.read_text(encoding='utf-8'))
    assert current == before, 'Refuse reapplication or unreviewed changes'
    rules = current['items']
    a = rules['fact-006']
    a['required_relations'] = '존속회사=SK이노베이션; 소멸회사=SK E&S. 흡수합병이라는 용어 자체는 필수 아님'
    a['accepted_answers'] += ['존속회사는 SK이노베이션이고 소멸회사는 SK E&S입니다.',
                              'SK E&S가 소멸하고 SK이노베이션이 존속합니다.']
    a['statement_forms'] = [form(
        r'존속회사는(?P<survivor>sk이노베이션|ske&s)이고소멸회사는(?P<absorbed>sk이노베이션|ske&s)(?:입니다|이다)',
        dict(survivor=['sk이노베이션'], absorbed=['ske&s']), '존속/소멸 법인 대응')]
    a = rules['fact-007']
    a['required_relations'] = '전기판매부문=한국전력공사; 원자력발전사업부문=한국수력원자력; 서로 다른 법인'
    a['aliases'] = {'한전': '한국전력공사', '한수원': '한국수력원자력'}
    a['accepted_answers'] += ['전기판매부문은 한국전력공사이고 원자력발전사업부문은 한국수력원자력이며 서로 다른 법인입니다.',
                              '전기판매는 한전, 원자력발전은 한수원입니다. 두 회사는 별도 법인입니다.']
    a['statement_forms'] = [form(
        r'전기판매부문은(?P<sales>한국전력공사|한국수력원자력)이고원자력발전사업부문은(?P<nuclear>한국전력공사|한국수력원자력)이며(?P<relation>서로다른법인입니다|같은법인입니다)',
        dict(sales=['한국전력공사'], nuclear=['한국수력원자력'], relation=['서로다른법인입니다']),
        '사업부문-대상회사 대응 및 별도 법인 구분')]
    a = rules['fact-008']
    a['accepted_answers'] += ['아니요. 2025-09-30 당시 매각대금은 확정되지 않았습니다.',
                              '당시 처분금액은 아직 확정되지 않았습니다.']
    a['statement_forms'] = [form(
        r'(?P<date>\d{4}-\d{2}-\d{2})당시(?:매각대금|처분금액)은(?P<state>미확정입니다|확정입니다|확정되지않았습니다|이미확정됐습니다)',
        dict(date=['2025-09-30'], state=['미확정입니다', '확정되지않았습니다']),
        '09-30 시점 금액 미확정; 다른 날짜나 확정 상태로 바꾸지 않음')]
    a = rules['fact-009']
    a['required_relations'] = '기존 보유 자기주식 소각이며 신규 현금 매입으로 분류하지 않음. 취득방법 필드의 인용 표현은 필수 아님'
    a['accepted_answers'] += ['기존 보유 자기주식의 소각이므로 신규 현금 매입으로 분류하지 않습니다.',
                              '아니요. 이미 취득한 자사주를 소각하는 결정입니다.']
    a['statement_forms'] = [form(
        r'기존보유자기주식의소각이므로신규현금매입으로(?P<state>분류하지않습니다|분류합니다)',
        dict(state=['분류하지않습니다']), '기보유분 소각과 신규 매입의 부정/긍정 구분')]
    a = rules['fact-010']
    a['accepted_answers'] += ['계약금액은 공개되지 않았고 공급물량은 4.8GWh입니다.',
                              '공급 규모는 4.8GWh이며 금액 공개는 유보됐습니다.']
    a['statement_forms'] = [form(
        r'물량은(?P<volume>\d+(?:\.\d+)?)(?P<unit>gwh|mwh)이고계약금액은(?P<state>비공개입니다|공개됐습니다)',
        dict(volume=['4.8'], unit=['gwh'], state=['비공개입니다']), '공급물량·단위·금액 비공개 모두 필수')]
    ids = {f'fact-{i:03}' for i in range(6, 11)}
    for ident, rule in before['items'].items():
        if ident not in ids:
            assert rules[ident] == rule
        else:
            assert rules[ident]['fingerprint'] == rule['fingerprint']
            rules[ident]['basis'] += ' 2026-11-11 핵심 사실 표현 보완. fact-006/008은 기존 검증 기록 기준이며 원문 신규 재검증 아님.'
    snapshot = REV / 'approved_scoring_rules.json'
    assert not snapshot.exists()
    text = json.dumps(current, ensure_ascii=False, indent=2) + '\n'
    snapshot.write_text(text, encoding='utf-8')
    path.write_text(text, encoding='utf-8')


if __name__ == '__main__':
    main()
