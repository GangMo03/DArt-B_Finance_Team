"""Apply only the reviewed EV13/EV26/EV27 source supplement. No network or CAR."""
import csv
from copy import deepcopy
import hashlib
import json
import re
from pathlib import Path
import score
from close_three_revision import ROOT, REV

OUT = ROOT / 'research/disclosure_features/event_market_review/closing_20261113_num013_list001_002'
IDS = ('num-013', 'list-001', 'list-002')


def dump(p, obj):
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def table(name, rows):
    with (OUT / name).open('w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, list(dict.fromkeys(k for row in rows for k in row)))
        w.writeheader(); w.writerows(rows)


def evidence(g, name, date, title, finding, namespace=None):
    d = json.loads((OUT / 'sources' / (name + '.json')).read_text(encoding='utf-8'))
    f = ROOT / d['file']
    assert hashlib.sha256(f.read_bytes()).hexdigest() == d['sha256']
    ident = g['event_ids'][0] + '-CLOSE-' + name
    ns = namespace or d['citation_namespace']
    e = dict(event_id=g['event_ids'][0], information_id=ident,
             company={'EV13':'HMM', 'EV26':'카카오', 'EV27':'삼성물산'}[g['event_ids'][0]],
             published_date=date, title=title, url=d['url'], body_url=d.get('viewer_url', d['url']),
             document_id=d.get('document_id'), citation_namespace=ns,
             dart_rcept_no=d.get('document_id') if ns == 'DART' else None,
             dart_mapping_status='native receipt only; no KIND/DART alias asserted',
             original_checked=True, checked_date='2026-11-13',
             checked_by='Codex: source body read; human final approval not implied',
             locator=d.get('section_title', title), checked_finding=finding,
             source_snapshot='../' + d['file'], source_sha256=d['sha256'],
             verification_scope='ONLY_CHECKED_FINDING; source grade retained')
    g['evidence'].append(e)
    g['information_ids'].append(ident)
    return e


def apply():
    assert not (REV / 'replacements.json').exists(), 'Already applied; do not overwrite revision'
    raw = (ROOT / 'eval/golden_set.jsonl').read_bytes().splitlines(keepends=True)
    oldrules = json.loads((ROOT / 'eval/scoring_rules.json').read_text(encoding='utf-8'))
    rules = deepcopy(oldrules)
    patches = {}
    facts = []
    for index, line in enumerate(raw):
        old = json.loads(line)
        if old['id'] not in IDS:
            continue
        g = deepcopy(old); ident = g['id']; event = g['event_ids'][0]
        if ident == 'num-013':
            # Do not discard the economically relevant reported-estimate comparison
            # merely to increase the count of officially verified questions.
            g['answer'] = ('7월 8일 보도상 약 4조원은 미확정 추정치이며, 9월 8일 확정 공시금액은 4,697,159,508,000원이다. '
                '공식 공시상 상대방은 Vale International SA이고 전체 계약기간은 2030-04-01부터 2056-10-31까지다. '
                'HMM이 제공한 9월 8일 배포 보도자료는 신규 벌크선 8척과 척당 25년, 2030년부터 순차 인도를 설명한다. '
                '운송 수행과 수익 발생은 향후 예정이며, 전체 계약금액은 장기 운송수익 총액이지 당해연도 매출이나 이익이 아니다.')
            g['verified'] = g['source_verified'] = False
            g['verification_reason'] = ('DART에서 상대방·4,697,159,508,000원·2030-04-01~2056-10-31·장기 총매출·최대5년 연장 옵션을 직접 확인. '
                'HMM 제공 Newswire 배포문에서 벌크선8척·척당25년·2030년 순차 인도 확인. '
                '그러나 질문의 7월8일 약4조원 예상액은 저장된 매일경제/다음 전재 보도에만 존재하며 공식 정답 요소로 검증되지 않음. '
                '회사 직접 호스팅 원문도 미확보. 보도 추정과 확정액 비교를 삭제하지 않고 전체 verified=false 유지.')
            g['unresolved_issues'] = g['verification_reason']
            for e in g['evidence']:
                if e.get('citation_namespace') == 'MEDIA_SYNDICATION':
                    e['checked_by'] = 'Codex: stored media syndication read; NOT an official source'
            evidence(g, '20260709800131', '2026-07-09', '풍문 또는 보도에 대한 해명(미확정)', '계약체결 여부 등 구체적 사항 미확정; 보도 발생일은 공시 본문상7월9일(신문), 온라인 기사7월8일과 구분')
            evidence(g, '20260908800128', '2026-09-08', '단일판매ㆍ공급계약 체결', 'Vale International SA; 4,697,159,508,000원; 43.13%; 2030-04-01~2056-10-31; 9월7일 계약; 최대5년 연장 옵션은 추가 선박 아님')
            evidence(g, '20260624800682', '2026-06-24', '신규시설투자등', '벌크선8척 및 가스선2척의 별도 건조 투자; 가스선2척을 Vale 운송8척에 합산하지 않음')
            evidence(g, 'hmm_company_release_distributed', '2026-09-08', 'HMM 제공 회사 보도자료의 Newswire 배포본', '회사 제공 표기; 15:25 배포; 벌크선8척·척당25년·2030년 순차 인도. 회사 직접 사이트나 DART 본문으로 둔갑시키지 않음', 'COMPANY_RELEASE_DISTRIBUTOR')
            negatives = [g['answer'].replace('벌크선 8척', '벌크선 10척'), g['answer'].replace('척당 25년', '전체 25년'), g['answer'].replace('미확정 추정치', '확정 계약금액'), g['answer'] + ' 옵션 가스선 2척도 확정 운송물량에 합산한다.']
            facts.extend([
                dict(item_id=ident, element='7월 보도 예상 약4조원', source='https://v.daum.net/v/20260708174802533', result='MEDIA_ONLY_NOT_OFFICIALLY_VERIFIED', unresolved='공식 자료가 이 보도 추정액을 확인하지 않음; 질문의 비교 의미를 보존하여 미검증 유지'),
                dict(item_id=ident, element='금액·상대방·전체 계약기간', source='20260908800128', result='DART_BODY_CONFIRMED', unresolved='장기 총매출; 인도·운항 일정에 따라 변경 가능; 실제 완료 아님'),
                dict(item_id=ident, element='8월7일 후속 해명', source='20260807800131', result='DART_BODY_CONFIRMED', unresolved='일부 세부사항 협의 중인 미확정 재공시; 9월8일 확정과 구분'),
                dict(item_id=ident, element='8척·척당25년·2030년 순차인도', source='https://www.newswire.co.kr/newsRead.php?no=1042111', result='COMPANY_ISSUED_DISTRIBUTED_RELEASE', unresolved='회사 직접 사이트 원문 미확보; DART 자체 기재와 구분'),
                dict(item_id=ident, element='옵션·실행/해지 상태', source='20260624800682;20260908800128', result='EXTENSION_MAX_5_YEARS_NOT_OPTION_VESSELS', unresolved='8척은 회사 발표 투입 물량; 운송 시작2030년 예정, 실제 인도·완료 미검증; 후속 해지 부존재를 주장하지 않음')])
        elif ident == 'list-001':
            g['answer'] = ('2023-02-07 신주 1,230,000주와 전환사채 전환주식 1,140,000주를 통한 지분 9.05% 확보 계획을 발표했다. '
                '2023-03-03 신주·전환사채 발행금지 가처분이 인용되고 2023-03-06 인수계약이 해제됐다. '
                '2023-03-07 카카오와 카카오엔터테인먼트는 주당 150,000원에 8,333,641주(발표 당시 약 35%) 공개매수를 발표했다. '
                '공개매수기간은 2023-03-07부터 2023-03-26까지이며 결제일은 2023-03-28이다. '
                '18,880,227주가 응모했으나 실제 매수는 8,333,641주다. '
                '2023-03-28 결과보고서상 카카오 4,946,821주(20.76%)와 카카오엔터테인먼트 4,554,220주(19.11%)를 합한 9,501,041주(39.87%)다. '
                '최초 9.05% 계획을 실제 취득으로 보거나 응모수량을 매수수량으로 보지 않고, 다른 특수관계인 지분을 추가 합산하지 않는다.')
            g['answer_key'] = ['2023-02-07','9.05%','2023-03-03','2023-03-07','150,000','8,333,641','2023-03-28','9,501,041','39.87%']
            g['must_cite'] = ['20230307000009', '20230328000300']
            g['verified'] = g['source_verified'] = True
            g['verification_reason'] = None
            g['unresolved_issues'] = ('3월12일 하이브 경쟁중단 발표의 회사 공식 원문은 미확보. 질문이 요구하는 네 단계의 필수 요소가 아니므로 정답/자동채점 필수에서 제외하고 보조 조사로 보존. '
                '39.87%는3월28일 결과보고서의 두 공개매수자 합계이며,3월7일 발행주식총수23,810,401을 결과일 분모로 재사용하지 않음.')
            evidence(g, 'kakao_initial', '2023-02-07', '카카오 공식 지분 취득 계획 발표', '9.05%; 신주1,230,000주와 CB전환1,140,000주; 당시 계획', 'COMPANY_PRESS_RELEASE')
            evidence(g, 'kakao_offer', '2023-03-07', '공개매수신고서', '3월3일 가처분 인용·3월6일 계약해제; 주당150,000원; 목표8,333,641주 약35%', 'KIND_document')
            evidence(g, '20230328000300', '2023-03-28', '공개매수결과보고서', '기간3/7~3/26·결제3/28; 응모18,880,227·실매수8,333,641; 두 공개매수자9,501,041주=39.87%; 각각20.76%/19.11%')
            negatives = [g['answer'].replace('실제 매수는 8,333,641주', '실제 매수는 18,880,227주'), g['answer'].replace('39.87%', '74.87%'), g['answer'].replace('지분 9.05% 확보 계획', '지분 9.05% 취득 완료'), g['answer'] + ' 최대 35%를 기존 39.87%에 더해 74.87%다.']
            facts.extend([
                dict(item_id=ident, element='최초9.05% 취득 계획', source='https://www.kakaocorp.com/page/detail/9883', result='COMPANY_BODY_CONFIRMED', unresolved='신주·CB 계획, 실제 취득 아님'),
                dict(item_id=ident, element='가처분3/3·계약해제3/6·공개매수3/7', source='KIND_document:20230307000009', result='OFFICIAL_BODY_CONFIRMED', unresolved='KIND 번호를 DART 번호로 간주하지 않음'),
                dict(item_id=ident, element='목표·응모·실매수·결제일·합산 지분', source='DART:20230328000300', result='OFFICIAL_BODY_CONFIRMED', unresolved='3/28 같은 기준일 두 공개매수자 합계만 사용; 다른 계열사·임원 보유분 합산 안 함'),
                dict(item_id=ident, element='3/12 하이브 발표', source='공식 원문 미확보; 이전 정답 revision 보존', result='NONESSENTIAL_SUPPLEMENT_NOT_REQUIRED', unresolved='공식 홈페이지403/검색에서 미확보. 사실이 없었다는 의미 아님')])
        else:
            g['answer'] = ('2023-02-16 삼성물산은 보통주 24,718,099주와 우선주 159,835주를 향후 5년간 분할 소각하고 매년 이사회에서 규모를 정하는 정책을 발표했다. '
                '2024-01-31에는 보통주 7,807,563주와 우선주 159,835주의 구체적 소각을 결정했다. '
                '보통주는 이익소각 5,918,674주와 자본감소 1,888,889주로 나뉘며 우선주 159,835주는 자본감소 대상이다. '
                '2024-02-14 정정에서 예정일을 2024-04-19로 구체화했고, 이후 사업보고서에서 그날 실제 소각을 확인했다. '
                '2025-01-22에는 보통주 7,807,563주 이익소각을 결정했고 예정일은 2025-02-05이며, 2025년 반기보고서에서 상반기 소각 완료를 확인했다. '
                '2026-01-28에는 보통주 7,807,563주 이익소각을 결정했고 예정일은 2026-03-13이다. '
                '정보 기준일 2026-01-28에는 2026년 건은 결정·예정 단계이며 완료로 소급하지 않는다. '
                '같은 소각의 정정공시를 추가 수량으로 합산하지 않으며 기존 보유분 소각은 신규 현금 매입이 아니다.')
            g['answer_key'] = ['2023-02-16','24,718,099','159,835','2024-01-31','7,807,563','5,918,674','1,888,889','2024-04-19','2025-01-22','2026-01-28','2026-03-13','예정']
            g['must_cite'] = ['20230216800001','20240131000424','20240131800769','20240214002792','20240214801780','20250306000575','20250122800355','20250814003110','20260128800545']
            g['verified'] = g['source_verified'] = True
            g['verification_reason'] = None
            g['unresolved_issues'] = ('2026-03-13은 기준일1월28일 당시 예정일이며 이후 실제 완료 여부는 본 정답 검증 범위 밖. '
                '2023년 별도1,295,411주 감자·2026년 별도1,400주 감자는 연간7,807,563주 결정과 중복 합산하지 않음. '
                '2023정책 보통주수와 후속 잔고를 단순 차감할 때 1주 차이의 중간 취득 내역은 별도 미검증이며 질문 필수 요소가 아님.')
            data = [
                ('20230216800001','2023-02-16','주주환원정책','보통24,718,099/우선159,835; 향후5년 분할, 매년 이사회 결정'),
                ('20240131000424','2024-01-31','감자 결정','보통1,888,889/우선159,835; 자본감소'),
                ('20240131800769','2024-01-31','주식 소각 결정','보통5,918,674 이익소각; 자본금 감소 없음; 2025/2026 각7,807,563 계획'),
                ('20240214002792','2024-02-14','감자 결정 정정','2024-04-19 예정일 구체화; 별도 신규 물량 아님'),
                ('20240214801780','2024-02-14','주식 소각 결정 정정','2024-04-19 예정일 구체화'),
                ('20250306000575_section6','2025-03-06','2024 사업보고서 자본금 변동','2024-04-19 보통7,807,563/우선159,835 실제 소각'),
                ('20250122800355','2025-01-22','주식 소각 결정','보통7,807,563; 이익소각; 예정2025-02-05; 예정금액은 전일종가 곱한 평가액'),
                ('20250814003110_section7','2025-08-14','2025 반기보고서 주식총수','상반기 보통7,807,563 소각 완료; 잔여7,808,963은 정책물량7,807,563 및 별도1,400 구분'),
                ('20260128800545','2026-01-28','주식 소각 결정','보통7,807,563; 이익소각; 예정2026-03-13; 신규 현금 지출 아님')]
            for name, date, title, finding in data:
                evidence(g, name, date, title, finding)
                facts.append(dict(item_id=ident, element=finding, source='DART:'+name.split('_')[0], result='OFFICIAL_BODY_CONFIRMED', unresolved='2026년 건은 기준일 당시 예정; 정정공시와 중복 합산 금지'))
            negatives = [g['answer'].replace('향후 5년간', '향후 3년간'), g['answer'].replace('우선주 159,835주', '우선주 7,807,563주'), g['answer'].replace('2026년 건은 결정·예정 단계', '2026년 건은 소각 완료 단계'), g['answer'] + ' 2026년 소각예정금액은 신규 현금 지출액이다.']
        if g['verified']:
            g.update(verified_by='Codex: official sources directly checked; human final review remains PENDING', verified_date='2026-11-13')
        g['revision_history'] = old.get('revision_history', []) + [dict(date='2026-11-13', original_backup='revisions/20261113_close_num013_list001_002/before/eval/golden_set.jsonl', reason='Official-source closure; no approval inherited or changed')]
        g['source_urls'] = list(dict.fromkeys(e['url'] for e in g['evidence']))
        g['note'] = 'Official verification and human materiality/final review are independent. Source namespaces retained; no inferred KIND/DART aliases. Extra unsupported prose requires manual review.'
        rule = deepcopy(rules['items'][ident])
        rule.update(fingerprint=score.rubric_fingerprint(g), required_relations=g['answer'], accepted_answers=[g['answer'], '공개 내용을 정리하면 다음과 같습니다. '+g['answer']],
                    basis='2026-11-13 three-item official-source closure; full-statement matching, unverified guard retained')
        rule['statement_forms'] = oldrules['items'][ident].get('statement_forms', []) + [dict(pattern=re.escape(score.norm(a)), reject=True, reason='명시적 수량/기간/범위/실행 상태 모순') for a in negatives]
        patches[ident] = dict(prior_golden=old, prior_rule=oldrules['items'][ident], golden=g, rule=rule, negative_answers=negatives)
        rules['items'][ident] = rule
        raw[index] = (json.dumps(g, ensure_ascii=False) + ('\r\n' if line.endswith(b'\r\n') else '\n')).encode('utf-8')
    assert set(patches) == set(IDS)
    dump(REV / 'replacements.json', patches)
    (ROOT / 'eval/golden_set.jsonl').write_bytes(b''.join(raw))
    dump(ROOT / 'eval/scoring_rules.json', rules)
    table('fact_evidence.csv', facts)
    table('verification_inventory.csv', [dict(item_id=x['id'], event_ids=';'.join(x['event_ids']), verified=x['verified'], verification_reason=x.get('verification_reason') or '', human_materiality_approved=x.get('human_materiality_approved',''), human_final_answer_review_status=x.get('human_final_answer_review_status','')) for x in score.read_jsonl(ROOT/'eval/golden_set.jsonl')])
    dump(OUT / 'source_attempts_and_exclusions.json', dict(
        same_event_ids=['EV13','EV26','EV27'], new_event_ids=[],
        excluded=[dict(source='20230331000473', reason='국민연금의 카카오 보유 보고; SM 공개매수결과 아님'), dict(source='20250515001541 sections6/7', reason='분기보고서 기재 생략: 완료 증빙으로 사용 안 함'), dict(source='20260312000856', reason='기준일2026-01-28 이후 제출; 필수 정답 근거에서 제외')],
        failed_or_unavailable=[dict(source='HMM company newsList.do', result='https www timeout / other redirect or403; 회사 직접 호스팅 원문 미확보'), dict(source='HYBE official news/announcement pages', result='403 및 검색 원문 미확보; 3/12 발표를 필수 정답에서 제외')],
        limitations=['No assertion that unlocated later corrections do not exist.', 'No CAR or market-return work performed.', 'Current review pointer/base event tables unchanged; this supplement is linked from the three golden evidence records.']))
    print('Applied only', list(patches), 'verified total', sum(x['verified'] for x in score.read_jsonl(ROOT/'eval/golden_set.jsonl')))


if __name__ == '__main__':
    apply()
