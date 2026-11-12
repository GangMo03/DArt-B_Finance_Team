"""Apply one explicit body-review decision; retain all previous 99 decisions."""
import csv
import hashlib
import json
from pathlib import Path
from datetime import datetime

HERE = Path(__file__).resolve().parent
ROOT = HERE / 'review_100'


def dump(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def output_csv(path, rows, fields):
    with path.open('w', encoding='utf-8-sig', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def main():
    baseline = json.loads((ROOT / 'classification_review.json').read_text(encoding='utf-8'))
    pointer = json.loads((ROOT / 'document_api/latest_run.json').read_text(encoding='utf-8'))
    status_path = Path(pointer['status_file'])
    state = json.loads(status_path.read_text(encoding='utf-8'))
    attempt = next(a for a in state['attempts'] if a['status'] == 'zip_saved_pending_review')
    assert attempt['rcept_no'] == '20240718000405' and not attempt['is_reserve']
    archive = Path(attempt['zip_file'])
    assert hashlib.sha256(archive.read_bytes()).hexdigest() == attempt['sha256']
    text_path = Path(attempt['members'][0]['text_file'])
    text = text_path.read_text(encoding='utf-8')
    # These assertions corroborate the recorded manual reading; no title classifier is used.
    assert text.startswith('증권신고서(분할)') and '한화에어로스페이스' in text[:150]
    assert '2024년 07월 18일' in text[:300] and '정정대상 공시서류 : 증권신고서' in text[:300]
    decision = {
        'rcept_no': '20240718000405', 'review_id': 'CR100',
        'correct_group': '제외', 'correct_category': '', 'reviewer': 'Codex (AI; 사람 최종 승인과 별개)',
        'reviewed_at': datetime.now().astimezone().isoformat(),
        'judgment_basis': 'ZIP 내 20240718000405.xml의 문서명이 증권신고서(분할)이고 회사는 한화에어로스페이스이다. 2024-07-18 정정신고의 정정대상은 증권신고서, 최초제출일은 2024-06-28이며 분할 일정·신설회사 정관 등의 기재정정을 담고 있다. 회사분할결정 주요사항보고서가 아닌 증권신고서 정정이므로 기존 증권신고서 제외 범위에 해당한다.',
        'locator': 'XML 문서명 및 회사명; 정정신고 표지 1~3항·제출이력·정정사항',
        'evidence_excerpt': text[:600], 'zip_sha256': attempt['sha256'],
        'xml_sha256': attempt['members'][0]['xml_sha256'], 'zip_member': '20240718000405.xml',
        'zip_file': str(archive.relative_to(ROOT)), 'text_file': str(text_path.relative_to(ROOT)),
        'official_url': attempt['original_viewer_url'], 'api_endpoint': state['endpoint'],
        'api_calls': state['api_calls'], 'replacement': None,
        'independent_method': 'Official XML body read directly; no classify_filing call; exclusion document family distinguished from corporate split decision.'
    }
    dump(ROOT / 'document_api/last_item_decision.json', decision)
    last = dict(baseline[-1])
    assert last['rcept_no'] == decision['rcept_no']
    last.update({'review_status': 'completed', 'correct_group': '제외', 'correct_category': '',
                 'match': last['predicted_group']=='제외' and last['predicted_category']=='',
                 'judgment_basis': decision['judgment_basis'], 'error_reason': '',
                 'body_url': last['official_url'], 'body_file': decision['zip_file'],
                 'body_sha256': decision['zip_sha256'], 'evidence_excerpt': decision['evidence_excerpt'],
                 'source_kind': 'OpenDART_document_zip', 'text_file': decision['text_file'],
                 'zip_member': decision['zip_member'], 'xml_sha256': decision['xml_sha256']})
    final = baseline[:-1] + [last]
    assert final[:99] == baseline[:99]
    assert len(final) == len({r['rcept_no'] for r in final}) == 100
    assert all(r['review_status']=='completed' for r in final)
    dump(ROOT / 'classification_review_final.json', final)
    fields = list(last)
    output_csv(ROOT / 'classification_review_final.csv', final, fields)
    manifest = json.loads((HERE / 'collection_data/manifest.json').read_text(encoding='utf-8'))
    label = lambda g,c: g+('/'+c if c else '')
    labels = [label(g,c) for g,c,_ in manifest['category_rules']] + ['기타','제외']
    matrix = {truth: {pred: 0 for pred in labels} for truth in labels}
    for row in final:
        matrix[label(row['correct_group'],row['correct_category'])][label(row['predicted_group'],row['predicted_category'])] += 1
    output_csv(ROOT / 'confusion_matrix_final.csv', [{'truth_label': t, **matrix[t]} for t in labels], ['truth_label']+labels)
    metrics = []
    for item in labels:
        predicted = sum(matrix[t][item] for t in labels)
        actual = sum(matrix[item].values())
        tp = matrix[item][item]
        metrics.append({'label': item, 'predicted_count': predicted, 'truth_count': actual, 'correct': tp,
                        'error_count_within_prediction': predicted-tp, 'precision': tp/predicted if predicted else None,
                        'recall': tp/actual if actual else None})
    output_csv(ROOT / 'metrics_by_type_final.csv', metrics, list(metrics[0]))
    mismatches = sum(not r['match'] for r in final)
    summary = {'total':100,'completed':100,'pending':0,'correct':100-mismatches,'mismatches':mismatches,
               'accuracy':(100-mismatches)/100,'mismatch_rate':mismatches/100,
               'over_10_percent':mismatches/100>0.10,'rule_change_required_by_threshold':mismatches/100>0.10,
               'first_99_decisions_unchanged': final[:99]==baseline[:99], 'replacement':None,
               'final_100_metrics_confirmed':True, 'api_calls_this_completion':state['api_calls'],
               'note':'Stratified AI-reviewed diagnostic sample; not population accuracy or human approval.'}
    assert sum(sum(r.values()) for r in matrix.values()) == 100
    dump(ROOT / 'completion_final.json', summary)
    state['review_complete'] = True
    state['status'] = 'independent_review_completed'
    state['decision_file'] = 'last_item_decision.json'
    dump(status_path, state)
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == '__main__':
    main()
