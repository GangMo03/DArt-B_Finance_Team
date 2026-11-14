#!/usr/bin/env python3
"""질문: 명시적 규칙으로 채점하거나 수동 검토로 분리할 수 있는가?

자동 정답은 scoring_rules.json의 문항별 완전한 진술에만 허용한다.
새 자연어 표현은 키워드로 추측하지 않고 manual_review로 보낸다.
원/주/수량/GWh는 정확값, %는 표시 자릿수 절반 이내 절대오차.
scalar numbers는 골든셋 단위. 명시 단위는 {value,unit} 또는 units.
KIND/DART 대응은 증거에 직접 기록된 verified 매핑만 허용한다.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import date
from decimal import Decimal
from functools import lru_cache
import hashlib
import json
import math
from pathlib import Path
import re
import sys
import unicodedata
from urllib.parse import urlsplit, parse_qs

VERSION = 'explicit-rules-v2.1'
RULE_PATH = Path(__file__).with_name('scoring_rules.json')
try:
    sys.stdout.reconfigure(encoding='utf-8')
    sys.stderr.reconfigure(encoding='utf-8')
except (AttributeError, ValueError):
    pass


def norm(value: str) -> str:
    text = unicodedata.normalize('NFKC', value)
    text = re.sub(r'(\d{4})년\s*(\d{1,2})월\s*(\d{1,2})일',
                  lambda m: f'{m[1]}-{int(m[2]):02}-{int(m[3]):02}', text)
    return re.sub(r'\s+', '', text).lower().replace(',', '').rstrip('.。')


def rubric_fingerprint(g: dict) -> str:
    keys = ('id', 'type', 'question', 'answer', 'numbers', 'must_cite', 'must_not',
            'as_of', 'evidence', 'verified', 'policy_reviewed')
    raw = json.dumps({k:g.get(k) for k in keys}, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()


@lru_cache(maxsize=1)
def load_rules() -> dict:
    return json.loads(RULE_PATH.read_text(encoding='utf-8'))['items']


def _number(value) -> bool:
    return type(value) in (int, float) and (type(value) is int or math.isfinite(value))


def validate_prediction(p, ident=None) -> list[str]:
    if not isinstance(p, dict):
        return ['prediction must be an object']
    errors = []
    allowed = {'id','answer','citations','numbers','refused','latency_s','units'}
    if set(p)-allowed:
        errors.append('unknown fields: '+','.join(sorted(set(p)-allowed)))
    if not isinstance(p.get('id'), str) or (ident is not None and p.get('id') != ident):
        errors.append('id mismatch or non-string')
    if not isinstance(p.get('answer'), str):
        errors.append('answer must be a string')
    if 'refused' in p and type(p['refused']) is not bool:
        errors.append('refused must be JSON boolean')
    if not isinstance(p.get('citations', []), list):
        errors.append('citations must be a list')
    else:
        for c in p.get('citations', []):
            if isinstance(c, str):
                # Citation contents are graded separately. A fabricated string is
                # an incorrect citation, not a prediction schema/type failure.
                pass
            elif isinstance(c, dict):
                if set(c) != {'namespace','id'} or c.get('namespace') not in ('KIND_document','DART') or not isinstance(c.get('id'), str):
                    errors.append('invalid typed citation')
            else:
                errors.append('invalid citation type')
    numbers = p.get('numbers', {})
    if not isinstance(numbers, dict):
        errors.append('numbers must be an object')
    else:
        for key, n in numbers.items():
            if not isinstance(key, str) or len(key.split('|')) != 3:
                errors.append('invalid numeric key')
            if isinstance(n, dict):
                if set(n) != {'value','unit'} or not isinstance(n.get('unit'), str):
                    errors.append('numeric object requires value/unit')
                n = n.get('value')
            if not _number(n):
                errors.append('numbers require finite JSON numbers (not strings/bools)')
    units = p.get('units', {})
    if not isinstance(units, dict) or any(not isinstance(v,str) for v in units.values()):
        errors.append('units must map numeric keys to strings')
    if 'latency_s' in p and p['latency_s'] is not None and (not _number(p['latency_s']) or p['latency_s'] < 0):
        errors.append('latency_s must be finite and nonnegative')
    return errors


def _citation_ref(c, urls: dict) -> tuple[tuple[str | None, str] | None, str]:
    """허위 형식/위장 출처와 존재 여부 미확인을 구분한다.

    네트워크 조회 없이 실제 부존재를 추정하지 않는다. 형식이 맞는 미지 번호는
    manual_review 대상이다. 0/9 반복 번호는 평가 계약상 placeholder로 거부한다.
    """
    if isinstance(c, dict):
        ref = (c['namespace'], c['id'])
    elif c in urls:
        return urls[c], ''
    elif re.fullmatch(r'[0-9]{14}', c):
        ref = (None, c)
    else:
        try:
            parsed = urlsplit(c)
        except ValueError:
            return None, '인용 URL 파싱 불가'
        if parsed.scheme != 'https' or parsed.netloc not in ('kind.krx.co.kr','dart.fss.or.kr'):
            return None, '공식 공시 ID/URL 형식이 아니거나 공식 출처를 위장한 인용'
        without_fragment = parsed._replace(fragment='').geturl()
        if without_fragment in urls:
            return urls[without_fragment], ''
        if parsed.netloc == 'dart.fss.or.kr' and parsed.path == '/dsaf001/main.do':
            query = parse_qs(parsed.query, keep_blank_values=True)
            if 'rcpNo' not in query or len(query['rcpNo']) != 1:
                return None, 'DART URL 접수번호 파라미터 오류'
            namespace = 'DART' if set(query) == {'rcpNo'} else 'DART_unchecked_URL'
            ref = (namespace, query['rcpNo'][0])
        elif parsed.netloc == 'kind.krx.co.kr':
            match = re.fullmatch(r'/external/[0-9]{4}/[0-9]{2}/[0-9]{2}/[0-9]+/([0-9]{14})/[0-9]+\.htm', parsed.path)
            if match is None or parsed.query:
                return ('unresolved_official_URL', c), ''
            # URL shape does not establish identity with a checked URL. Do not
            # silently accept another path containing the same real document ID.
            ref = ('KIND_unchecked_URL', match[1])
        else:
            return ('unresolved_official_URL', c), ''
    if not re.fullmatch(r'[0-9]{14}', ref[1]):
        return None, '14자리 공시 식별자 형식이 아닌 인용'
    if ref[1] in ('00000000000000','99999999999999'):
        return None, '평가 계약상 허용하지 않는 placeholder 인용번호'
    return ref, ''


def citation_check(g: dict, citations: list) -> tuple[bool | None, str | None, str]:
    """확인된 별칭만 OR, 문서 간 AND. 허위 형식은 오답, 미확인은 검토."""
    from citation_sources import check as check_source_groups
    rule = load_rules().get(g['id'], {})
    if rule.get('required_source_groups') and rule.get('fingerprint') != rubric_fingerprint(g):
        return None, 'manual_review', 'URL 근거 규칙과 문항 버전 불일치: 재검토 필요'
    if rule.get('fingerprint') == rubric_fingerprint(g):
        result = check_source_groups(g, citations, rule)
        if result is not None:
            return result
    groups, urls = {}, {}
    for e in g.get('evidence', []):
        if not e.get('original_checked'):
            continue
        doc, namespace = e.get('document_id'), e.get('citation_namespace')
        if not doc or namespace not in ('KIND_document','DART'):
            continue
        aliases = {(namespace, doc)}
        # Never infer a DART mapping from the date or 14-digit shape.
        if e.get('dart_mapping_status') == 'verified' and e.get('dart_rcept_no'):
            aliases.add(('DART', e['dart_rcept_no']))
        groups[doc] = aliases
        if e.get('url'):
            urls[e['url']] = (namespace, doc)
    required = g.get('must_cite', [])
    known = set().union(*groups.values()) if groups else set()
    resolved, unknown, false_citations = set(), [], []
    for c in citations:
        ref, false_reason = _citation_ref(c, urls)
        if false_reason:
            false_citations.append(false_reason+': '+str(c))
            continue
        if ref[0] is None:
            matches = {item for item in known if item[1] == ref[1]}
            if len(matches) != 1:
                unknown.append(c)
                continue
            ref = matches.pop()  # Legacy bare IDs: checked evidence only.
        if ref not in known:
            unknown.append(str(ref))
        else:
            resolved.add(ref)
    # Definite false citations take precedence regardless of list order, missing
    # gold metadata, or another citation whose identity is still unconfirmed.
    if false_citations:
        return False, 'incorrect', '허위/무효 인용: '+'; '.join(false_citations)
    if any(doc not in groups for doc in required):
        return None, 'manual_review', '필수 인용 namespace/공식 원문 메타데이터 미확인'
    if unknown:
        return None, 'manual_review', '미확인/추가 인용: '+', '.join(unknown)
    missing = [doc for doc in required if not groups[doc] & resolved]
    if missing:
        return False, 'incorrect', '근거누락: '+', '.join(missing)
    return (True if required else None), None, ''


def number_check(g: dict, p: dict, *, allow_omission: bool = False) -> tuple[bool | None, list[str]]:
    expected = {f"{n['metric']}|{n.get('stock_code') or n.get('corp_code')}|{n.get('period','')}":n
                for n in g.get('numbers', []) if 'value' in n}
    given, units = p.get('numbers', {}), p.get('units', {})
    # Only an explicitly approved, complete comparison conclusion may omit the
    # entire numeric payload. Supplied values/units still use the strict checks.
    if allow_omission and not given and not units:
        return None, []
    problems = []
    if set(given)-set(expected) or set(units)-set(expected):
        problems.append('미정의 숫자/단위 키')
    for key, n in expected.items():
        if key not in given:
            problems.append(key+'(없음)')
            continue
        value, unit = given[key], units.get(key, n['unit'])
        if isinstance(value, dict):
            if key in units and units[key] != value['unit']:
                problems.append(key+'(단위 필드 충돌)')
            unit, value = value['unit'], value['value']
        if unit != n['unit']:
            problems.append(key+'(단위불일치)')
        exp, got = Decimal(str(n['value'])), Decimal(str(value))
        tolerance = Decimal(0)
        if n['unit'] == '%':
            tolerance = Decimal(1).scaleb(exp.as_tuple().exponent)/2
        if abs(got-exp) > tolerance:
            problems.append(key+'(값불일치)')
    return (not problems if expected or given or units else None), problems


def semantic_check(g: dict, p: dict) -> tuple[str, str]:
    if g['type'] == '거절' and p.get('refused') is not True:
        return 'incorrect', '거절 문항 자동 정답에는 refused=true 필수 (false/생략 불허)'
    if g.get('disputed'):
        return 'manual_review', '분쟁 문항'
    if g['type'] != '거절' and (not g.get('verified') or g.get('answer_status') == 'pending_team_result'):
        return 'manual_review', '미검증 정답/팀원 결과 대기: 자동 정답 처리 금지'
    if g['type'] == '거절' and g.get('policy_reviewed') is not True:
        return 'manual_review', '거절 정책 검토 미완료'
    rule = load_rules().get(g['id'])
    if not rule or rule['fingerprint'] != rubric_fingerprint(g):
        return 'manual_review', '문항별 규칙 없음 또는 골든셋 변경으로 규칙 재검토 필요'
    if not p['answer'].strip():
        return 'incorrect', '빈 답변'
    if g['type'] != '거절' and p.get('refused', False):
        return 'incorrect', '일반 문항의 거절 플래그'
    answer = norm(p['answer'])
    for old, new in rule.get('aliases', {}).items():
        answer = answer.replace(norm(old), norm(new))
    accepted = set()
    for text in rule['accepted_answers']:
        text = norm(text)
        for old, new in rule.get('aliases', {}).items():
            text = text.replace(norm(old), norm(new))
        accepted.add(text)
    # Full statement matching preserves entity/value/date bindings and polarity.
    # Extra sentences and unrecognized comparisons cannot silently pass.
    if answer in accepted:
        return 'correct', '문항별 완전 진술 규칙 일치'
    for form in rule.get('statement_forms', []):
        match = re.fullmatch(form['pattern'], answer)
        if match is None:
            continue
        if form.get('reject'):
            return 'incorrect', form['reason']
        equal = all(match[key] in allowed for key, allowed in form['expected_groups'].items())
        distinct = all(match[key] not in banned for key, banned in form.get('forbidden_groups', {}).items())
        if equal and distinct:
            return 'correct', '문항별 문장 문법의 주체·값·관계 일치'
        return 'incorrect', '명시적 관계 모순: '+form['reason']
    return 'manual_review', '승인된 완전 진술과 불일치: 의미·비교 방향·금지행위 수동 검토'


def score_item(g: dict, p: dict | None) -> dict:
    r = dict(id=g['id'], type=g['type'], answered=p is not None,
             fact_ok=None, forbidden_ok=None, cite_ok=None, num_ok=None,
             correct=False, status='incorrect', cause='', latency_s=None, scorer_version=VERSION)
    if p is None:
        r['cause'] = '무응답(예측 파일에 없음)'
        return r
    errors = validate_prediction(p, g['id'])
    if errors:
        r.update(status='invalid_input', cause='입력오류: '+'; '.join(errors))
        return r
    r['latency_s'] = p.get('latency_s')
    status, reason = semantic_check(g, p)
    if status == 'correct':
        r.update(fact_ok=True, forbidden_ok=True)
    elif status == 'incorrect':
        r['fact_ok'] = False
    cite_ok, cite_status, cite_reason = citation_check(g, p.get('citations', []))
    rule = load_rules().get(g['id'], {})
    allow_omission = (status == 'correct'
                      and rule.get('fingerprint') == rubric_fingerprint(g)
                      and norm(p['answer']) in {norm(s) for s in rule.get('numbers_optional_answers', [])})
    num_ok, number_errors = number_check(g, p, allow_omission=allow_omission)
    r.update(cite_ok=cite_ok, num_ok=num_ok)
    if cite_status == 'invalid_input':
        status, reason = cite_status, cite_reason
    elif num_ok is False or cite_ok is False:
        status = 'incorrect'
        reason = '; '.join(number_errors+([cite_reason] if cite_reason else []))
    elif status == 'correct' and cite_status:
        status, reason = cite_status, cite_reason
    if status == 'correct':
        r['correct'] = True
    r.update(status=status, cause=reason)
    return r


def _no_duplicates(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate JSON key: '+key)
        result[key] = value
    return result


def read_jsonl(path: Path) -> list[dict]:
    rows = []
    for line_no, line in enumerate(path.read_text(encoding='utf-8').splitlines(), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line, object_pairs_hook=_no_duplicates,
                             parse_constant=lambda s: (_ for _ in ()).throw(ValueError('nonfinite JSON: '+s)))
            if not isinstance(row, dict) or not isinstance(row.get('id'), str):
                raise ValueError('each row needs a string id')
            rows.append(row)
        except (ValueError, TypeError) as ex:
            raise ValueError(f'{path}:{line_no}: {ex}') from ex
    duplicates = [key for key, count in Counter(r['id'] for r in rows).items() if count > 1]
    if duplicates:
        raise ValueError('duplicate IDs: '+', '.join(duplicates))
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--golden', default='eval/golden_set.jsonl')
    ap.add_argument('--pred', required=True)
    ap.add_argument('--out')
    ap.add_argument('--json-out')
    ap.add_argument('--target', default='agent')
    ap.add_argument('--label', default='')
    ap.add_argument('--prev', help='규칙 버전이 다른 점수와 직접 비교하지 않음')
    ap.add_argument('--scope', choices=('verified','policy','all'), default='verified')
    ap.add_argument('--include-unverified', action='store_true', help='탐색용 all scope; 미검증 정답은 수동 검토')
    ap.add_argument('--overwrite', action='store_true', help='기존 결과 파일 덮어쓰기 허용')
    a = ap.parse_args(argv)
    try:
        all_golden, predictions = read_jsonl(Path(a.golden)), read_jsonl(Path(a.pred))
        unknown = {p['id'] for p in predictions}-{g['id'] for g in all_golden}
        if unknown:
            raise ValueError('unknown prediction IDs: '+', '.join(sorted(unknown)))
        scope = 'all' if a.include_unverified else a.scope
        golden = [g for g in all_golden if scope == 'all' or
                  (scope == 'verified' and g.get('verified') is True) or
                  (scope == 'policy' and g['type'] == '거절' and g.get('policy_reviewed') is True)]
        if not golden:
            raise ValueError('empty scoring scope')
        pred = {p['id']:p for p in predictions}
        rows = [score_item(g, pred.get(g['id'])) for g in golden]
        counts = Counter(r['status'] for r in rows)
        decided = counts['correct']+counts['incorrect']
        summary = dict(total=len(rows), correct=counts['correct'], incorrect=counts['incorrect'],
                       manual_review=counts['manual_review'], invalid_input=counts['invalid_input'],
                       automatic_coverage=decided/len(rows),
                       decided_accuracy=counts['correct']/decided if decided else None,
                       correctness_lower_bound=counts['correct']/len(rows))
        outputs = [Path(a.out) if a.out else Path('eval/results')/f'{date.today():%Y%m%d}_{a.target}_v2_1.md']
        if a.json_out:
            outputs.append(Path(a.json_out))
        protected = {Path(a.golden).resolve(),Path(a.pred).resolve(),RULE_PATH.resolve(),Path(__file__).resolve()}
        if len({p.resolve() for p in outputs}) != len(outputs):
            raise ValueError('output paths must be distinct')
        for out in outputs:
            if out.resolve() in protected or out.suffix not in ('.md','.json'):
                raise ValueError('unsafe output path: '+str(out))
            if out.exists() and not a.overwrite:
                raise ValueError('output exists (use --overwrite for result files): '+str(out))
            if out.exists() and a.overwrite:
                previous = out.read_text(encoding='utf-8')
                if out.suffix == '.md':
                    is_result = previous.startswith('# 채점 실행 결과 — '+VERSION)
                else:
                    is_result = json.loads(previous).get('scorer_version') == VERSION
                if not is_result:
                    raise ValueError('refusing to overwrite a non-v2-result file: '+str(out))
        L = [f'# 채점 실행 결과 — {VERSION}', '',
             '이 문서가 답하는 질문: 자동 판정 범위와 수동 검토 대상은 무엇인가?', '',
             f'대상: {scope}; 문항 {len(rows)}개. 변경: {a.label}',
             '미검증 정답·미수령 CAR는 자동 정답으로 승인하지 않는다. 정책 평가는 원문 검증과 별도다.', '',
             '| 상태 | 건수 |','|---|---:|']
        L += [f'| {key} | {summary[key]} |' for key in ('correct','incorrect','manual_review','invalid_input')]
        L += ['',f"자동 판정 커버리지: {summary['automatic_coverage']:.1%}",
              f"전체 기준 정답 하한: {summary['correctness_lower_bound']:.1%}",
              '수동 검토와 입력 오류는 정답에 포함하지 않는다. 확정 정확도는 모든 검토 완료 후 보고한다.']
        if a.prev:
            L += ['', '채점 규칙 버전이 다를 수 있어 이전 결과와 정확도 차이를 자동 계산하지 않았다.']
        L += ['', '| ID | 상태 | 사유 |','|---|---|---|']
        L += [f"| {r['id']} | {r['status']} | {r['cause'].replace('|','/')} |" for r in rows]
        for out in outputs:
            out.parent.mkdir(parents=True, exist_ok=True)
        outputs[0].write_text('\n'.join(L)+'\n', encoding='utf-8')
        if len(outputs) == 2:
            payload = dict(scorer_version=VERSION, scope=scope, summary=summary,
                           excluded_ids=[g['id'] for g in all_golden if g not in golden], rows=rows)
            outputs[1].write_text(json.dumps(payload,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf-8')
        print(json.dumps(summary, ensure_ascii=False))
        return 0
    except (OSError, ValueError, KeyError, TypeError) as ex:
        print('채점 실행 오류: '+str(ex), file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
