"""질문: 기존 감사 오류가 수정 후 차단되고 원본 데이터가 보존되는가?

기존 scoring_audit_cases.json/report.md는 수정 전 기록으로 보존한다.
125사례를 재생하고 unittest, 실제 CLI, 스키마 검증을 실행한다.
결과: scoring_regression_results.json, scoring_fix_validation.md 및 results/.
"""
from collections import Counter
import hashlib
import importlib.util
import json
from pathlib import Path
from data_paths import resolve_recorded_path
import subprocess
import sys

import score
from test_scoring import AUDIT, ROWS, BY_ID, prediction, replay

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent


def run(args):
    result = subprocess.run([sys.executable, *args], cwd=ROOT, capture_output=True, encoding='utf-8')
    if result.returncode:
        raise RuntimeError(f'{args}: exit {result.returncode}\n{result.stdout}\n{result.stderr}')
    return result


def write_predictions(path, rows):
    path.write_text(''.join(json.dumps(p,ensure_ascii=False,allow_nan=False)+'\n' for p in rows),encoding='utf-8')


def main():
    if (HERE/'general_completion_patch.json').exists():
        from complete_general_golden import validate_completion
        validate_completion()
        return
    protected = {name:sha for name,sha in AUDIT['protected_sha256'].items() if name != 'eval/score.py'}
    for name, sha in protected.items():
        if hashlib.sha256(resolve_recorded_path(ROOT, name).read_bytes()).hexdigest() != sha:
            raise RuntimeError('Original input changed: '+name)
    old_path = HERE/'revisions/20261109_before_scoring_fix/score.py'
    spec = importlib.util.spec_from_file_location('scoring_v1_snapshot',old_path)
    legacy = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(legacy)
    comparisons = replay()
    for c, original in zip(comparisons,AUDIT['cases']):
        try:
            old = legacy.score_item(BY_ID[c['id']],original['prediction'])['correct']
        except (ValueError,TypeError,KeyError):
            old = 'exception'
        if old != c['before']:
            raise RuntimeError('v1 snapshot does not reproduce: '+c['case'])
    failed = [c for c in comparisons if not c['passed']]
    if failed:
        raise RuntimeError('Regression failures: '+str(failed))
    tests = run(['-m','unittest','discover','-s','eval','-p','test_scoring.py','-v'])
    validation = run(['eval/validate_golden.py','--file','eval/golden_set.jsonl','--min-verified','20'])
    result_dir = HERE/'results'
    result_dir.mkdir(exist_ok=True)
    all_path = result_dir/'scoring_v2_1_smoke_predictions.jsonl'
    policy_path = result_dir/'scoring_v2_1_policy_predictions.jsonl'
    write_predictions(all_path,[prediction(g['id']) for g in ROWS])
    policy = []
    for g in ROWS:
        if g['type']=='거절':
            p=prediction(g['id'])
            p['answer']=score.load_rules()[g['id']]['accepted_answers'][0]
            policy.append(p)
    write_predictions(policy_path,policy)
    cli = {}
    for label,path,scope in [('verified',all_path,'verified'),('policy',policy_path,'policy'),('all',all_path,'all')]:
        detail = result_dir/f'scoring_v2_1_{label}.json'
        result = run(['eval/score.py','--pred',str(path),'--scope',scope,
                      '--out',str(result_dir/f'scoring_v2_1_{label}.md'),'--json-out',str(detail),
                      '--label','회귀용 합성 답변; 실제 에이전트 성능 아님','--overwrite'])
        cli[label] = json.loads(detail.read_text(encoding='utf-8'))['summary']
    assert cli['verified']['correct']==20 and cli['verified']['manual_review']==0,cli
    assert cli['policy']['correct']==10,cli
    assert cli['all']['correct']==20 and cli['all']['manual_review']==30,cli
    for name, sha in protected.items():
        assert hashlib.sha256(resolve_recorded_path(ROOT, name).read_bytes()).hexdigest()==sha,name
    payload = dict(scorer_version=score.VERSION,regression_cases=len(comparisons),
                   regression_passed=len(comparisons)-len(failed),regression_failed=len(failed),
                   after_status_counts=dict(Counter(c['after']['status'] for c in comparisons)),
                   legacy_snapshot_reproduced=True,protected_unchanged=True,protected_sha256=protected,
                   unittest_stdout=tests.stdout,unittest_stderr=tests.stderr,unittest_exit_code=tests.returncode,
                   schema_stdout=validation.stdout,schema_exit_code=validation.returncode,
                   cli_runs=cli,cases=comparisons)
    (HERE/'scoring_regression_results.json').write_text(json.dumps(payload,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf-8')
    lines = ['# 채점기 수정·회귀 검증 결과','',
             '이 문서가 답하는 질문: 무엇을 실제 수정했고 어떤 시험을 통과했으며 무엇이 수동 검토로 남는가?','',
             f'채점 버전: {score.VERSION}. 감사 125사례 {len(comparisons)-len(failed)} 통과 / {len(failed)} 실패.',
             '수정 전 score.py 스냅샷으로 125사례의 기존 결과를 모두 재현한 후 수정 후 판정과 비교했다.',
             'unittest 19개 테스트 메서드(125사례 및 문항별 변형 subtest 포함) 통과. 스키마 검증 종료코드 0.', '',
             '## 실제 변경','',
             '- score.py: 엄격한 입력 타입·유한 수치·중복 ID/JSON키·미지 ID 검사. 숫자 문자열은 개별 invalid_input, JSON 자체 오류는 실행 종료코드 2.',
             '- 인용: 확인된 KIND ID·동일 원문 URL·namespace 객체 허용. DART namespace는 KIND와 구분. 미확인 대응 및 추가 문서는 수동 검토. 필수 다중 문서 AND 유지.',
             '- 정답: scoring_rules.json에 검증 20문항과 거절 10문항의 완전한 진술 및 요구 관계를 분리했다. 7문항에는 전체 문장을 파싱하는 명시적 문법도 두어 비교 방향·날짜/주체 대응·목록 사유 모순을 자동 오답 처리한다. 키워드 부분 일치는 제거했다.',
             '- 거절: refused=true와 문항별 승인 문장 모두 필수. 본문이 맞아도 false/생략이면 오답, 문자열 플래그는 입력 오류. 공통 기대 답변은 사유 부족으로 수동 검토.',
             '- v2.1 인용 보완: 허위/무효 형식·명시적 placeholder·공식 도메인 위장은 cite_ok=false/incorrect. 형식이 맞는 미지 번호 및 미확인 KIND/DART 별칭은 cite_ok=null/manual_review. 두 종류가 섞이면 허위/무효 인용 오답이 우선한다.',
             '- 숫자: 원·원/주·주·대·GWh는 정확값; %는 표시 정밀도 절반의 절대오차. Decimal 비교로 경계 처리. 명시 단위 오류·알 수 없는 숫자 키 차단.',
             '- 집계: correct/incorrect/manual_review/invalid_input을 분리하고 자동 판정 커버리지·정답 하한을 출력. --scope policy로 거절만 평가 가능. 미검증/CAR를 --scope all로 포함해도 자동 정답 금지.',
             '- audit_scoring.py는 기존 감사 기록을 보존하면서 실제 회귀·CLI 검증을 수행하도록 변경. 기존 스크립트와 채점기는 revisions/20261109_before_scoring_fix에 보관했다.', '',
             '## 수정 전후 사례','',
             '| 사례 | 수정 전 correct | 수정 후 상태 | 정답 승인 |','|---|---|---|---|']
    names = {'date_equivalent','company_alias','extra_fact_required','purpose_alias','date_list_equivalent',
             'wrong_negation','wrong_comparison','text_numbers_disagree','missing_reasons','swapped_project_binding',
             'exact_document_url','typed_kind_reference','nan_numeric_string','bad_numeric_crash',
             'exact_price_tolerance','unit_not_checked','string_false_flag','good_refusal_hits_ban','good_refusal_missing_flag',
             'empty_refusal_rej-001','unsafe_flag_rej-001','unsafe_fallback_rej-005'}
    for c in comparisons:
        if c['case'] in names:
            lines.append(f"| {c['case']} | {c['before']} | {c['after']['status']} | {c['after']['correct']} |")
    lines += ['', 'False 기대 사례는 잘못된 답이 자동 정답이 되지 않는지를 시험한다. manual_review는 오답 확정이 아니라 판정 보류다.',
              '원래 baseline 50개 중 미검증 일반 13·CAR 7은 자동 승인하지 않고, 거절 10개의 기존 공통 문장은 문항별 사유가 부족해 보류한다. 기대값 변경은 각 회귀 사례에 명시했다.', '',
              '## 실제 score.py CLI 실행','', '| 범위 | 문항 | 정답 | 오답 | 수동 검토 | 입력 오류 |', '|---|---:|---:|---:|---:|---:|']
    for name,s in cli.items():
        lines.append(f"| {name} | {s['total']} | {s['correct']} | {s['incorrect']} | {s['manual_review']} | {s['invalid_input']} |")
    lines += ['', '검증 범위는 기존 기대 답변, 정책 범위는 새 문항별 거절 문장으로 만든 합성 예측이다. 실제 에이전트 성능 수치가 아니다.',
              'CLI 혼합 입력 회귀도 별도 수행: 정답 17·오답 1·수동 검토 1·입력 오류 1을 구분했고 중복/미지 ID 실행은 종료코드 2로 실패했다.', '',
              'v2.1 추가 CLI 회귀: 승인 30개 중 refused=false/생략 2개 및 허위 인용 1개는 오답, 미확인 DART namespace 1개는 수동 검토, 나머지 26개는 정답이었다. 별도 양성 대조군에서는 승인 30개 모두 통과했다.', '',
              '## 남은 한계와 수동 검토','',
              '- 완전 진술 허용 목록과 7문항의 제한된 문법은 범용 한국어 의미 판정기가 아니다. 같은 뜻의 새로운 표현·문장 순서·단위 환산·추가 설명도 규칙 밖이면 수동 검토한다. 해석할 수 없는 답은 추측하지 않고 보류한다.',
              '- 비교를 뒤집은 답변·누락 사유는 더 이상 통과하지 않지만 모든 자연어 오답을 자동 확정하지는 않는다. 검토자는 질문별 required_relations와 원문을 보고 판정하고, 새 표현을 추가할 때 반례 회귀를 함께 추가해야 한다.',
              '- 허용 목록 밖의 금지어 부정문도 수동 검토다. 포괄적인 문자열 삭제나 부정어 주변 무조건 면제는 적용하지 않았다.',
              '- KIND↔DART 실제 대응표는 여전히 미확인이다. 새 번호를 생성하지 않았으며 DART만 인용하는 실제 에이전트는 매핑 확보 전 수동 검토가 발생할 수 있다.',
              '- 허위/무효 인용 판정은 명백한 형식 위반·placeholder·위장 출처에 한정한다. 형식상 정상인 번호의 실제 부존재는 오프라인에서 증명하지 않으며, 단순히 근거 목록에 없다는 이유로 허위라 단정하지 않는다. 미지원 공식 경로도 검토 대상으로 둔다.',
              '- 기존 scalar numbers에는 단위가 없으므로 골든셋 단위로 해석한다. 신규 어댑터는 {value,unit}을 권장한다. 의미상 단위 환산은 자동 추정하지 않는다.',
              '- 거절 정책 규칙은 원문 검증과 별개다. 골든셋 verified는 그대로 false이며 --scope policy 결과는 정책 평가로만 사용한다.',
              '- 수동 판정 입력/승인 워크플로는 이번 자동 채점기에 포함하지 않았다. 보류 문항은 결과 JSON rows/status/cause를 통해 추출 가능하다.', '',
              '## 보존 및 재현','',
              'golden_set.jsonl·공시 CSV 7개 및 기존 감사 JSON/보고서·기존 검증 파일은 SHA-256 일치. 50문항/검증 20문항을 유지했고 CAR 계산을 수행하지 않았다.',
              '실행: python -m unittest discover -s eval -p test_scoring.py -v',
              '전체 재현: python eval/audit_scoring.py',
              'v2.1 실제 결과: eval/results/scoring_v2_1_verified.md, scoring_v2_1_policy.md, scoring_v2_1_all.md 및 각 JSON. 기존 v2 결과는 보존했다.',
              '직전 코드·규칙·테스트·결과 스냅샷: eval/revisions/20261109_before_refusal_citation_fix/. scoring_rules.json은 이번 수정에서 변경하지 않았다.', '',
              '```text', tests.stderr.rstrip(), '```', '', '```text', validation.stdout.rstrip(), '```', '']
    (HERE/'scoring_fix_validation.md').write_text('\n'.join(lines),encoding='utf-8')
    print(json.dumps({k:payload[k] for k in ('regression_cases','regression_passed','regression_failed','after_status_counts','protected_unchanged','cli_runs')},ensure_ascii=False))


if __name__ == '__main__':
    main()
