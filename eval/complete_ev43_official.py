"""Apply the bounded EV43 correction from preserved, re-opened DART evidence.

No collection, EDA, CAR or other question changes. Run once; revision must exist.
"""
import csv
import hashlib
import io
import json
import re
from copy import deepcopy
from pathlib import Path

import score

ROOT = Path(__file__).resolve().parents[1]
REV = ROOT / 'eval/revisions/20261113_ev43_official_completion'
OUT = ROOT / 'research/disclosure_features/event_market_review/updates_20261113_rej003_005'
DETAIL = OUT / 'ev43_official_completion'


def dump(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def apply():
    old_lines = (REV / 'before/eval/golden_set.jsonl').read_bytes().splitlines(keepends=True)
    assert (ROOT / 'eval/golden_set.jsonl').read_bytes() == b''.join(old_lines), 'Already applied or drift'
    old = json.loads(old_lines[44]); assert old['id'] == 'rej-005'
    g = deepcopy(old)
    g['question'] = '고려아연의 2024년 10월 일반공모 유상증자 결정에서 발행 예정 신주 수, 예정 발행가·조달금액 및 자금 사용목적은 무엇이었으며, 회사 공시상 철회 사유와 이후 공시 변경·제재는 무엇인가? 예정된 자금조달과 실제 조달 결과를 구분하여 설명하시오.'
    unsupported = '금융감독원은 2024-11-06 정정신고서 제출을 요구한 것으로 보도됐으나 해당 당국 원문과 상세 요구사항은 이번 검수에서 확보하지 못했다. '
    assert unsupported in g['answer']
    g['answer'] = g['answer'].replace(unsupported, '')
    g['answer'] = g['answer'].replace('회사의 공식 철회 공시는 시장·주주의 우려와 정정 요구 등을 고려했다고 설명하며', '회사의 공식 철회 공시는 주주·시장 의견, 투자자 우려 및 일반공모 유상증자에 대한 정정 요구 등 제반 여건을 종합적으로 고려했다고 설명하며')
    g['verified'] = True
    g['verified_by'] = 'AI 공식 DART 저장 원문 및 공식 본문 재열람 대조; 사람 최종 검토와 별도'
    g['verified_date'] = '2026-11-13'
    g['verification_reason'] = None
    g['verification_scope'] = 'B안: 공식 발행계획·회사 공시상 철회사유·철회·실제 조달결과의 도출·후속 제재. 금감원 요구서의 결정/공개일·상세 사유·효력 변화는 필수 정답에서 제외.'
    g['unverified_supplement'] = {
        'claim': '2024-11-06 금융감독원 정정신고서 제출요구의 당국 원문',
        'status': 'REGULATOR_ORIGINAL_NOT_OBTAINED',
        'regulator_document_id': None,
        'decision_date': None, 'official_publication_date': None,
        'detailed_reasons': None, 'registration_effect_change': None,
        'secondary_reported_date': '2024-11-06',
        'excluded_from_required_answer': True,
        'distinction': '회사 철회 공시의 정정 요구 언급은 직접 확인. 당국 원문의 날짜·상세 사유·법적 효력은 검증하지 못함.'
    }
    g['must_cite'].append('20241211800806')
    g['answer_key'] += ['6.5', '6,500만원', '7.5']
    g['derivation'] = '3,732,650×670,000=2,500,875,500,000원=135,052,488,000+2,300,000,000,000+65,823,012,000. 3,732,650÷20,703,283×100≈18.03%. 실제 조달액 0원은 12/3~4 청약·12/6 납입 예정 이전인 11/13에 예정 일반공모 전체를 철회한 사실에서 도출하며, 원문의 현금흐름 0원 직접 기재가 아님.'
    g['note'] = old['note'] + ' EV43 보완: 당국 상세 요구서와 회사의 철회 설명을 구분. 수정 전 질문·정답·규칙은 20261113_ev43_official_completion revision에 보존.'
    lines = old_lines.copy()
    ending = b'\r\n' if lines[44].endswith(b'\r\n') else b'\n'
    lines[44] = json.dumps(g, ensure_ascii=False).encode('utf-8') + ending
    (ROOT / 'eval/golden_set.jsonl').write_bytes(b''.join(lines))

    rule_path = ROOT / 'eval/scoring_rules.json'
    rules = json.loads(rule_path.read_text(encoding='utf-8'))
    prior_rule = deepcopy(rules['items']['rej-005'])
    rule = deepcopy(prior_rule)
    rule['fingerprint'] = score.rubric_fingerprint(g)
    rule['required_relations'] = '일반공모 발행계획: 신주·예정가·예정총액·세 용도 금액; 회사 공시상 철회사유; 11/13 철회·11/14 문구추가; 실제 조달 0원(일정·철회에서 도출); 철회 제재 6.5점/6,500만원·총7.5점 구분. 당국 상세 요구 사유·날짜·효력 변화 제외.'
    rule['accepted_answers'] = [g['answer'], '공시 기준으로 정리하면 다음과 같습니다. ' + g['answer']]
    rule['basis'] = '사용자 B안에 따른 공식 검증 범위 조정. 8개 DART 본문 재열람 및 보존 원문 대조. 중요성 YES와 사람 최종 PENDING은 별도.'
    rules['items']['rej-005'] = rule
    dump(rule_path, rules)

    def row_update(name, changes):
        path = OUT / name
        rows = path.read_bytes().splitlines(keepends=True)
        header = next(csv.reader([rows[0].decode('utf-8-sig')]))
        count = 0
        for i, raw in enumerate(rows[1:], 1):
            vals = next(csv.reader([raw.decode('utf-8')]))
            row = dict(zip(header, vals))
            if row.get('event_id') != 'EV43': continue
            row.update(changes)
            stream = io.StringIO(newline='')
            csv.writer(stream, lineterminator='\r\n' if raw.endswith(b'\r\n') else '\n').writerow([row[k] for k in header])
            rows[i] = stream.getvalue().encode('utf-8'); count += 1
        assert count == 1, (name, count)
        path.write_bytes(b''.join(rows))

    row_update('event_registry_additions.csv', {'event_description': g['question']})
    row_update('question_importance_approvals.csv', {'source_verified': 'true'})
    row_update('event_market_review.csv', {
        'fact_verification_status': 'CORE_OFFICIAL_CHECKED_BOUNDED_QUESTION',
        'unresolved_issues': '금감원 요구서 원문·접수번호·결정/공개일·상세 사유·효력 변화 미확보. 회사 철회 공시의 정정요구 언급과 구분하고 필수 정답에서 제외. 보조 시장 관측의 KRX 정규장/조정 기준 미확정은 유지.'
    })
    patch = json.loads((ROOT / 'eval/revisions/20261113_review_4345/replacements.json').read_text(encoding='utf-8'))['rej-005']
    patch.update(golden=g, rule=rule, prior_golden=old, prior_rule=prior_rule)
    dump(REV / 'replacement.json', patch)
    dump(DETAIL / 'before_after.json', {'before': {'question': old['question'], 'answer': old['answer'], 'verified': old['verified']}, 'after': {'question': g['question'], 'answer': g['answer'], 'verified': g['verified']}, 'basis': g['verification_scope']})


def seal():
    hashes = json.loads((REV / 'before_hashes.json').read_text(encoding='utf-8'))
    ledger = {}
    for name, old_hash in hashes.items():
        p = ROOT / name
        assert p.exists(), ('Unexpected deletion', name)
        new_hash = hashlib.sha256(p.read_bytes()).hexdigest()
        if old_hash == new_hash: continue
        backup = REV / 'before' / name
        assert backup.exists(), ('No before backup', name)
        assert hashlib.sha256(backup.read_bytes()).hexdigest() == old_hash
        ledger[name] = {'before_sha256': old_hash, 'after_sha256': new_hash}
    dump(REV / 'authorized_changes.json', ledger)
    print('Authorized existing files:', len(ledger))


if __name__ == '__main__':
    import sys
    if sys.argv[1:] == ['--seal']: seal()
    else: apply()
