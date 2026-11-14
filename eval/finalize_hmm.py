"""Apply the single HMM review after sources have been fetched; no network calls."""
from copy import deepcopy
import csv
import hashlib
import json
import re
import score
from hmm_final_revision import ROOT, REV, OUT


def dump(p, d):
    p.write_text(json.dumps(d, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def source(name):
    d = json.loads((OUT / 'sources' / (name + '.json')).read_text(encoding='utf-8'))
    assert hashlib.sha256((ROOT / d['file']).read_bytes()).hexdigest() == d['sha256']
    return d


def apply():
    assert not (REV / 'replacements.json').exists(), 'Do not overwrite the original revision'
    lines = (ROOT / 'eval/golden_set.jsonl').read_bytes().splitlines(keepends=True)
    rules = json.loads((ROOT / 'eval/scoring_rules.json').read_text(encoding='utf-8'))
    pos = next(i for i, line in enumerate(lines) if json.loads(line)['id'] == 'num-013')
    old = json.loads(lines[pos]); g = deepcopy(old)
    oldrule = deepcopy(rules['items']['num-013'])
    checks = [
        ('maeil_online', '2026-07-08', 'MEDIA_SYNDICATION', '매일경제 온라인 기사(다음 전재)',
         '2026-07-08 17:48; Vale와 협상 중, 벌크선 8척·25년, 성사 시 추가 매출 약 4조원이라는 언론 전망. 회사 확정 계약금액 아님.',
         ['17:48', '막바지 조율', '약 4조원']),
        ('20260709800131', '2026-07-09', 'DART', '풍문 또는 보도에 대한 해명(미확정)',
         '매일경제 7월9일 지면기사를 대상으로 함. 내부 진행 중이나 실제 계약 체결 여부 등 구체적 사항 미확정; 8월7일 재공시 예정.',
         ['2026-07-09', '정해진 바가 없', '2026-08-07']),
        ('20260807800131', '2026-08-07', 'DART', '풍문 또는 보도에 대한 해명(미확정) 재공시',
         '7월9일 해명의 재공시. 거래상대방과 협상을 진행했으며 일부 세부사항 협의 중. 당시 확정 계약 아님.',
         ['재공시', '협상을 진행', '협의중', '2026-07-09']),
        ('20260908800128', '2026-09-08', 'DART', '단일판매ㆍ공급계약 체결',
         'Vale International SA, 4,697,159,508,000원, 2025년 연결매출 대비 43.13%, 계약일9월7일, 전체기간2030-04-01~2056-10-31. 7월9일·8월7일 해명의 확정공시. 총 매출금액이며 환율·유가·항로·가동일수에 따라 변동 가능.',
         ['Vale International SA', '4,697,159,508,000', '43.13', '2030-04-01', '2056-10-31', '2026.07.09', '2026.08.07', '확정공시', '총 매출금액']),
        ('hmm_distributed', '2026-09-08', 'COMPANY_RELEASE_DISTRIBUTOR', 'HMM 제공 뉴스와이어 배포문',
         '뉴스 제공 HMM 표기, 15:25 배포. 벌크선8척, 척당25년, 2030년부터 순차 인도. 회사 제공 배포문이며 HMM 자체 호스팅이나 DART 본문은 아님.',
         ['뉴스 제공 HMM', '15:25', '척당 25년', '벌크선 8척', '2030년부터 순차적으로']),
        ('20260624800682', '2026-06-24', 'DART', '신규시설투자등(관련 별도 투자)',
         '벌크선8척 및 가스선2척 건조투자. Vale 운송수익과 별도 경제적 지출이며 가스선2척을 운송8척에 합산하지 않음.',
         ['벌크선 8척', '가스선 2척']),
    ]
    factrows = []
    for name, date, ns, title, finding, terms in checks:
        d = source(name)
        for term in terms:
            assert term in d['text'], (name, term)
        iid = 'EV13-FINAL-' + name
        e = dict(event_id='EV13', information_id=iid, company='HMM', published_date=date,
                 title=title, url=d['url'], body_url=d.get('viewer_url', d['url']),
                 document_id=d.get('document_id'), dart_rcept_no=d.get('document_id') if ns == 'DART' else None,
                 citation_namespace=ns, dart_mapping_status='Native identifier only; no KIND/DART alias inferred',
                 original_checked=True, checked_date='2026-11-14', checked_by='Codex: public body directly reopened; human approval separate',
                 locator={'20260908800128':'2·3·5·7·9 및 관련공시', '20260709800131':'1~5 해명내용', '20260807800131':'1~5 재공시 내용'}.get(name, title),
                 checked_finding=finding, source_snapshot='../' + d['file'], source_sha256=d['sha256'],
                 verification_scope='MEDIA_FORECAST_AS_ATTRIBUTED' if ns == 'MEDIA_SYNDICATION' else 'COMPANY_PROVIDED_DISTRIBUTION' if ns == 'COMPANY_RELEASE_DISTRIBUTOR' else 'OFFICIAL_DART_BODY')
        g['information_ids'].append(iid); g['evidence'].append(e)
        factrows.append(dict(item_id='num-013', element=finding, source_type=ns, receipt=e['dart_rcept_no'] or '',
                             url=e['url'], published_date=date, locator=e['locator'], snapshot=d['file'], sha256=d['sha256'], result='DIRECT_BODY_CONFIRMED'))

    # Keep the question, all four original numeric targets, source IDs and approval statuses.
    g['answer'] = ('7월 8일 17:48 매일경제 온라인 보도상 약 4조원은 Vale 장기운송계약 성사 시 추가 매출에 대한 언론의 미확정 전망치다. '
        'HMM은 7월 9일 해명에서 실제 계약 체결 여부 등 구체적 사항이 정해지지 않았다고 밝혔고, 8월 7일 재공시에서도 일부 세부사항을 협의 중이라고 밝혔다. '
        '9월 8일 확정 공시금액은 4,697,159,508,000원이며 상대방은 Vale International SA다. '
        '전체 공시 계약기간은 2030-04-01부터 2056-10-31까지다. HMM 제공 9월 8일 배포 보도자료에 따르면 신규 벌크선 8척을 2030년부터 순차 인도받아 척당 25년 운송한다. '
        '이는 장기 운송수익 총액이며 당해연도 매출이나 이익, 이미 실현된 수익이 아니다. '
        '7월 전망과 9월 확정은 같은 경제적 사건의 협상·확정 단계이며, 회사가 기존 4조원 확정 계약을 증액한 것이 아니다.')
    g['must_cite'] = ['20260709800131', '20260807800131', '20260908800128']
    g.update(verified=True, source_verified=True, verified_by='Codex: DART chain and HMM-provided release directly checked; forecast verified only as attributed media statement',
             verified_date='2026-11-14', verification_reason=None)
    g['verification_scope'] = dict(company_facts='DART official originals and HMM-provided distributor release',
        july_estimate='Media forecast, NOT company confirmation; permitted explicitly by user 2026-11-14',
        source_verified_meaning='Each answer assertion checked against its declared source grade; not all assertions are DART statements',
        company_hosted_release='NOT_ACQUIRED; issuer-provided Newswire release verified instead', human_approval='UNCHANGED_PENDING')
    g['unresolved_issues'] = ('원 연구표의 6월29일 선행 보도는 URL·동일성 미확인으로 남김; 7월8일을 보편적인 최초 공개라고 단정하지 않음. '
        'HMM 자체 호스팅 배포문은 미확보(회사 제공 뉴스와이어 배포문 확인). 각 DART 공시의 정확한 공개시각은 미확인. '
        'EDA cutoff 2026-06-30 밖의 사후 정답검증 사례이며 해당 계약의 EDA CAR는 없음. 실제 운송·수익 실현 및 이후 변경은 이번 기준일 밖으로 검증하지 않음.')
    g['eda_scope_review'] = dict(case='A', representative_event='Existing EV13 Vale long-term transport contract confirmed 2026-09-08',
        as_of='2026-09-08', eda_cutoff='2026-06-30', eda_representative_receipt=None,
        eda_inclusion=False, related_investment_receipt='20260624800682', related_investment_is_representative=False,
        rationale='Original research tables already identify the September transport contract as EV13; June ship investment is RELATED_EVENT. Gold answer source checking is post-cutoff and does not extend or backdate EDA.',
        car_link='NONE; June investment CAR must not be attached to the September transport contract')
    g['revision_history'] = old.get('revision_history', []) + [dict(date='2026-11-14', original_backup='revisions/20261114_hmm_final/before/eval/golden_set.jsonl',
        reason='Official same-event chain rechecked; user explicitly permits attributed media forecast; post-EDA evaluation date retained')]
    g['source_urls'] = list(dict.fromkeys(e['url'] for e in g['evidence']))
    alternative = ('7월 매일경제의 약 4조원은 계약 성사를 전제로 한 매출 전망이고 회사의 확정액이 아닙니다. '
        '7월 9일 회사 해명은 미확정, 8월 7일 재공시는 세부 협의 중이며, 9월 8일 Vale International SA 계약의 확정 공시금액은 4.697159508조원입니다. '
        '전체 기간은 2030-04-01~2056-10-31이고 HMM 제공 배포문상 벌크선 8척을 2030년부터 순차 인도받아 척당 25년 운송할 예정입니다. '
        '장기 운송수익 총액으로 당해연도 매출·이익이나 이미 실현된 수익이 아니며, 같은 사건의 후속 확정이지 기존 확정계약의 증액이 아닙니다.')
    negatives = [
        g['answer'].replace('언론의 미확정 전망치다', 'HMM의 확정 계약금액이다'),
        g['answer'].replace('신규 벌크선 8척', '신규 벌크선 10척'),
        g['answer'].replace('척당 25년', '전체 공시 계약기간이 정확히 25년'),
        g['answer'].replace('협의 중이라고 밝혔다', '이미 계약을 체결했다고 밝혔다'),
        g['answer'].replace('4,697,159,508,000원', '4,000,000,000,000원'),
        g['answer'].replace('2030-04-01', '2026-04-01'),
        g['answer'].replace('Vale International SA', '별도 가스선 화주'),
        g['answer'] + ' 9월 확정액은 6월 30일 EDA 당시 이미 공개된 정보다.',
        g['answer'] + ' HMM이 확정 계약을 4조원에서 4조 6,972억원으로 증액했다.',
        g['answer'] + ' 옵션 가스선 2척을 더해 운송 확정물량은 10척이다.',
    ]
    r = deepcopy(oldrule)
    r.update(fingerprint=score.rubric_fingerprint(g), required_relations=g['answer'],
             accepted_answers=[g['answer'], alternative, *oldrule['accepted_answers']],
             basis='2026-11-14: same-event official chain, explicitly attributed media forecast, full-statement matching; unmatched remains manual_review')
    r['statement_forms'] = oldrule.get('statement_forms', []) + [dict(pattern=re.escape(score.norm(a)), reject=True, reason='명시적 출처·확정상태·선박수·기간·금액·시점·상대방 모순') for a in negatives]
    r['source_requirements'] = dict(july_estimate='MEDIA_FORECAST_NOT_COMPANY_CONFIRMED', company_chain=g['must_cite'], vessels_and_per_vessel_period='HMM_PROVIDED_NEWSWIRE_RELEASE', eda_scope='OUTSIDE_EDA_AS_OF_2026_09_08')
    patch = dict(prior_golden=old, prior_rule=oldrule, golden=g, rule=r, negative_answers=negatives)
    dump(REV / 'replacements.json', {'num-013': patch})
    lines[pos] = (json.dumps(g, ensure_ascii=False) + ('\r\n' if lines[pos].endswith(b'\r\n') else '\n')).encode('utf-8')
    (ROOT / 'eval/golden_set.jsonl').write_bytes(b''.join(lines))
    rules['items']['num-013'] = r; dump(ROOT / 'eval/scoring_rules.json', rules)
    with (OUT / 'answer_element_checks.csv').open('w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, list(factrows[0])); w.writeheader(); w.writerows(factrows)
    print('Applied num-013 only; question and approval states retained')


if __name__ == '__main__':
    apply()
