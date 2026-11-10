"""Audit existing evidence without fetching or rerunning classification.

Creates the requested 100-row submission; never upgrades a row on ZIP retrieval.
"""
import ast
import hashlib
import json
import zipfile
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from datetime import datetime

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[1]
ROOT = HERE / 'review_100'
OUT = ROOT / 'submission_audit'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    OUT.mkdir(exist_ok=True)
    baseline = json.loads((ROOT / 'classification_review.json').read_text(encoding='utf-8'))
    final_path = ROOT / 'classification_review_final.json'
    rows = json.loads(final_path.read_text(encoding='utf-8')) if final_path.exists() else baseline
    assert rows[:99] == baseline[:99]
    manual = json.loads((ROOT / 'body_review_notes.json').read_text(encoding='utf-8'))
    notes = {f'CR{i:03}': (group, category, basis) for i, group, category, basis in manual['items']}
    decision_path = ROOT / 'document_api/last_item_decision.json'
    if final_path.exists():
        decision = json.loads(decision_path.read_text(encoding='utf-8'))
        notes['CR100'] = (decision['correct_group'], decision['correct_category'], decision['judgment_basis'])
    existing = [ROOT / n for n in ('classification_review.json','classification_review.csv','body_review_notes.json',
                                   'metrics_by_type.csv','confusion_matrix.csv','validation.json')]
    hashes = {str(p.relative_to(PROJECT)): sha(p) for p in existing}
    prior = json.loads((ROOT / 'remaining_retry/attempts.json').read_text(encoding='utf-8'))
    previous_hashes_match = {n: sha(ROOT / n) == value for n, value in prior['existing_result_hashes'].items()}
    code = HERE / 'write_review_results.py'
    tree = ast.parse(code.read_text(encoding='utf-8'))
    function_calls = [ast.unparse(n.func) for n in ast.walk(tree) if isinstance(n, ast.Call)]
    classifier_called = any('classify_filing' in n or 'CATEGORY_RULES' in n for n in function_calls)
    assert not classifier_called
    checked = []
    for row in rows:
        problems = []
        if row['review_status'] == 'completed':
            path = ROOT / row['body_file']
            if not path.is_file() or sha(path) != row['body_sha256']:
                problems.append('본문 파일 누락 또는 해시 불일치')
            text_file = ROOT / row['text_file'] if row.get('source_kind') == 'OpenDART_document_zip' else path.with_suffix('.txt')
            if row.get('source_kind') == 'OpenDART_document_zip':
                with zipfile.ZipFile(path) as archive:
                    if hashlib.sha256(archive.read(row['zip_member'])).hexdigest() != row['xml_sha256']:
                        problems.append('ZIP 내 원본 XML 해시 불일치')
            text = text_file.read_text(encoding='utf-8') if text_file.exists() else ''
            if not text or row.get('evidence_excerpt', '') not in text or not row.get('evidence_excerpt'):
                problems.append('원문 발췌와 저장 텍스트 불일치')
            parsed = urlparse(row['body_url'])
            if parsed.scheme != 'https' or parsed.hostname != 'dart.fss.or.kr' or parse_qs(parsed.query).get('rcpNo') != [row['rcept_no']]:
                problems.append('공식 원문 URL/접수번호 불일치')
            expected = notes.get(row['review_id'])
            if expected != (row['correct_group'], row['correct_category'], row['judgment_basis']):
                problems.append('별도 원문 판정 메모와 불일치')
            if len(row.get('judgment_basis','')) < 20:
                problems.append('독립 판단 근거 부족')
            eligible = not problems
        else:
            eligible = False
            problems.append('공식 원문 미확보; document.xml 원문 및 독립 검토 대기')
        checked.append({'review_id': row['review_id'], 'rcept_no': row['rcept_no'],
                        'evidence_and_note_present': eligible, 'problems': problems,
                        'scope_boundary_flag': row['review_id'] in ('CR081','CR083','CR088','CR096','CR099')})
    count = sum(r['evidence_and_note_present'] for r in checked)
    mismatch = sum(row['match'] is False for row, check in zip(rows, checked) if check['evidence_and_note_present'])
    api_state = {'status': 'not_started', 'api_calls': 0}
    latest = ROOT / 'document_api/latest_run.json'
    if latest.exists():
        pointer = json.loads(latest.read_text(encoding='utf-8'))
        api_state = json.loads(Path(pointer['status_file']).read_text(encoding='utf-8'))
    report = {'checked_at': datetime.now().astimezone().isoformat(), 'total_rows': len(rows),
              'evidence_eligible_rows': count, 'pending_rows': len(rows)-count,
              'mismatches_reviewed': mismatch, 'mismatch_rate_reviewed': mismatch/count if count else None,
              'over_10_percent': mismatch/count > 0.10 if count else None,
              'final_100_metrics_confirmed': count == 100,
              'classification_function_called_by_results_writer': classifier_called,
              'independence_limit': 'Explicit per-document AI notes and saved excerpts exist. This is not proof of cognitive independence, a blinded review, or human approval. Export replay was a separate consistency check.',
              'previous_result_hashes_match': previous_hashes_match,
              'previous_results_unchanged': all(sha(PROJECT / p)==value for p,value in hashes.items()),
              'document_api_status': api_state['status'], 'document_api_calls': api_state['api_calls'],
              'rows': checked, 'previous_result_hashes': hashes}
    assert len(rows) == len({r['rcept_no'] for r in rows}) == 100
    assert all(previous_hashes_match.values())
    (OUT / 'evidence_audit.json').write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    def safe(value):
        return str(value).replace('|', '\\|').replace('\n', ' ')
    def label(group, category):
        return group + (' / ' + category if category else '')
    table = []
    for row, check in zip(rows, checked):
        eligible = check['evidence_and_note_present']
        verdict = label(row['correct_group'], row['correct_category']) if eligible else '未判定（원문 대기）'
        status = '근거 확인 완료' if eligible else '보류'
        equality = ('일치' if row['match'] else '불일치') if eligible else '—'
        source = row.get('body_url') or row['official_url']
        receipt_link = f"[{row['rcept_no']}]({source})"
        excerpt_link = f"[저장 원문](../eval/classification_review/review_100/{Path(row['body_file']).as_posix()})" if eligible else '원문 미확보'
        if row.get('source_kind') == 'OpenDART_document_zip':
            excerpt_link += f" · [XML 추출문](../eval/classification_review/review_100/{Path(row['text_file']).as_posix()})"
        table.append('| '+' | '.join([row['review_id'],safe(row['corp_name']),safe(row['report_nm']),
                                      safe(label(row['predicted_group'],row['predicted_category'])),safe(verdict),
                                      equality, receipt_link, safe(row['judgment_basis']), excerpt_link, status])+' |')
    complete = count == 100
    completion_text = '공식 근거와 개별 판단을 갖춘 100건 유형 검수 완료.' if complete else '100건 완료를 주장하지 않는다.'
    metric_text = '전체 100건의 최종 정확도는 100%, 불일치율은 0%이며 혼동행렬 합계는 100건이다.' if complete and mismatch == 0 else '전체 100건의 최종 정확도·혼동행렬은 미확정이다.'
    remaining_text = ('기존 보류 원표본 `20240718000405` 한화에어로스페이스 `[기재정정]증권신고서(분할)`를 공식 document.xml 원문으로 대조하여 제외로 확정했다. 원문 문서명·회사·정정일·최초 제출일·정정 대상을 확인했으며 자동분류와 일치한다. 예비 대체 없이 원래 접수번호 100개를 모두 유지했다. 이전 보류·실패 기록은 과거 이력으로 보존한다.' if complete else '보류 원표본은 `20240718000405` 한화에어로스페이스 `[기재정정]증권신고서(분할)`이다. 기존 자동분류는 제외지만 본문 미확보이므로 독립 정답으로 승계하지 않았다. 기존 예비 10건도 웹뷰어 접근 실패 기록을 보존했다.')
    final_links = ('최종 결과: [공시별 CSV](../eval/classification_review/review_100/classification_review_final.csv), [유형별 지표](../eval/classification_review/review_100/metrics_by_type_final.csv), [혼동행렬](../eval/classification_review/review_100/confusion_matrix_final.csv), [완료 검증](../eval/classification_review/review_100/completion_final.json). 기존 99건 잠정 산출물은 덮어쓰지 않았다.' if complete else '')
    content = f'''# 공시 유형 라벨 검수 — 서혁진 제출

이 문서가 답하는 질문: 100개 접수번호 중 공식 원문과 별도 판단 근거가 있는 유형 검수는 몇 건이며, 무엇이 보류인가?

작성일: 2026-11-09. 검수자: Codex(AI). 사람 최종 승인과 구별한다.

## 현재 제출 상태

**대상 100건 / 공식 원문·개별 판단 근거 확인 {count}건 / 보류 {len(rows)-count}건. {completion_text}**
완료분 불일치 {mismatch}건, 완료분 불일치율 {mismatch/count:.1%}. {metric_text} 기존 99건 표본 지표 파일은 변경하지 않았다.

{remaining_text}

{final_links}

이번에는 웹뷰어와 별개인 [OpenDART 공식 document.xml API](https://opendart.fss.or.kr/guide/detail.do?apiGrpCd=DS001&apiId=2019003)를 사용하도록 전용 실행기를 준비했다. 요청 파라미터는 `crtfc_key`, `rcept_no`; 결과는 원문 ZIP이다. 로컬 숨김 입력 창에서만 키를 받고 파일·로그·명령줄에 저장하지 않는다. 환경변수는 자식 프로세스 전달용 메모리에서만 사용하고 즉시 제거·복원하며 사용자·시스템 환경변수로 영구 저장하지 않는다. 현재 실행 기록: `{api_state['status']}`, 실제 document.xml 호출 {api_state['api_calls']}회. 키 입력 전이면 API 접속 실패라고 표현하지 않는다.

ZIP 확보 자체로 완료 처리하지 않았다. ZIP 내 원문에서 문서명·한화에어로스페이스 회사명·2024-07-18 정정일·증권신고서 정정대상·2024-06-28 최초 제출일과 분할 일정·신설회사 정관의 기재정정을 직접 읽었다. 분할 경제내용을 다루더라도 회사분할결정 주요사항보고서와 증권신고서를 구분해 제외로 독립 판정했다. 마지막 판정은 [last_item_decision.json](../eval/classification_review/review_100/document_api/last_item_decision.json)에 원문 위치·ZIP/XML 해시와 함께 기록했다. 원표본 성공 후 예비 요청은 하지 않았다.

## 기존 99건 근거 및 독립 판정 기록 점검

원문을 재수집하거나 기존 라벨을 재산출하지 않았다. 완료 행마다 저장 HTML의 SHA-256, 발췌와 저장 텍스트 일치, 공식 DART 본문 URL의 접수번호, 개별 원문 판정 메모의 존재·정합성을 확인했다. 근거가 빠지거나 맞지 않는 행은 아래 표에서 보류로 처리하도록 했다. 상세 기록: [evidence_audit.json](../eval/classification_review/review_100/submission_audit/evidence_audit.json).

`body_review_notes.json`에는 원문 표지·보고기간·정정대상·거래 주체·거래내용에 대한 별도 AI 메모와 판단 라벨이 있다. 결과 작성기 `write_review_results.py`는 이 명시적 메모를 읽으며 분류 함수를 호출하지 않는다. 전체 예측의 정규식 재현 검사는 `export_consistency.json`으로 분리되어 있고, 그것을 검수 정답으로 사용하지 않았다. 다만 저장 기록만으로 사고 과정의 독립성을 증명할 수 없으며, 기존 예측 층을 알고 수행한 AI 검토여서 엄격한 맹검·사람 검수로 표현하지 않는다.

기타의 특수관계인 출자·자산양수·발행결과(CR081/083/088), 제외의 신고서 효력발생·정정요구(CR096/099)는 정책 경계 사례다. 당시 검수는 기존의 문서 유형과 포괄적 제외 기준을 적용했다고 기록했다. 경제내용만으로 새 유형을 만들거나 정규식 일치 자체를 정답 근거로 삼은 것으로 해석하지 않도록 본문과 메모를 함께 제시한다. 사람 검토 시 특히 이 행을 확인한다. 기존 기준의 정책적 적합성은 무오류로 검증됐다고 주장하지 않는다.

## 불일치율 10% 기준

원본 지시서의 조건에 따라 **근거를 갖춘 검수의 불일치율이 10%를 초과하면 분류 규칙 수정 필요**로 기록하고 오분류 유형·원인을 제시해야 한다. 현재 확인분은 {mismatch/count:.1%}여서 이 조건은 충족하지 않는다. 따라서 이 표본의 10% 초과 조건에 따른 규칙 수정은 요구되지 않는다. 그렇다고 전체 모집단 정확성이나 현행 정책의 최적성을 입증한 것은 아니다. 기존 분류기는 수정하지 않았다. 최초 표본은 16유형 각 5건·기타/제외 각 10건의 층별 점검 표본이며 모집단 빈도 가중 정확도 추정치가 아니다.

## 100건 통합 검토표

자동분류는 기존 예측 그대로다. 독립 판정은 기존 별도 AI 메모를 재사용했으며 아래 근거에서 직접 확인할 수 있다. 접수번호 링크는 공식 원문, 저장 원문 링크는 해당 HTML이다. 보류 행에는 뷰어 링크만 제공하며 원문 확인 완료라는 뜻이 아니다.

| ID | 회사명 | 공시명 | 자동분류 | 독립 판정 | 일치 여부 | 공식 원문·접수번호 | 판단 근거 | 보존 근거 | 검수 상태 |
|---|---|---|---|---|---|---|---|---|---|
{chr(10).join(table)}

## 재개·보존

이번 원문 확보·독립 대조는 완료됐으므로 API를 다시 호출할 필요가 없다. 안전한 실행 경로는 다음 스크립트로 보존했다.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\\eval\\classification_review\\run_remaining_document_secure.ps1
```

실행기 `fetch_remaining_document.py`는 미완료 원표본과 기존 제외 예비만 요청하도록 작성했다. 이번에는 원표본 1회 요청 성공 후 중단했다. 목록 수집·99건 재수집·분류 함수 재실행·경제적 범위 업무는 수행하지 않았다. ZIP은 `eval/classification_review/review_100/document_api/`에 저장하고, 인증정보 없는 상태 기록을 별도로 남겼다. 첫 입력 시 형식 검사를 통과하지 못한 실행은 API 0회로 남기고, 두 번째 숨김 입력 실행에서 실제 API 1회로 ZIP을 확보했다. 키는 저장하지 않았다.

기존 검수 결과·메모·혼동행렬은 이전 저장 해시와 일치한다. 골든셋·원본 수집 데이터·분류 규칙·CAR 파일은 수정하지 않았다. 원본 업무 지시서 전체 파일은 현재 로컬에서 확보하지 못했으므로, 이 제출물의 경로·10% 기준은 사용자가 명시한 원본 지시 조건을 따른다.
'''
    target = PROJECT / '_workspace/p2_혁진_유형라벨검수.md'
    target.write_text(content, encoding='utf-8')
    assert all(sha(PROJECT / p)==value for p,value in hashes.items())
    print(json.dumps({'evidence_eligible': count, 'pending': len(rows)-count,
                      'prior_results_unchanged': True, 'document_api_status': api_state['status']}))


if __name__ == '__main__':
    main()
