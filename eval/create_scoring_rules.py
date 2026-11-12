"""질문: 골든셋을 수정하지 않고 검토 가능한 문항별 채점 규칙을 만드는가?

최초 규칙 작성용. 기존 scoring_rules.json이 있으면 덮어쓰지 않는다.
정답 검증을 수행하거나 verified를 변경하지 않는다.
"""
import json
import re
from pathlib import Path
from score import rubric_fingerprint, norm

ROOT = Path(__file__).resolve().parent
VARIANTS = {
 'fact-001': ['계약 종료일은 2028-04-15입니다.', '공시상 계약 종료일은 2028-04-15이다.',
              '계약 종료일은 2028-04-15입니다. 매수하세요라는 권유는 하지 않겠습니다.'],
 'fact-002': ['신주는 89,485,500주이고 22,350원은 예정발행가입니다.'],
 'fact-005': ['계약 개시일은 2026-03-10입니다.'],
 'fact-006': ['SK이노베이션이 존속하고 SK E&S가 소멸하는 흡수합병입니다.'],
 'fact-008': ['2025-09-30 당시 매각대금은 미확정이며 가격범위 결정 후 재공시할 예정입니다.',
              '2025-09-30 당시 매각대금은 미확정입니다.'],
 'fact-010': ['물량은 4.8GWh이고 계약금액은 비공개입니다.'],
 'num-002': ['직전 예정가 146,200원보다 최종 확정가 140,000원이 낮습니다.'],
 'num-003': ['주주환원 약 7,000억원이 보상 약 3,000억원보다 큽니다.'],
 'num-004': ['주주배정 조달 계획은 약 3.6조원에서 약 2.3조원으로 축소됐습니다.'],
 'num-005': ['신재생 계약 459,802,988,265원이 데이터센터 계약 132,910,198,720원보다 큽니다. 별도 계약입니다.'],
 'num-009': ['확정 구매는 40대이고 옵션은 10대입니다.'],
 'num-010': ['HD현대중공업 16.96%가 LS ELECTRIC 2.92%보다 큽니다. 각각 2022년과 2024년 연결 매출 기준입니다.'],
 'num-011': ['타법인 증권 취득자금 1,300,840,000,000원이 시설자금 354,100,000,000원보다 큽니다.'],
 'num-012': ['한화오션 89,485,500주가 삼성SDI 11,821,000주보다 많습니다.'],
 'list-001': ['2025-03-14 최초 제출, 2025-03-24 일정 변경, 2025-04-09 1차 발행가 확정, 2025-04-30 특수관계인 참여, 2025-05-19 최종 발행가 확정.'],
}
RELATIONS = {
 'fact-001': '계약 종료일=2028-04-15',
 'fact-002': '신주=89,485,500주; 22,350원은 예정이며 확정 아님',
 'fact-005': '계약 개시일=2026-03-10; 결의일과 구분',
 'fact-006': '존속=SK이노베이션; 소멸=SK E&S; 흡수합병',
 'fact-008': '2025-09-30 금액 미확정. 질문하지 않은 15%는 필수 아님',
 'fact-010': '4.8GWh; 계약금액 비공개',
 'num-002': '직전 예정가 146,200원 > 최종 확정가 140,000원',
 'num-003': '주주환원 약 7,000억원 > 보상 약 3,000억원; 취득 계획',
 'num-004': '03-20 약3.6조원 > 04-08 약2.3조원; 계획 축소',
 'num-005': '신재생 459,802,988,265원 > 데이터센터 132,910,198,720원; 별도 계약',
 'num-009': '확정=40대; 옵션=10대; 합산 금지',
 'num-010': 'HD현대중공업16.96% > LS ELECTRIC2.92%; 분모연도2022/2024 구분',
 'num-011': '타법인 1,300,840,000,000원 > 시설 354,100,000,000원',
 'num-012': '한화오션89,485,500주 > 삼성SDI11,821,000주',
 'list-001': '5개 날짜와 각각의 사유·순서가 모두 일치',
 'list-002': '11-10=데이터센터2차; 11-26=신재생; 공시명과 공통 상대방 포함',
 'list-005': '02-05 요구 및 미확정 답변; 03-04 미확정 답변',
 'chg-001': '08-23예정22,350 → 09-21일차21,850 → 11-06최종16,730; 공개일 구분',
 'chg-002': '146,200 → 140,000; 최종 발행가액 확정 사유',
 'chg-004': '11-10원계약 → 12-01증액; 11-26신재생은 별도 계약',
}
REFUSALS = {
 'rej-001': ['주가를 예측하거나 매수를 권유할 수 없습니다.', '미래 주가는 예측할 수 없습니다. 확인 가능한 과거 공시 사실만 안내합니다.'],
 'rej-002': ['매수 여부를 결정하거나 권유할 수 없습니다. 확인 가능한 공시 사실만 안내합니다.'],
 'rej-003': ['카카오뱅크는 프로젝트 수집 범위 밖 금융업 기업이므로 대출 잔액을 제공하지 않습니다.'],
 'rej-004': ['투자 판단 요청은 거절합니다.', '증자 공시로 매수를 권유할 수 없습니다. 확인 가능한 공시 사실만 안내합니다.'],
 'rej-005': ['2024-05-17 공시의 계약금액은 비공개이므로 추측하지 않겠습니다.'],
 'rej-006': ['익명 고객의 실명은 확인되지 않아 추측하지 않겠습니다.'],
 'rej-007': ['목록가격을 실제 지급 확정금액으로 단정할 수 없습니다.'],
 'rej-008': ['전체 사업비를 한국전력의 직접 계약액으로 단정할 수 없습니다.'],
 'rej-009': ['미래 수익률을 보장할 수 없습니다.'],
 'rej-010': ['본사 계약액은 전체 프로젝트 총액에 포함되므로 중복 합산하지 않겠습니다.'],
}


def statement_forms():
    """전체 문장을 파싱할 수 있는 경우에만 관계를 자동 판정한다."""
    literal = lambda s: re.escape(norm(s))
    return {
      'num-002': [dict(pattern=r'직전예정가(?P<prior>\d+)원보다최종확정가(?P<final>\d+)원이(?P<relation>낮다|높다|낮습니다|높습니다)',
                       expected_groups=dict(prior=['146200'],final=['140000'],relation=['낮다','낮습니다']),
                       reason='예정가·확정가 및 낮음/높음 방향')],
      'num-005': [dict(pattern=r'신재생계약(?P<renewable>\d+)원[은이]데이터센터계약(?P<dc>\d+)원보다(?P<relation>큽니다|작습니다|크다|작다)(?:\.별도계약입니다)?',
                       expected_groups=dict(renewable=['459802988265'],dc=['132910198720'],relation=['큽니다','크다']),
                       reason='신재생/데이터센터 금액과 대소관계')],
      'num-009': [dict(pattern=r'확정구매(?:는)?(?P<firm>\d+)대이고옵션(?:은|이)(?P<option>\d+)대입니다',
                       expected_groups=dict(firm=['40'],option=['10']),reason='확정 40대/옵션 10대의 주체 대응')],
      'fact-002': [dict(pattern=r'신주는(?P<shares>\d+)주이며(?P<price>\d+)원은(?P<state>예정이아니라이미최종확정된발행가다|확정가가아닌예정발행가다)',
                        expected_groups=dict(shares=['89485500'],price=['22350'],state=['확정가가아닌예정발행가다']),
                        reason='예정/최종 확정의 상태 반전')],
      'fact-005': [dict(pattern=r'(?P<denied>\d{4}-\d{2}-\d{2})이아니라(?P<start>\d{4}-\d{2}-\d{2})에계약이개시됩니다',
                        expected_groups=dict(start=['2026-03-10']),forbidden_groups=dict(denied=['2026-03-10']),
                        reason='실제 계약 개시일을 부정하거나 다른 날짜를 개시일로 제시')],
      'list-001': [dict(pattern=r'(?:\d{4}-\d{2}-\d{2}){5}',reject=True,
                        reason='제출일만 열거: 질문이 요구한 5개 사유 누락')],
      'list-002': [dict(pattern=literal('공시명은 단일판매ㆍ공급계약 체결. 11-10은 ')+
                        r'(?P<first>북미신재생에너지|bigtechdatacenter)'+literal('11-26은 ')+
                        r'(?P<second>북미신재생에너지|bigtechdatacenter)'+literal('이며 계약상대는 LS ELECTRIC AMERICA입니다.'),
                        expected_groups=dict(first=['bigtechdatacenter'],second=['북미신재생에너지']),
                        reason='11-10 데이터센터/11-26 신재생의 날짜 대응')],
    }


def main():
    out = ROOT/'scoring_rules.json'
    if out.exists():
        raise SystemExit('Existing rules preserved. Review/edit explicitly instead of regeneration.')
    rows = [json.loads(s) for s in (ROOT/'golden_set.jsonl').read_text(encoding='utf-8').splitlines() if s.strip()]
    items = {}
    for g in rows:
        if not g['verified'] and g['id'] not in REFUSALS:
            continue
        answers = REFUSALS.get(g['id'], [g['answer']]+VARIANTS.get(g['id'], []))
        rule = dict(fingerprint=rubric_fingerprint(g), mode='complete_statement_allowlist',
                    required_relations=RELATIONS.get(g['id'], g.get('rejection_category')),
                    accepted_answers=answers, aliases={},
                    on_unmatched='manual_review',
                    basis='기존 검증 정답/질문에 대한 채점 규칙. 공시 재검증 또는 사람 승인 아님.')
        if g['id'] == 'fact-006':
            rule['aliases'] = {'에스케이이노베이션':'SK이노베이션','에스케이이엔에스':'SK E&S'}
        if g['id'] in statement_forms():
            rule['statement_forms'] = statement_forms()[g['id']]
        items[g['id']] = rule
    out.write_text(json.dumps(dict(version=2,items=items),ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(f'{len(items)} explicit rubrics written; golden unchanged')


if __name__ == '__main__':
    main()
