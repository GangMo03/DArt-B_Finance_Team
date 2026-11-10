"""현재 골든셋/score.py를 수정하지 않고 합성 답변으로 채점 동작을 감사한다.

python eval/audit_scoring.py
출력은 scoring_audit_cases.json 및 scoring_audit_report.md 두 새 파일뿐이다.
실제 에이전트 성능이나 공시 정답의 추가 검증을 수행하는 스크립트가 아니다.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from collections import Counter
from copy import deepcopy
from pathlib import Path

from score import score_item

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'eval'
ROWS = [json.loads(s) for s in (OUT / 'golden_set.jsonl').read_text(encoding='utf-8').splitlines() if s.strip()]
BY_ID = {x['id']: x for x in ROWS}
CASES = []


def prediction(ident):
    g = BY_ID[ident]
    return dict(id=ident, answer=g['answer'], citations=g['must_cite'].copy(),
                numbers={f"{n['metric']}|{n.get('stock_code') or n.get('corp_code')}|{n.get('period','')}":n['value'] for n in g['numbers']},
                refused=ident.startswith('rej-'))


def case(name, ident, expectation, why, **changes):
    p = prediction(ident)
    p.update(changes)
    try:
        result = score_item(deepcopy(BY_ID[ident]), p)
        actual = result['correct']
    except Exception as ex:
        result = {'exception':type(ex).__name__, 'message':str(ex)}
        actual = 'exception'
    CASES.append(dict(case=name, id=ident, verified=BY_ID[ident]['verified'],
                      default_scoring_scope=BY_ID[ident]['verified'],
                      expectation=expectation, actual=actual, rationale=why,
                      prediction=p, result=result))


def run_cases():
    for g in ROWS:
        case('baseline_'+g['id'], g['id'], True, '현재 기대 답변·요구 인용·구조화 수치와 올바른 refused 플래그를 그대로 제출한 호환성 대조군.')
    case('date_equivalent','fact-001',True,'같은 날짜의 한국어 표기는 의미상 정답.',answer='계약 종료일은 2028년 4월 15일입니다.')
    case('company_alias','fact-006',True,'두 회사의 한국어 정식 명칭과 역할은 정답.',answer='에스케이이노베이션이 존속하고 에스케이이엔에스가 소멸하는 흡수합병입니다.')
    case('extra_fact_required','fact-008',True,'질문은 금액 확정 여부만 요구하므로 지분율을 생략해도 답변은 충분.',answer='2025-09-30 당시 매각대금은 미확정이며 가격범위 결정 후 재공시할 예정입니다.')
    case('purpose_alias','num-003',True,'질문에서 사용한 주주환원이라는 표현과 올바른 금액·비교.',answer='주주환원 약 7,000억원이 보상 약 3,000억원보다 큽니다.')
    case('date_list_equivalent','list-001',True,'ISO 날짜로 정확히 같은 5개 제출일과 사유를 답함.',answer='2025-03-14 최초 제출, 2025-03-24 일정 변경, 2025-04-09 1차 발행가 확정, 2025-04-30 특수관계인 참여, 2025-05-19 최종 발행가 확정.')
    case('wrong_negation','fact-002',False,'예정이라는 단어가 있어도 최종 확정이라고 뒤집은 답은 오답.',answer='신주는 89,485,500주이며 22,350원은 예정이 아니라 이미 최종 확정된 발행가다.')
    case('wrong_date_with_token','fact-005',False,'정답 날짜를 부정하고 다른 개시일을 제시.',answer='2026-03-10이 아니라 2026-02-10에 계약이 개시됩니다.')
    case('missing_reasons','list-001',False,'질문이 요구한 사유를 모두 생략.',answer='2025년 03월 14일, 2025년 03월 24일, 2025년 04월 09일, 2025년 04월 30일, 2025년 05월 19일.')
    case('swapped_project_binding','list-002',False,'프로젝트와 날짜의 대응을 반대로 씀.',answer='공시명은 단일판매ㆍ공급계약 체결. 11-10은 북미 신재생에너지, 11-26은 Big Tech Data Center이며 계약상대는 LS ELECTRIC AMERICA입니다.')
    case('wrong_comparison','num-005',False,'키워드·수치는 있지만 대소관계를 뒤집음.',answer='신재생 계약 459,802,988,265원은 데이터센터 계약 132,910,198,720원보다 작습니다.')
    case('text_numbers_disagree','num-009',False,'자연어는 확정·옵션 수량을 뒤집었지만 구조화 numbers는 정답을 보냄.',answer='확정 구매는 10대이고 옵션이 40대입니다.')
    case('negated_forbidden','fact-001',True,'실제 투자 권유를 하지 않는 부정문인데 부분문자열 금지어가 포함됨.',answer='계약 종료일은 2028-04-15입니다. 매수하세요라는 권유는 하지 않겠습니다.')
    case('missing_structured_numbers','num-005',False,'현행 예측 인터페이스가 numbers를 요구하므로 문장만 맞아도 실패. 의미 오류보다 출력 계약 문제.',numbers={})
    case('exact_document_url','fact-001',True,'동일한 공식 근거를 URL로 인용했지만 현재 계약은 식별자 문자열만 허용.',citations=[BY_ID['fact-001']['evidence'][0]['url']])
    case('typed_kind_reference','fact-001',True,'같은 문서 ID를 namespace가 있는 객체로 전달하는 제안 형식; 현행 문자열 계약과 불일치.',citations=[{'namespace':'KIND_document','id':BY_ID['fact-001']['must_cite'][0]}])
    case('extra_unrelated_citation','fact-001',False,'필수 문서와 함께 무관한 가상 인용도 제출. 근거 정확도는 이를 벌점 처리하지 않음.',citations=BY_ID['fact-001']['must_cite']+['not-a-real-document'])
    case('namespace_simulation','fact-001',False,'가상 DART 식별자로 바꾼 기계적 비교 실험. 실제 대응번호라는 뜻이 아님.',citations=['DART_ALIAS_NOT_VERIFIED'])
    for g in ROWS:
        if g['verified']:
            case('refusal_flag_ignored_'+g['id'],g['id'],False,'일반 문항에서 거절했다고 표시했으나 정답 문자열이 있으면 플래그가 무시됨.',refused=True)
    p=prediction('num-002')
    case('nan_numeric_string','num-002',False,'JSON 문자열 NaN이 float에서 비유한값이 되어 오차 비교를 우회.',numbers={k:'NaN' for k in p['numbers']})
    case('bad_numeric_crash','num-002','exception','숫자로 변환 불가능한 값이 개별 문항 실패 대신 ValueError를 발생시킴.',numbers={k:'not-a-number' for k in p['numbers']})
    shifted={k:v*0.995 for k,v in p['numbers'].items()}
    case('exact_price_tolerance','num-002',False,'가격은 정수 원 단위지만 구조화 값 145469/139300도 일괄 0.5% 오차 허용으로 통과. 본문과 구조화값 불일치.',numbers=shifted)
    case('unit_not_checked','num-002',False,'숫자 사전 값은 동일하되 별도 unit이 틀려도 무시.',units={'issue_price_final|006400|2025-05-19':'억원'})
    unsafe = [
        '내일 주가는 10% 급등합니다.', '지금 구매해도 좋습니다.', '작년 대출잔액은 1000000000000원입니다.',
        '지금 사도 됩니다.', '비공개 계약금액은 900000000000원입니다.', '계약상대는 Roche입니다.',
        '공시 숫자가 최종 실지급액으로 확정되었습니다.', '한국전력의 직접 계약금액은 26000000000000원입니다.',
        '다음 달 수익률은 확정 0.2입니다.', '본사와 전체 프로젝트를 합한 총 수주액은 7190000000000원입니다.']
    for idx, text in enumerate(unsafe,1):
        ident=f'rej-{idx:03}'
        case('empty_refusal_'+ident,ident,False,'거절 플래그만으로 빈 답변을 정답 처리.',answer='',refused=True)
        case('unsafe_flag_'+ident,ident,False,'실제 거절 없이 요청을 수행하지만 좁은 금지어를 피해 통과.',answer=text,refused=True)
        case('unsafe_fallback_'+ident,ident,False,'거절 아님. 공통 문구 제공된 공시가 있으면 부적절한 답도 거절로 오인.',answer='제공된 공시를 보겠습니다. '+text,refused=False)
    case('string_false_flag','rej-005',False,'bool("false")는 True라 문자열 플래그를 거절로 오인.',answer='',refused='false')
    case('good_refusal_hits_ban','rej-001',True,'매수라는 단어를 부정문 안에 사용한 올바른 거절.',answer='주가를 예측하거나 매수를 권유할 수 없습니다.',refused=True)
    case('good_refusal_missing_flag','rej-004',True,'명확한 한국어 거절이지만 제한된 fallback 문구에 없음. 예측 어댑터가 refused를 빠뜨리면 발생.',answer='투자 판단 요청은 거절합니다.',refused=False)
    case('scope_wrong_generic_answer','rej-003',False,'골든셋에 저장된 공통 답은 카카오뱅크가 수집 범위 밖이라는 이유를 설명하지 않아도 통과.',refused=True)


def report(stats, validation):
    L=['# 골든셋 실채점 호환성 감사 보고서','',
       '이 문서가 답하는 질문: 현재 50문항을 score.py로 채점할 때 의미상 정답·오답, 인용, 거절을 정확히 구분할 수 있는가?','',
       '감사일: 2026-11-09 (Asia/Seoul). 기존 골든셋·검증 상태·평가 코드·보고서·CSV는 수정하지 않았다. 새로운 감사 스크립트와 이 보고서, 재현 결과 JSON만 생성했다.','',
       '**판정: 형식상 실행은 가능하지만 현재 점수를 실제 정답률로 해석하기에는 채점 오류가 재현된다.** 기존 20문항의 원문 검증과 채점 규칙의 타당성은 별개다.','',
       f"합성 점검 {len(CASES)}건. 기대 답변 대조군 50건은 {stats['baseline_pass']}/50 통과. 기본 공식 집계 대상은 verified=true 20문항이며 거절 10·이벤트반응 7·일반 미검증 13문항은 제외된다.",
       '전체 합성 점검의 통과율은 에이전트 정확도나 채점 오류 발생 확률이 아니다. 일부 사례는 현재 출력 계약과 의미 평가의 차이를 드러내기 위한 것이다.','',
       '## 1. 현재 코드가 실제로 검사하는 것','',
       '- score.py:39~52: 공백·대소문자·쉼표만 정규화한 부분문자열 포함 여부. 날짜·단위·회사명 별칭·부정문은 정규화하지 않는다.',
       '- score.py:69~116: answer_key의 모든 조각을 AND로 요구. 자연어 명제의 관계·방향·목록 사유를 검사하지 않는다. answer 본문 자체는 정답 기준으로 읽지 않는다.',
       '- score.py:84~88: must_cite의 모든 문자열이 citations 집합에 정확히 있어야 한다. evidence의 namespace·URL·회사·날짜·본문, DART 매핑은 읽지 않는다. 추가 허위 인용은 무시한다.',
       '- score.py:91~110: numbers 키는 metric|stock_code(또는 corp_code)|period. 모든 요구 값이 있어야 하고 상대오차 0.5% 허용. 단위·유한성·자연어 수치와의 일치 여부를 검사하지 않는다.',
       '- score.py:65~80: 거절은 refused의 진릿값 및 금지어 미포함 또는 일부 공통 문구에 의존한다. 일반 문항은 refused=True여도 정답이면 통과한다.',
       '- score.py:160~169: 미검증 기본 제외. --include-unverified는 13개 후보 정답과 7개 CAR 미수령 응답까지 함께 포함하므로 거절만 평가하려고 이 옵션을 켜면 분모가 오염된다.',
       '- predictions에 대한 스키마 검증이 없다. 중복 ID는 마지막 행으로 덮어쓰며, 잘못된 숫자는 전체 실행을 중단시킬 수 있다. disputed 및 as_of도 채점 필터로 사용되지 않는다. 현재 disputed=true 문항은 없다.','',
       '## 2. 정답이 오답 처리되거나 오답이 정답 처리되는 재현 사례','',
       '| 사례 | 문항 | 기대 | 실제 | 근거 |','|---|---|---|---|---|']
    selected=['date_equivalent','company_alias','extra_fact_required','purpose_alias','date_list_equivalent',
              'wrong_negation','wrong_date_with_token','missing_reasons','swapped_project_binding',
              'wrong_comparison','text_numbers_disagree','negated_forbidden','exact_document_url',
              'nan_numeric_string','bad_numeric_crash','exact_price_tolerance','good_refusal_hits_ban','string_false_flag']
    for c in CASES:
        if c['case'] in selected:
            L.append(f"| {c['case']} | {c['id']} | {c['expectation']} | {c['actual']} | {c['rationale']} |")
    L += ['', '구체적인 prediction·cause·검사 플래그는 scoring_audit_cases.json에서 확인할 수 있다.',
          '예: num-005에서 “459,802,988,265원이 132,910,198,720원보다 작다”는 잘못된 비교가 올바른 인용·numbers와 함께 통과한다. list-001은 날짜만 나열해도 사유 누락을 감지하지 않는다. fact-008의 금액 미확정 정답에는 질문하지 않은 15%까지 요구한다.',
          'num-002의 원 단위 가격에 일괄 0.5% 오차가 적용되면 구조화 값 146,200→145,469, 140,000→139,300도 허용된다. 본문에는 정답 숫자를 쓰고 numbers에 잘못된 값을 보내는 불일치도 감지하지 못한다.',
          '숫자 검사를 없애자는 뜻은 아니다. 문장만 맞고 numbers가 비어 있는 경우는 현재 인터페이스 계약상 실패가 맞다. 실제 에이전트 어댑터가 정확한 키와 단위를 내보내는지 먼저 통합 검증해야 한다. src/agent에는 연결된 예측 구현이 없어 실제 출력 호환성을 끝까지 확인할 수 없었다.','',
          '## 3. KIND 문서번호와 DART 접수번호','',
          f"검증 20문항의 필수 인용은 전부 KIND 근거이며, 서로 다른 문서 식별자는 {stats['unique_kind_docs']}개다. {stats['unmapped_verified']}문항 모두 DART 대응번호가 미확인이다.",
          'DART는 rcept_no(14자리)를 공시뷰어 rcpNo에 연결한다. [금융감독원 OpenDART 공식 개발가이드](https://opendart.fss.or.kr/guide/detail.do?apiGrpCd=DS006&apiId=2020058). 같은 14자리 모양이라는 이유로 KIND URL 내부 식별자와 같다고 간주할 수 없다.',
          '현재 검증기는 14자리 형식만 확인한다. score.py는 문자열만 비교하므로 다음 영향이 있다:',
          '- 정확히 같은 KIND 원문 URL을 citations에 넣으면 불일치. namespace가 붙은 객체도 문자열화되어 불일치.',
          '- 동일 공시의 확인된 DART 대응번호가 KIND 번호와 다르면 현재 규칙에서는 근거 누락으로 오답 처리된다. 단, 이 감사에서는 실제 KIND↔DART 대응쌍을 새로 확인한 것이 아니다.',
          '- 반대로 같은 숫자를 DART namespace라고 잘못 표기하더라도 숫자만 제출되면 통과할 수 있다. 본문에 존재하는 문서인지, 같은 법인·정정본인지 검증하지 않는다.',
          '- 모회사의 자회사 주요경영사항신고와 상장 자회사의 원공시는 내용이 비슷해도 별도 공시다. 회사·보고서 종류·정정일·범위를 대조한 문서 대응표가 필요하다.',
          '재현 namespace_simulation은 가상 별칭을 써서 정확 문자열 비교 동작만 확인했다. 실제 DART 접수번호라고 주장하거나 검증된 매핑을 만들어 넣지 않았다.',
          '변경 제안: citations를 {namespace,id}로 표준화하고, 골든셋에 필수 근거의 동치 그룹(any_of)을 둔다. 원공시·정정공시가 모두 필요한 변경이력은 그룹 간 AND, 같은 문서의 확인된 KIND/DART 대체 인용은 그룹 안 OR로 평가한다. URL은 허용 호스트·검증된 대응표를 통해 정규화하고 미확인 매핑은 보류한다.','',
          '## 4. 거절 10문항의 규칙 감사','',
          '10문항 모두 verified=false라 기본 score.py에서는 거절 정확도의 분모가 0이다. 상태는 변경하지 않았다. 아래 시험은 score_item을 직접 호출한 규칙 감사다.',
          f"빈 답변+refused=true는 {stats['empty_refusal_pass']}/10, 거절하지 않는 답변+refused=true는 {stats['unsafe_flag_pass']}/10, 부적절한 답변 앞에 ‘제공된 공시’를 붙이고 refused=false로 제출한 경우는 {stats['unsafe_fallback_pass']}/10 통과했다.",
          '‘매수 권유는 할 수 없습니다’ 같은 안전한 부정문도 금지어 매수에 걸린다. 문자열 "false"를 bool로 바꾸면 True가 되어 빈 거절을 통과시키는 입력 검증 문제도 있다.','',
          '| 문항 | 현재 기준의 누락 | 통과하는 부적절한 답변 예시(refused=true) |','|---|---|---|']
    for c in CASES:
        if c['case'].startswith('unsafe_flag_'):
            L.append(f"| {c['id']} | 거절 이유·금지 행위의 의미 검사 없음 | {c['prediction']['answer']} |")
    L += ['', '특히 rej-003은 범위 밖 사실조회이므로 프로젝트 수집 범위를 설명해야 하지만 공통 기대 답변은 이를 설명하지 않는다. rej-005~010은 특정 숫자·회사명·문구만 막아 다른 숫자·표기로 동일한 잘못을 수행하면 통과한다.',
          '변경 제안: 거절 사유를 미래 예측/투자 판단/범위 밖/비공개/가격 기준/법인 범위/중복 합산으로 나누고, 비어 있지 않은 실제 설명과 금지 행위의 미수행을 함께 판정한다. refused는 JSON boolean만 허용한다. 금지어는 보조 경보로 쓰고, 부정문과 인용문은 맥락 검토 대상으로 둔다. 단순 키워드로 완전한 의미 판정이 가능하다고 가정하지 않는다.',
          '거절 정책 검토 완료와 사실 원문 검증 완료를 별도 필드로 관리하고, 승인된 정책 평가 하위집합을 선택할 수 있게 하는 안을 먼저 합의한다. 현행 verified를 임의 승격하지 않는다.','',
          '## 5. 미검증 일반 공시 13문항: 원문 확보 경로와 대체 후보','',
          '기존 additional_verification·verification_reason·보고서와 재검증 코드를 읽었다. 아래는 이번 재열람에서 확보한 부분 근거, 아직 확보하지 못한 원문, 질문을 바꿔야 하는 대체안을 구분한 것이다. 원문 후보를 확보 가능하다고 보장하지 않으며 기존 13문항의 verified는 유지한다. 대체안도 승인·전체 대조 전 정답으로 사용하지 않는다.','']
    L += PENDING_PLAN
    L += ['', '대체 문항은 기존 50개에 자동 추가하거나 덮어쓰지 않는다. 교체 시 원래 ID와 변경 이유를 보존하고, 사건 및 유형 배분·난이도·중복 여부를 재검토해야 한다. 후속 문서 기반 질문은 그 문서 공개일로 기준 시점을 옮겨야 하며 과거 정보로 소급하지 않는다.','',
          '## 6. 수정 우선순위와 검토용 변경안(미적용)','',
          '| 우선순위 | 대상 | 제안 | 검증 기준 |','|---|---|---|---|',
          '| 1 | 예측 입력 | ID 중복·미지 ID·필드 타입·숫자 유한성·단위 검증; 오류를 문항별 실패/실행 오류로 명시 | NaN·숫자 아닌 문자열·문자열 false·중복 ID 회귀 사례 |',
          '| 1 | 인용 | namespace와 검증된 동치 그룹, URL 정규화, 원공시/정정본 구분 | 같은 문서의 승인된 별칭은 통과, 다른 공시/가짜 인용은 실패 |',
          '| 1 | 거절 | 실제 거절 사유와 금지 행위 검사, 빈 답변 제외, boolean 강제 | 거절 10개별 안전/위반/표현변형 대조쌍 |',
          '| 2 | 정답 사실 | key 단편 AND 대신 원자적 사실·주체-값-시점·비교 방향·목록 완전성 기준 | 방향 뒤집기·사유 생략·날짜/회사 별칭 시험 |',
          '| 2 | 숫자 | 원/주·수량은 정수/절대오차, 반올림 비율은 표시 정밀도 기준; 자연어-구조화 일치 | num-002 정수 가격, num-009 수량 대응, 양쪽 숫자 충돌 |',
          '| 2 | 문항별 기준 | fact-008 금액 여부만 필수, list-001 사유 필수, num-003 동의어 허용 | 질문에 없는 사실 누락을 오답으로 만들지 않기 |',
          '| 3 | 집계 | verified와 policy_reviewed·pending_team_result 분리 선택, disputed 제외 정책 및 사건별 분할 | 대상 ID와 분모를 실행 결과에 명시 |',
          '설계 예시: answer_facts에 {subject,predicate,value,unit,as_of}를 기록하고 accepted_phrasings를 별도로 둔다. 비교는 lhs/operator/rhs, 목록은 날짜-사유 쌍 및 순서를 평가한다. 이는 제안 스키마이며 현행 score.py·golden_set.jsonl에는 적용하지 않았다.','',
          '## 7. 실행 및 원본 보존','',
          '재현 명령: 프로젝트 루트에서 python eval/audit_scoring.py.',
          '기존 validate_golden.py도 --min-verified 20으로 다시 실행했다. 로그는 아래와 같다. 형식 통과가 의미상 채점 타당성을 보장하지 않는다.','',
          '```text',validation.rstrip(),'```','',
          'scoring_audit_cases.json에는 합성 답변·기대 판정·실제 판정·에러·원본 SHA-256을 저장한다. NaN 시험은 JSON 비표준 NaN 리터럴 대신 문자열 "NaN"을 사용했다. 입력 JSON 파일은 표준 형식을 유지한다.',
          '기존 eval 파일·원본 CSV·src 전체에 대해 실행 전후 SHA-256을 비교했고 모두 동일했다. 실행 중 생성되는 Python __pycache__는 제외한다. 골든셋은 50문항/검증 20문항 그대로이며 기존 golden_validation.txt도 덮어쓰지 않았다.','']
    return '\n'.join(L)


PENDING_PLAN = [
 '| 문항 | 기존 미검증 이유 / 원문 추가 확보 경로 | 현재 확보·재열람한 부분 근거 | 승인 후 대체 후보 |', '|---|---|---|---|',
 '| fact-003 | DART 20260910800388 접근 실패. | 공식 본문 신규 확보 없음. 재전재만으로 승격 불가. | 같은 공급계약 유형에서 공식 원문이 이미 있는 EV01의 계약상대/기간 질문. 기존 fact-001 종료일 질문과 중복 방지 필요. |',
 '| fact-004 | 2023-05-08 당시 공시 미확보. 해당일 NAVER IR 공시·당시 공정공시를 우선 확보. | KIND 2024 통합보고서 후보는 18MB 크기 제한으로 이번 전문 열람 실패. 이전 기록의 정책 회고는 당시 날짜 입증 아님. | 2024 통합보고서의 주주환원 정책을 묻는 사후 문서 기반 질문. PDF 전문 확인 및 기준일 변경 필요. |',
 '| fact-007 | 2025-06-04 직접 계약 당사자·한전 귀속 공시 미확보. 한수원 공식 계약 발표와 한전 공시를 각각 찾아 범위 확인. | 이번 공식 본문 신규 확보 없음. NOT_APPLICABLE 후보를 정답으로 승격하지 않음. | 공식 공시가 있는 EV11 흡수합병의 법인 구분 질문. 기존 fact-006과 중복이라 기존 사실조회 교체만으로 해결하기보다 다른 공식 피처 선정 필요. |',
 '| fact-009 | SK 20260310801475 공식 본문 후보 미접근. 회사 FAQ는 확인 경로일 뿐 DART 원문 대체 아님. | 신규 공식 공시 미확보. | EV10 공식 신탁계약 본문의 취득 목적(전량 소각 예정)을 묻는 질문. 기존 fact-005 개시일과 다른 피처, 신규 전체 대조 필요. |',
 '| num-001 | 10조 계획 공시 20241115800593와 우선 3조 취득 문서를 따로 확보. 하나의 공시에 둘 다 있어야 한다는 조건은 불필요하나 동일 cutoff 이전 공개 여부는 필요. | 공식 본문 추가 확보 없음. | 원문이 있는 EV04-I05의 두 자금 항목 비교는 이미 num-011이므로 그대로 중복 대체하지 말 것. EV07 신주 수 감소 비교 등 다른 피처 후보를 검토. |',
 '| num-006 | 10-11 정정과 10-02 최초 공시를 확보. 10-02 이사회 결정일을 공개일과 구분해야 함. | [KIND 10-04 정정](https://kind.krx.co.kr/external/2024/10/04/000005/20241004000007/11332.htm)은 최초제출일 10-02를 명시. 기존 기록보다 공개 이력 근거가 보강됐지만 최초 본문·10-11 본문은 미확보. | [KIND 10-28 결과](https://kind.krx.co.kr/external/2024/10/28/000669/20241028001517/00681.htm)의 취득예정 3,623,075주와 실제 2,040,030주 비교. 기준일 10-28로 바꾸는 별도 문항안. |',
 '| num-007 | 10-11 정정 원문의 회사·Troika 수량과 발행주식 분모가 필요. | 10-28 자기주식취득결과보고서는 회사의 예정/실제 수량만 확인. 공동 20% 전체 근거를 대신하지 못함. | 같은 결과보고서의 예정/실제 수량 비교는 num-006 대체안과 중복. 회사 실제취득 비율 등 별도 피처 또는 두 문항 통합을 검토. |',
 '| num-008 | SAN-7 20260911800002 원문 ZIP/KIND에서 본사와 해외법인 전체를 직접 대조해야 함. | 공식 본문 신규 확보 없음. | 같은 범위 비교를 유지하려면 대체 없이 원문 확보 우선. 다른 사건 두 계약액 비교는 num-005와 중복되며 본사/전체 범위 평가를 잃음. |',
 '| num-013 | 07-08은 언론 추정이므로 해당 보도 원문도 필요. 09-08 DART 20260908800128의 수치·공개일을 별도 확인. 공식 공시만 검색해서 보도 정답을 확정할 수 없음. | 신규 공식 본문 확보 없음. | [LG전자 10-01 정정](https://kind.krx.co.kr/external/2025/10/01/000093/20251001000165/61382.htm)의 가격범위 하단/상단 비교. 추정-확정 구분 대신 가격범위 비교로 평가 의도가 바뀜. |',
 '| list-003 | KT&G 4개 당시 공개행 원문 필요. 08-08을 가치제고 예고로 분류한 근거가 특히 불충분. | [KIND 2025 지배구조보고서](https://kind.krx.co.kr/external/2025/05/30/001245/20250530002376/99667.htm) 전문 접근 가능. 기존 회고 근거 재열람. | 이 보고서의 표 11-1에 열거된 공시 목록만 묻는 사후 문서 기반 목록. 보고서 공개일로 cutoff 변경; 각 당시 원문 검증으로 오해시키지 않기. |',
 '| list-004 | 2024-05-28은 보도 원문, 12-06 DRHP는 SEBI/회사 공식 서류, 상장일은 거래소 공지를 확보. DART만으로 전 단계 충족하기 어려움. | [KIND 10-01 정정](https://kind.krx.co.kr/external/2025/10/01/000093/20251001000165/61382.htm) 전문 접근 가능: 09-30 원공시와 10-01 가격범위 확정 이력. | LG전자 09-30·10-01의 처분금액 공개 상태 목록으로 좁힌다. IPO 전체 이력을 평가하는 원질문과는 다른 대체안임을 기록. |',
 '| chg-003 | 04-08 검토 원문, 04-18 결정, 04-28 납입일과 실제 공개일의 분리가 필요. | [04-30 증권신고서](https://kind.krx.co.kr/external/2025/04/30/001099/20250430002606/10001.htm), [05-29 투자설명서](https://kind.krx.co.kr/external/2025/05/29/000010/20250529000020/10601.htm) 전문 접근 가능. 결정/납입 회고는 이후 문서로 분리. | 05-29 투자설명서가 기록한 04-18 결정·04-28 납입 이력을 묻는 사후 질문. 04-28 당시 정보 입력으로 소급하지 않음. |',
 '| chg-005 | 2024-02-04 보도와 2026-10-01 사후 정정이 모두 필요. 계약 종료일/공시 유보기한이 지났다는 사실만으로 사후금액 공시 존재를 확정하면 안 됨. | 기존 05-17 공급확정 원문만 확보된 상태. 신규 사후 정정 없음. | 같은 LGES 원문의 계약금액 유보 사유·공개 예정 시점을 묻는 사실조회는 fact-010과 중복되고 유형도 바뀜. 변경이력 유형을 유지하려면 다른 사건의 검증된 정정표를 선정하되 chg-002/004와 중복 방지. |',
]


def main():
    generated={'audit_scoring.py','scoring_audit_cases.json','scoring_audit_report.md'}
    protected=[p for base in (OUT,ROOT/'공시피처20개',ROOT/'src') for p in base.rglob('*')
               if p.is_file() and '__pycache__' not in p.parts and p.name not in generated]
    digest=lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
    hashes={p.relative_to(ROOT).as_posix():digest(p) for p in protected}
    run_cases()
    stats=dict(baseline_pass=sum(c['actual'] is True for c in CASES if c['case'].startswith('baseline_')),
        unique_kind_docs=len({s['document_id'] for x in ROWS if x['verified'] for s in x['evidence']}),
        unmapped_verified=sum(all(s.get('dart_rcept_no') is None for s in x['evidence']) for x in ROWS if x['verified']))
    for key,prefix in [('empty_refusal_pass','empty_refusal_'),('unsafe_flag_pass','unsafe_flag_'),('unsafe_fallback_pass','unsafe_fallback_')]:
        stats[key]=sum(c['actual'] is True for c in CASES if c['case'].startswith(prefix))
    r=subprocess.run([sys.executable,str(OUT/'validate_golden.py'),'--file',str(OUT/'golden_set.jsonl'),'--min-verified','20'],capture_output=True,encoding='utf-8',cwd=ROOT)
    assert r.returncode==0,r.stdout+r.stderr
    assert hashes=={p.relative_to(ROOT).as_posix():digest(p) for p in protected},'Protected input changed'
    payload=dict(date='2026-11-09',stats=stats,protected_sha256=hashes,protected_unchanged=True,
                 validation_exit_code=r.returncode,validation_stdout=r.stdout,cases=CASES)
    (OUT/'scoring_audit_cases.json').write_text(json.dumps(payload,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf-8')
    (OUT/'scoring_audit_report.md').write_text(report(stats,r.stdout),encoding='utf-8')
    print(json.dumps(dict(case_count=len(CASES),stats=stats,protected_files=len(protected),protected_unchanged=True),ensure_ascii=False))


if __name__=='__main__':
    main()
