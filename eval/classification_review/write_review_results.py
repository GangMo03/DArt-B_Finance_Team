"""Assemble explicit AI review decisions and calculate auditable sample metrics.

No classifier is imported here. No network calls and no source exports modified.
"""
import csv
import hashlib
import json
from collections import Counter
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE / 'review_100'
PROJECT = HERE.parents[1]


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def write_csv(path, rows, fields):
    with path.open('w', encoding='utf-8-sig', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def main():
    selection = json.loads((ROOT / 'selection.json').read_text(encoding='utf-8'))
    reserves = json.loads((ROOT / 'reserve_selection.json').read_text(encoding='utf-8'))
    manual = json.loads((ROOT / 'body_review_notes.json').read_text(encoding='utf-8'))
    notes = {i: (group, category, reason) for i, group, category, reason in manual['items']}
    original_manifest = json.loads((ROOT / 'selection_manifest.json').read_text(encoding='utf-8'))
    preservation = {p: sha(PROJECT / p) == value for p, value in original_manifest['source_hashes'].items()}
    inventory = json.loads((HERE / 'input_inventory.json').read_text(encoding='utf-8'))
    preservation.update({p: sha(PROJECT / p) == value for p, value in inventory['original_files_sha256'].items()})
    assert all(preservation.values())
    results = []
    for i, row in enumerate(selection, 1):
        receipt = row['rcept_no']
        folder = ROOT / 'originals' / receipt
        metadata = json.loads((folder / 'source.json').read_text(encoding='utf-8'))
        result = {'review_id': f'CR{i:03}', 'rcept_no': receipt, 'corp_name': row['corp_name'],
                  'report_nm': row['report_nm'], 'rcept_dt': row['rcept_dt'],
                  'predicted_group': row['group'], 'predicted_category': row['category'],
                  'predicted_selected': row['selected'], 'is_correction': row['is_correction'],
                  'official_url': metadata['main_url'], 'reviewer': manual['reviewer']}
        if i in notes:
            assert metadata['status'] == 'fetched_not_yet_reviewed'
            group, category, reason = notes[i]
            body = metadata['bodies'][0]
            html = ROOT / body['file']
            assert sha(html) == body['sha256']
            text = html.with_suffix('.txt').read_text(encoding='utf-8')
            assert len(text) >= 100 and text.count('\ufffd') < 3
            result.update({'review_status': 'completed', 'correct_group': group, 'correct_category': category,
                           'match': row['group'] == group and row['category'] == category,
                           'judgment_basis': reason, 'error_reason': '',
                           'body_url': body['url'], 'body_file': body['file'], 'body_sha256': body['sha256'],
                           'evidence_excerpt': text[:600]})
            if not result['match']:
                result['error_reason'] = reason
        else:
            assert metadata['status'] == 'unavailable'
            result.update({'review_status': 'pending_original', 'correct_group': None, 'correct_category': None,
                           'match': None, 'judgment_basis': '공식 본문 미확보. 기존 예측을 정답으로 승계하지 않음.',
                           'error_reason': metadata.get('error', ''), 'body_url': '', 'body_file': '',
                           'body_sha256': '', 'evidence_excerpt': ''})
        results.append(result)
    completed = [r for r in results if r['review_status'] == 'completed']
    assert len(results) == len({r['rcept_no'] for r in results}) == 100
    assert len(completed) == len(notes)
    fields = list(results[0])
    write_csv(ROOT / 'classification_review.csv', results, fields)
    (ROOT / 'classification_review.json').write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding='utf-8')
    label = lambda group, category: group + ('/' + category if category else '')
    manifest = json.loads((HERE / 'collection_data/manifest.json').read_text(encoding='utf-8'))
    labels = [label(g, c) for g, c, _ in manifest['category_rules']] + ['기타', '제외']
    matrix = {truth: {pred: 0 for pred in labels} for truth in labels}
    for r in completed:
        matrix[label(r['correct_group'], r['correct_category'])][label(r['predicted_group'], r['predicted_category'])] += 1
    write_csv(ROOT / 'confusion_matrix.csv', [{'truth_label': truth, **matrix[truth]} for truth in labels], ['truth_label'] + labels)
    metrics = []
    for item in labels:
        cohort = [r for r in results if label(r['predicted_group'], r['predicted_category']) == item]
        reviewed = [r for r in cohort if r['review_status'] == 'completed']
        correct = sum(r['match'] for r in reviewed)
        tp = matrix[item][item]
        truth_n = sum(matrix[item].values())
        predicted_n = sum(matrix[t][item] for t in labels)
        metrics.append({'label': item, 'selected': len(cohort), 'reviewed': len(reviewed),
                        'pending': len(cohort) - len(reviewed), 'correct': correct,
                        'error_count': len(reviewed) - correct,
                        'accuracy_within_predicted_class': correct / len(reviewed) if reviewed else None,
                        'precision': tp / predicted_n if predicted_n else None,
                        'recall': tp / truth_n if truth_n else None})
    write_csv(ROOT / 'metrics_by_type.csv', metrics, list(metrics[0]))
    pending = []
    for cohort_name, cohort in [('initial_100', selection), ('reserve', reserves)]:
        for row in cohort:
            metadata = json.loads((ROOT / 'originals' / row['rcept_no'] / 'source.json').read_text(encoding='utf-8'))
            if metadata['status'] == 'unavailable':
                pending.append({'cohort': cohort_name, 'rcept_no': row['rcept_no'], 'corp_name': row['corp_name'],
                                'report_nm': row['report_nm'], 'predicted_group': row['group'],
                                'predicted_category': row['category'], 'review_status': 'pending_original',
                                'correct_label': None, 'url': metadata['main_url'], 'reason': metadata.get('error', '')})
    if pending:
        write_csv(ROOT / 'pending_originals.csv', pending, list(pending[0]))
    correct = sum(r['match'] for r in completed)
    summary = {'checked_at': datetime.now().astimezone().isoformat(), 'reviewer': manual['reviewer'],
               'target': 100, 'initial_selected': 100, 'completed': len(completed),
               'pending_initial': 100-len(completed), 'reserve_attempts': len(reserves),
               'pending_total_attempts': len(pending), 'correct': correct, 'errors': len(completed)-correct,
               'accuracy_reviewed_only': correct/len(completed) if completed else None,
               'coverage_initial': len(completed)/100, 'population_accuracy_estimated': False,
               'completed_100': len(completed) == 100, 'source_preservation': preservation,
               'api_list_calls_this_task': 0, 'original_source': 'DART public main and report/viewer pages',
               'confusion_matrix_axes': {'rows': 'independent reviewed truth', 'columns': 'existing prediction'},
               'human_approved': False}
    assert sum(sum(v.values()) for v in matrix.values()) == len(completed)
    (ROOT / 'validation.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    table = '\n'.join(f"| {r['label']} | {r['selected']} | {r['reviewed']} | {r['correct']} | {r['error_count']} | {r['pending']} |" for r in metrics)
    report = f'''# 공시 유형 원문 검수 결과

검수일: 2026-11-09. 검수자 Codex(AI), 사람 최종 승인과 별개.

**공식 본문 대조 완료 {len(completed)}/100건, 일치 {correct}건, 불일치 {len(completed)-correct}건. 완료분 일치율 {correct/len(completed):.1%}. 목표 100건 완료 여부: {'완료' if len(completed)==100 else '미완료'}.**

미확인 원문을 정답 처리하지 않았다. 최초 표본의 미완료 1건은 20240718000405(한화에어로스페이스 기재정정 증권신고서)다. 동일 제외 층의 예비 10건도 접근 실패해 완료 건수에 포함하지 않았다. 최종 확인에서 이전 성공 URL도 연결 종료되어 개별 문서만의 문제라고 단정하지 않는다. 서버/네트워크의 정확한 제한 원인은 확인하지 못했다. TLS 검증을 끄거나 API 키를 우회하지 않았다.

## 입력과 선정

실제 filings_all.csv 29,410건/고유 접수번호 29,410개, filings_selected.csv 7,954건. 사용자가 말한 7,954건은 선택된 공시 수이며 전체 목록 수와 구별한다. manifest의 downloaded_docs=0, failed_docs=0은 이번 100건 원문 대조 완료를 뜻하지 않는다.

manifest의 16개 CATEGORY_RULES와 4개 EXCLUDE_RULES가 현행 코드와 일치했다. 전체 29,410행의 분류·정규화 필드를 현행 코드로 재현한 불일치 0건이다. 이 검사는 예측 파일 무결성 확인일 뿐 검수 정답 생성에 사용하지 않았다. 현재 실행 시점의 코드 SHA-256과 원본 해시는 selection_manifest.json에 보존했다. 수집 당시 커밋을 복원했다고 주장하지 않는다.

최초 표본: 예측 유형 16개 각각 5건, 기타·제외 각각 10건. SHA256(review100-v1:접수번호) 순서로 정렬하고, 유형 내 기업 다양성 및 기타·제외의 문서 서식 다양성을 우선했다. selection.json으로 선정 목록을 고정했다. 정정본은 별도 접수번호로 포함한다. 동일 경제사건에 대한 모·자회사 신고도 고유 접수번호이므로 별개 문서이며 통계적 독립 사건이라고 가정하지 않는다.

한 건 실패 후 같은 회사·같은 제외 층의 다음 해시 순서 6건, 이어 제외 층 전체의 다음 순서 4건을 예비로 시도했다. 모두 실패했으며 최초 표본을 덮어쓰지 않았다. 예비 표본도 결과를 보고 정오답에 따라 교체하지 않았다. reserve_selection.json과 pending_originals.csv에 실패 이력을 남겼다. 목록 API 재호출은 0회다. 공개 뷰어 요청은 최초 표본 본문과 소수 실패 재시도에 한정했다.

## 검수 기준과 원문

원문 표지, 보고 기간, 정정 대상 문서, 투자·계약·자금조달·소유변동 등 실제 본문 내용을 직접 읽고 기존 문서 유형에 대조했다. 유형별 추론 메모는 body_review_notes.json에 명시했으며 분류 함수를 호출해 정답 라벨을 만들지 않았다. 표본 층을 알고 검수했으므로 엄격한 맹검이나 독립된 사람 간 일치도 검증은 아니다.

정기보고서는 유형 판단에 필요한 표지·보고기간을, 수시·지분 문서는 정정 대상 또는 거래·소유 현황을 확인했다. 모든 재무 수치를 검증한 작업은 아니다. 본문 HTML·추출 텍스트·URL·SHA-256을 originals/에 보존했다. UTF-8 및 EUC-KR 원문을 HTML 선언으로 해석하여 한글 깨짐을 보완했다. DART가 가리키는 본문의 접수번호가 선정 접수번호와 같은지 확인했으며 후속 정정본을 임의 대체하지 않았다.

## 유형별 결과

정확도는 유형별 reviewed 중 correct/ reviewed이며 보류는 분모에서 제외한다. metrics_by_type.csv에는 precision·recall도 별도 기록했다.

| 예측 유형 | 선정 | 완료 | 일치 | 오류 | 보류 |
|---|---:|---:|---:|---:|---:|
{table}

confusion_matrix.csv: 행=원문 검수 정답, 열=기존 예측. 합계 {len(completed)}건이다. 보류는 가짜 정답 라벨을 부여하지 않아 행렬에서 제외했다.

## 관측된 오류 및 주의 경계

완료 표본에서 반복 오분류는 관측되지 않았다. 이를 전체 모집단 무오류로 해석하지 않는다. 층별 5~10건의 진단 표본이고 접근 실패 편향도 있다. 다음은 관측된 오분류가 아니라 원문으로 구분한 경계 사례다.

- 시설 건설을 수주한 공급자와 자사 생산시설·선박을 매입하는 투자자를 구분했다. HMM 선박 투자와 삼성중공업 선박 공급계약은 다른 유형이다.
- 자회사 증자 신고와 모회사의 타법인 주식 취득 신고, 시설 확보 목적의 주식 취득을 구분했다. 자금 사용 목적만 보고 분류하지 않았다.
- 주식소각과 감자를 구분했고, 감자 철회 정정도 문서 유형은 증자감자로 유지했다. 사건 유효성 판단은 이번 유형 검수와 별개다.
- 합병 신고서와 합병 증권신고서, IR 개최와 잠정실적 발표, 대량보유보고와 최대주주등 소유주식 변동 서식을 구분했다.
- CR096 효력발생 안내와 CR099 정정신고서 제출 요구는 증권신고서 자체가 아니라 관련 행정문서다. 현행 제외 규칙은 증권신고서 관련 제목까지 포괄하므로 제외로 유지했다. 제외 범위를 좁히려면 별도 정책 승인 후 재평가해야 하며 이번에 기준을 바꾸지 않았다.
- 기타의 특수관계인 출자·자산양수·브랜드 내부거래, 사채 발행결과·감사보고서·주총 결과는 유사 경제내용을 포함해도 기존의 특정 결정·보고 서식과 구분했다. 경제사건 전체를 분류하는 체계로 임의 확장하지 않았다.

## 검증·보존과 남은 작업

선정 100개 접수번호 고유성, 완료 행의 실제 본문·해시·한글 디코딩, 수동 검수 메모, 지표 분모 및 혼동행렬 합계를 assertions로 검사했다. 원본 filings_all/selected·manifest, 분류 코드, 이전 인벤토리의 골든셋·채점기·CSV 등 SHA-256이 모두 일치했다. CAR 파일은 변경하지 않았다.

완료 100건을 채우려면 연결 복구 후 보류 1건 또는 동일 제외 층의 보류 예비 1건의 공식 본문을 확보해 대조해야 한다. 현재 자동으로 재수집하거나 실패 원문을 정답 처리하지 않는다. 기존 실패 로그와 99건 결과를 그대로 재사용하면 된다.
'''
    (ROOT / 'review_report.md').write_text(report, encoding='utf-8')
    print(json.dumps({k: summary[k] for k in ['completed', 'correct', 'errors', 'pending_initial', 'pending_total_attempts', 'completed_100']}))


if __name__ == '__main__':
    main()
