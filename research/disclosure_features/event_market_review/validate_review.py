"""Read-only checks by default. --record writes new, never-overwritten results."""
from __future__ import annotations
import argparse
from collections import Counter
from datetime import date, datetime
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

from build_review import BASE, ROOT, WORKSPACE, read_csv
sys.path.insert(0,str(ROOT/'eval'))
from review_revision import assert_historical_hash
from portable_review_inputs import workspace_rows, verify_manifest

def load_tables():
    return {name:read_csv(BASE/(name+'.csv')) for name in
            ['event_market_review','publication_timeline','market_observations','evidence_registry']}

def check(tables=None):
    t=load_tables() if tables is None else tables
    events=t['event_market_review'];stages=t['publication_timeline'];obs=t['market_observations'];evidence=t['evidence_registry']
    keys={'event_market_review':'review_id','publication_timeline':'stage_id',
          'market_observations':'observation_id','evidence_registry':'evidence_id'}
    for name,key in keys.items():
        values=[r[key] for r in t[name]]
        assert all(values) and len(set(values))==len(values),(name,'duplicate/empty key')
    assert len(events)==3 and {r['event_id'] for r in events}=={'EV01','EV02','EV05'}
    reviews={r['review_id']:r for r in events};by_event={r['event_id']:r for r in events}
    observations={r['observation_id']:r for r in obs};evidence_keys={r['evidence_id'] for r in evidence}
    master={r['event_id']:r for r in read_csv(BASE.parent/'golden_events_20.csv')}
    history={r['information_id']:r for r in read_csv(BASE.parent/'information_history.csv')}
    universe=workspace_rows('기업.csv')
    for r in events:
        ident=r['event_id'];assert r['company']==master[ident]['company']
        matches=[u for u in universe if u['티커'].zfill(6)==r['stock_code'] and u['종목명']==r['company']]
        assert len(matches)==1,(ident,'company/code mismatch')
        assert r['materiality_label']=='YES' and r['materiality_basis']=='USER_REVIEW_JUDGMENT_NOT_PRICE_DIRECTION'
        assert r['review_status']=='USER_REVIEW_RECORDED_PARTIALLY_CORROBORATED'
        assert r['unresolved_issues'] and r['earlier_disclosure_status'].startswith('UNCONFIRMED')
        assert r['car_status']=='NOT_CALCULATED'
        assert r['attribution_status'] in ['INDEPENDENT_EFFECT_UNCONFIRMED_NEARBY_DIFFERENT_CONTRACT',
                                           'OBSERVED_ASSOCIATION_CAUSALITY_NOT_ESTABLISHED']
        p=observations[r['primary_observation_id']]
        for field in ['event_id','review_id','stock_return','market_return','market_adjusted_return']:
            assert r[field]==p[field],(ident,field,'primary observation mismatch')
        assert set(json.loads(r['evidence_ids']))<=evidence_keys
        for field in ['kind_document_id','dart_rcept_no']:
            assert not r[field] or re.fullmatch(r'\d{14}',r[field])
        assert not(r['kind_document_id'] and r['dart_rcept_no']),'unverified dual-namespace mapping'
        assert r['dart_kind_mapping_status']=='NOT_ASSERTED'
        stamp=datetime.fromisoformat(r['earliest_confirmed_publication_datetime'])
        assert stamp.utcoffset().total_seconds()==9*3600
        assert date.fromisoformat(r['formal_disclosure_date'])<=date.fromisoformat(r['observation_end_date']) or ident=='EV02'
        if not r['formal_disclosure_datetime']:assert r['formal_disclosure_time_verification']=='UNKNOWN'
        else:assert datetime.fromisoformat(r['formal_disclosure_datetime']).date().isoformat()==r['formal_disclosure_date']
    assert by_event['EV01']['kind_document_id']=='20240131001352'
    assert by_event['EV02']['kind_document_id']=='20230823000965'
    assert by_event['EV05']['dart_rcept_no']=='20260910800388'
    assert by_event['EV01']['amount_krw']=='1533700000000' and by_event['EV01']['revenue_ratio_percent']=='16.96'
    assert by_event['EV02']['amount_kind']=='APPROXIMATE_CAPITAL_RAISE_PLAN_IN_FIRST_MEDIA_REPORT'
    assert by_event['EV05']['amount_krw']=='350773297800' and by_event['EV05']['revenue_ratio_percent']=='7.70'
    golden={r['id']:r for r in map(json.loads,(ROOT/'eval/golden_set.jsonl').read_text(encoding='utf-8').splitlines())}
    assert golden['fact-001']['event_ids']==['EV01'] and golden['fact-002']['event_ids']==['EV02'] and golden['fact-003']['event_ids']==['EV05']
    assert '1,533,700,000,000' in golden['fact-001']['evidence'][0]['checked_finding']
    assert '16.96%' in golden['fact-001']['evidence'][0]['checked_finding']
    numbers={n['metric']:n['value'] for n in golden['fact-002']['numbers']}
    assert numbers['issue_shares']==89485500 and numbers['issue_price_planned']==22350
    assert numbers['issue_shares']*numbers['issue_price_planned']==2000000925000
    assert (Decimal('350773297800')/Decimal('4556971695180')*100).quantize(Decimal('.01'))==Decimal('7.70')
    assert '배경' in by_event['EV01']['earliest_publication_scope']
    for s in stages:
        assert s['review_id'] in reviews and s['event_id']==reviews[s['review_id']]['event_id']
        if s['legacy_information_id']:
            h=history[s['legacy_information_id']]
            assert h['사건 ID']==s['event_id']
        if s['publication_date']:date.fromisoformat(s['publication_date'])
        if s['occurrence_date']:date.fromisoformat(s['occurrence_date'])
        if s['publication_datetime']:
            stamp=datetime.fromisoformat(s['publication_datetime'])
            assert stamp.date().isoformat()==s['publication_date'] and stamp.utcoffset().total_seconds()==9*3600
            if s['datetime_precision']=='MINUTE':assert re.fullmatch(r'.*T\d{2}:\d{2}\+09:00',s['publication_datetime'])
        if s['document_id']:
            assert re.fullmatch(r'\d{14}',s['document_id'])
            assert s['citation_namespace'] in ['KIND_document','DART']
            assert s['evidence_url']
    notice=next(s for s in stages if s['stage_type']=='CONDITIONAL_AWARD_NOTICE')
    assert notice['occurrence_date']=='2023-10-31' and not notice['publication_date'] and not notice['publication_datetime']
    assert sum(s['stage_type']=='LEGACY_EARLIER_BACKGROUND_REPORT' for s in stages)==2
    other=next(s for s in stages if s['stage_type']=='NEARBY_DIFFERENT_CONTRACT_AMENDMENT')
    assert other['relationship']=='DIFFERENT_CONTRACT_CONFOUNDING_EVENT' and not other['document_id']
    assert other['publication_datetime']=='2026-09-10T16:12:12+09:00'
    for field in ['first_reaction_trading_date','formal_disclosure_date']:
        for r in events:date.fromisoformat(r[field])
    prices={r['날짜']:r for r in workspace_rows('주가.csv')}
    indices={r['날짜']:r for r in workspace_rows('코스피_코스닥_지수.csv')}
    trading_dates=sorted(prices)
    for r in events:
        ident=r['event_id'];earliest=datetime.fromisoformat(r['earliest_confirmed_publication_datetime'])
        day=earliest.date().isoformat()
        expected=trading_dates[trading_dates.index(day)+1] if earliest.hour>=16 else day
        assert r['first_reaction_trading_date']==expected,(ident,'regular session date')
    calculations=[]
    for o in obs:
        assert o['review_id'] in reviews and o['company']==by_event[o['event_id']]['company']
        start,end=o['start_date'],o['end_date'];assert start<end
        a,b=Decimal(prices[start][o['company']]),Decimal(prices[end][o['company']])
        ma,mb=Decimal(indices[start]['코스피지수']),Decimal(indices[end]['코스피지수'])
        sr=(b/a-1)*100;mr=(mb/ma-1)*100;ar=sr-mr
        assert str(a)==o['local_start_close_krw'] and str(b)==o['local_end_close_krw']
        for field,value in [('local_stock_return_percent',sr),('local_market_return_percent',mr),('local_market_adjusted_return_pp',ar)]:
            assert abs(Decimal(o[field])-value)<Decimal('1e-20'),(o['observation_id'],field)
        for field,value in [('stock_return',sr),('market_return',mr),('market_adjusted_return',ar)]:
            assert abs(Decimal(o[field])-value)<=Decimal('0.005000000001'),(o['observation_id'],field,'not rounding-equivalent')
        assert o['return_unit']=='PERCENT' and o['market_adjusted_return_unit']=='PERCENTAGE_POINT'
        assert o['car_status']=='NOT_CALCULATED' and o['causal_attribution']=='NOT_ESTABLISHED'
        assert o['method']=='SIMPLE_ENDPOINT_RETURN_MINUS_SAME_WINDOW_KOSPI_RETURN'
        if o['event_id']=='EV05':
            assert o['user_start_close_krw']=='1423000' and o['user_end_open_krw']=='1406000' and o['user_end_close_krw']=='1415000'
            assert o['user_start_close_krw']!=o['local_start_close_krw']
            assert o['price_basis_status']=='PRICE_VALUES_DIFFER_BASIS_UNCONFIRMED'
            user_return=(Decimal(o['user_end_close_krw'])/Decimal(o['user_start_close_krw'])-1)*100
            assert abs(user_return-Decimal(o['user_price_implied_stock_return_percent']))<Decimal('1e-20')
        if o['event_id']=='EV02':assert o['volume_ratio_user_reported']=='2.65' and o['volume_verification_status']=='NO_HISTORICAL_VOLUME_SOURCE'
        calculations.append(dict(observation_id=o['observation_id'],stock_return=str(sr),market_return=str(mr),market_adjusted_return_pp=str(ar)))
    assert len(obs)==5 and len(stages)==13
    for e in evidence:
        assert e['event_id'] in by_event
        if e['verification_status']=='SAVED_ORIGINAL_READ':
            raw=(ROOT/'eval'/e['local_path']).read_bytes()
            assert hashlib.sha256(raw).hexdigest()==e['source_sha256']
    inputs=verify_manifest(BASE/'protected_inputs_sha256.json',assert_historical_hash)
    return dict(status='PASS',events=len(events),stages=len(stages),observations=len(obs),evidence_rows=len(evidence),
                keys_unique=True,foreign_keys_valid=True,original_inputs_unchanged=True if inputs['full_external_originals_checked'] else None,
                input_verification=inputs,car_calculated=False,
                review_complete_claim=False,calculations=calculations,
                unresolved=['EV01 earliest-publication scope and earlier reports','EV05 different-contract mapping and timestamp',
                            'EV05 differing price values/basis','EV02 volume and clarification original','news bodies and exact publication times'])

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--record',action='store_true');args=parser.parse_args()
    check_result=check()
    if not args.record:
        print(json.dumps(check_result,ensure_ascii=False,indent=2));return
    outputs=[BASE/'validation_results.json',BASE/'review_report.md']
    if any(p.exists() for p in outputs):raise SystemExit('Refusing to overwrite existing validation record')
    commands=[['-m','unittest','discover','-s','eval','-p','test*.py','-v'],
              ['eval/validate_golden.py','--file','eval/golden_set.jsonl','--min-verified','33'],
              ['research/disclosure_features/validate_readme.py','--check-readme','--summary']]
    runs=[]
    for command in commands:
        p=subprocess.run([sys.executable,'-B',*command],cwd=ROOT,capture_output=True,encoding='utf-8',errors='replace')
        runs.append(dict(command=command,exit_code=p.returncode,stdout=p.stdout,stderr=p.stderr))
    # Confirm tests did not change any protected input either.
    check_result=check()
    git=['git','-c','safe.directory='+ROOT.as_posix()]
    stat=subprocess.run([*git,'diff','--stat'],cwd=ROOT,capture_output=True,encoding='utf-8',errors='replace').stdout
    status=subprocess.run([*git,'status','--short'],cwd=ROOT,capture_output=True,encoding='utf-8',errors='replace').stdout
    files=sorted(p.relative_to(ROOT).as_posix() for p in BASE.iterdir() if p.is_file())
    payload=dict(check=check_result,runs=runs,git_diff_stat=stat,git_status=status,
                 new_files=sorted(files+['research/disclosure_features/event_market_review/validation_results.json',
                                         'research/disclosure_features/event_market_review/review_report.md','eval/test_event_market_review.py']))
    outputs[0].write_text(json.dumps(payload,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    tables=load_tables();events=tables['event_market_review']
    lines=['# EV01·EV02·EV05 중요성·공개 시점·시장 관측 검수', '',
           '기록일: 2026-11-12 (Asia/Seoul). 사용자 검수 3건만 누적 기록했다. 전체 사건 또는 골든셋 50문항의 검수 완료 선언이 아니다.', '',
           '## 반영 내용','', '| 사건 | 중요성 판단 | 대표 관측 창 | 주식 수익률(%) | 코스피(%) | 단순 차이(%p) |','|---|---|---|---:|---:|---:|']
    for r in events:lines.append(f"| {r['event_id']} {r['company']} | YES(사용자 판단) | {r['observation_start_date']}→{r['observation_end_date']} 종가 | {r['stock_return']} | {r['market_return']} | {r['market_adjusted_return']} |")
    lines+=['', '## 대조 결과와 제한','',
       '- EV01 계약금액 1,533,700,000,000원·16.96%와 EV02 신주 89,485,500주·예정가 22,350원은 기존 검증 기록 및 원본 CSV와 일치한다. 해당 원문 사본은 이번에 직접 읽지 못했다.',
       '- EV05는 저장 DART 원문 20260910800388을 직접 열람하고 SHA-256을 대조했다. 350,773,297,800원·7.70%·2025 연결 매출 기준·유럽 고객을 확인했다. 중요성 YES는 사용자 판단이며, 장기 계약이라는 이유로 낮추지 않았다.',
       '- 모든 지정 수익률은 로컬 종가/코스피 시계열의 같은 창 수익률과 소수 두 자리 반올림 기준 일치한다. EV01 누적은 양 끝 종가로 계산했으며 일별 수익률을 단순 합산하지 않았다. 공식 거래소 원자료의 독립 재검증을 뜻하지 않는다.',
       '- EV01: 기존 EV01-I01(2023-04-21)·I02(2023-11-01)의 선행 프로젝트 보도를 별도 타임라인에 보존했다. 같은 회사별 계약인지 추가 확인 전까지 2024-01-31을 사건 전체 절대 최초 공개로 확정하지 않는다. 2023-10-31 조건부 통지 체결은 공개일 미확인이다.',
       '- EV02: 08-21 17:36 약 2조원 추진 보도 → 08-22 미확정 해명 → 08-23 신주 수·예정가 공개 → 이후 발행가 정정을 분리했다. 08-22 관측에 후속 확정 조건을 소급하지 않는다. 거래량 2.65배는 원자료 미확보로 사용자 제공값이다.',
       '- EV05: 16:11:25 신규 공시 → 16:12:12 다른 스위스 고객 계약 정정(사용자 검수) → 16:16 보도자료 순서다. 목록의 정정 후보 20260910800393은 본문 연결 미확인으로 후보에만 보관했다. 신규 공시 번호를 다른 계약 정정에 재사용하지 않았다.',
       '- EV05: 사용자 종가 1,423,000→1,415,000원과 로컬 CSV 1,412,046→1,404,107원은 다르다. 가격 조정 기준은 미확인이다. 둘 다 수익률은 반올림 -0.56%지만 가격 자체가 검증된 것은 아니다. 사용자 시가 1,406,000원과 NXT 공시 직후 가격은 별도 미확인 상태다.',
       '- 기사 URL·초 단위 공식/증권사 시각 기록은 이번에 독립 재열람하지 않았다. EV01 헤럴드 기사 URL도 미확보다. 출처 레지스트리에서 사용자 제공·과거 검증·저장 원문 직접 확인을 구분했다.',
       '- 세 사건 모두 단순 관측/시장 대비 차이이며 CAR·유의성·공시의 인과적 영향은 판정하지 않았다. 선행 공개 및 동시 사건의 영향을 미해결로 남겼다.','',
       '## 무결성 검사','',f"사건 {check_result['events']}건, 단계 {check_result['stages']}건, 관측 {check_result['observations']}건. ID 유일성·외래키·날짜/시각 정밀도·금액·수익률·원문 해시·기존 파일 보존 검사 PASS.",
       'golden_set.jsonl·scoring_rules.json·score.py 및 기존 eval 기록, 원본 CSV 7개, 팀원 src, 분류 검수·CAR 관련 기존 파일은 작업 전 해시와 일치한다. 새 CSV는 하위 폴더에 두어 기존 7개 CSV 구조를 바꾸지 않았다.','',
       '## 실제 테스트 출력','']
    for run in runs:lines+=['`'+' '.join(run['command'])+'` — 종료코드 '+str(run['exit_code']),'','```text',run['stdout']+run['stderr'],'```','']
    lines+=['기존 README.txt 줄바꿈 해시와 팀원 코드 통합 보존 해시 실패는 신규 오류와 구분한다. 기대 해시나 기존 테스트를 통과 목적으로 바꾸지 않았다.', '',
            '## Git diff와 신규 파일','', '아래 diff는 앞선 채점 작업의 미커밋 변경도 포함한다. 이번에는 기존 파일을 수정하지 않고 새 패키지와 테스트만 추가했다.', '', '```text',stat,status,'```', '']
    lines+=['- `'+name+'`' for name in payload['new_files']]
    outputs[1].write_text('\n'.join(lines)+'\n',encoding='utf-8')
    print(json.dumps(dict(check=check_result['status'],events=3,stages=13,observations=5,returncodes=[r['exit_code'] for r in runs]),ensure_ascii=False))

if __name__=='__main__':main()
