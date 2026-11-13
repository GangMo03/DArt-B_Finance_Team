"""Finalize only the new snapshot, then record actual validation output."""
import csv,json,subprocess,sys
from pathlib import Path
from validate_market_review_008_010 import ROOT,OUT,read,check
def write(name,rows):
    fields=list(dict.fromkeys(k for r in rows for k in r))
    with (OUT/name).open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fields);w.writeheader();w.writerows(rows)
def main():
    assert not (OUT/'validation_results.json').exists(),'Do not overwrite recorded validation'
    rows=read(OUT/'event_market_review.csv')
    extra={
      'EV17':dict(disposal_shares='101815859',disposal_percent='15',disposal_amount_at_decision='UNDETERMINED',disposal_date_at_decision='UNDETERMINED',price_range_min_krw='1738485000000',price_range_max_krw='1835068000000',range_publication_date='2025-10-01',range_basis='PRICE_BAND_NOT_FINAL_PROCEEDS',formal_disclosure_datetime='2025-09-30T09:50:00+09:00',earliest_publication_date='2024-05-28',first_reaction_trading_date='',first_reaction_verification_status='REACTION_DATE_NOT_INDEPENDENTLY_CONFIRMED'),
      'EV18':dict(amount_krw='4834290141500',amount_kind='EXISTING_SHARES_PREVIOUS_CLOSE_VALUATION_NOT_NEW_CASH',valuation_date='2026-03-09',ordinary_shares_retired='14692601',preferred_shares_retired='1787',total_shares_retired='14694388',book_value_krw='1591988632778',retirement_percent_user_reported='20.1',retirement_percent_status='APPROXIMATE_USER_FIGURE_DENOMINATOR_NOT_FIXED',planned_retirement_date='2027-01-04',formal_disclosure_datetime='2026-03-10T16:56:00+09:00',first_reaction_trading_date='2026-03-11'),
      'EV19':dict(early_report_expected_gwh='4',early_report_expected_amount_krw='1400000000000',early_report_value_verification='EXPECTED_4GWH_USER_RECORD_ONLY_1_4TRILLION_REFERENCED_IN_OFFICIAL_BODY',confirmed_volume_gwh='4.8',contract_amount_at_20240517='UNDISCLOSED',post_contract_amount_krw='1281310030251',post_contract_amount_publication_date='2026-10-01',post_contract_amount_basis='CUMULATIVE_FOREIGN_CURRENCY_SALES_AT_CORRECTION_DATE_FX',correction_fx_krw_per_usd='1355.7',counterparty='Hanwha Q CELLS USA Corp.',formal_disclosure_datetime='2024-05-17T09:28:55+09:00',first_reaction_trading_date='2024-02-05',earliest_publication_verification_status='02_05_RELATED_NOTICE_REFERENCED_IN_OFFICIAL_BODY_EARLIER_02_04_NEWS_UNRESOLVED')}
    for r in rows:
        if r['event_id'] in extra:r.update(extra[r['event_id']])
    write('event_market_review.csv',rows)
    # Explicit mismatch, not silently accepted by the original one-cent comparison tolerance.
    claims=json.loads((OUT/'market_claim_comparison.json').read_text(encoding='utf-8'))
    for r in claims:
        r['exact_display_match']=all(__import__('decimal').Decimal(a)==__import__('decimal').Decimal(b) for a,b in zip(r['user_values'],r['local_values']))
        r['resolution']='DISPLAY_ROUNDING_METHOD_DIFFERENCE_PENDING' if not r['exact_display_match'] else 'LOCAL_DISPLAY_MATCH_OFFICIAL_PRICE_SOURCE_NOT_REOPENED'
    (OUT/'market_claim_comparison.json').write_text(json.dumps(claims,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    obs=read(OUT/'market_observations.csv')
    for r in obs:
        if r['event_id']=='EV19' and r['end_date']=='2024-02-05':r['verification_status']='USER_DISPLAY_VS_UNROUNDED_DIFFERENCE_PENDING'
    write('market_observations.csv',obs)
    ev=read(OUT/'evidence_registry.csv')
    for r in ev:
        if '-SOURCE-' in r['evidence_id']:r['supports']='저장 공식 본문 내용 확인. 배포 시각·시장 가격의 증명은 아님.'
        if r['evidence_id']=='EV17-SOURCE-7db03fa65a4bbddf':r['source_scope']='LG의 자회사 LG전자 주요경영사항 신고 사본; 경제적 주체 LG전자(066570), 신고인과 혼동 금지'
    write('evidence_registry.csv',ev)
    runs=[]
    commands=[['eval/validate_market_review_008_010.py'],['eval/validate_review_update.py'],['-c',"import sys,json;sys.path.insert(0,'research/disclosure_features/event_market_review');import validate_review;print(json.dumps(validate_review.check(),ensure_ascii=False))"],['-m','unittest','discover','-s','eval','-p','test*.py','-v'],['eval/validate_golden.py','--file','eval/golden_set.jsonl','--min-verified','33']]
    for args in commands:
        result=subprocess.run([sys.executable,'-B',*args],cwd=ROOT,capture_output=True,encoding='utf-8',errors='replace')
        runs.append(dict(command=[sys.executable,'-B',*args],exit_code=result.returncode,stdout=result.stdout,stderr=result.stderr))
    result=dict(check=check(),runs=runs)
    (OUT/'validation_results.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    status=subprocess.run(['git','-c','safe.directory='+ROOT.as_posix(),'status','--short'],cwd=ROOT,capture_output=True,encoding='utf-8').stdout
    stat=subprocess.run(['git','-c','safe.directory='+ROOT.as_posix(),'diff','--stat'],cwd=ROOT,capture_output=True,encoding='utf-8').stdout
    report='''# fact-008~010 누적 검수 결과 (2026-11-12)

기존 7건 조회본 `updates_20261112/`는 그대로 보존했다. 이 폴더는 기존 7건과 EV17·EV18·EV19의 총 10건 조회본이며, 현재 경로는 상위 `current_review.json`에 기록했다. 기존 원본 CSV 7개·골든셋 50/검증33·채점기·규칙·팀원 코드의 작업 시작 시점 해시를 보존했다.

## 승인과 검증의 구분

세 사건 모두 `human_materiality_approved=YES`, `human_approval_scope=MATERIALITY_ONLY`이다. 중요성은 사용자 판단이며 원문·시각·가격의 검증 완료를 뜻하지 않는다. `human_final_answer_review_status=PENDING`을 유지했다. CAR는 계산하지 않았고 인과효과는 미확정이다.

|사건|공식 저장 원문 재대조|시장 자료 대조|남은 사항|
|---|---|---|---|
|EV17 LG전자 066570|10-01 정정의 09-30 정정전 금액·예정일 공란, 101,815,859주, 85%, 가격범위 1,738,485,000,000~1,835,068,000,000원 확인|09-30·10-01 종가와 코스피는 로컬 원자료에서 계산, 공식 가격 원천 재열람 아님|09:50·10:37 시각/75,500원/-1.56% 출처 미확보. 장중 값은 별도 행이며 종가 수익률 칸은 비움. 05-28 보도·10-14 상장 완료는 기존 기록/사용자 진술 수준|
|EV18 SK 034730|기취득 보통주14,692,601주+우선주1,787주. 4,834,290,141,500원은 03-09 종가 평가, 장부가1,591,988,632,778원. 소각 예정일2027-01-04|03-11 종가359,500원, +2.42%, 코스피+1.40%, 단순차이+1.02%p 로컬 표시값 일치|16:56 미검증, 약20.1% 분모 확정 안 함. 상법 개정·타사 발표 영향을 분리하지 못함|
|EV19 LG에너지솔루션 373220|05-17 본문의 확정4.8GWh·금액유보, 관련02-05/03-04 미확정 공시 참조 확인. 2026-10-01 금액1,281,310,030,251원은 외화 매출누계의 정정일1,355.7원/USD 환산|4개 날짜 종가·수익률은 로컬 대조. 02-05 시장조정은 반올림 전 수익률끼리 차감하면 +1.30%p, 사용자 +1.31%p는 별도 보존|최초보도 02-04(기존)/02-05(사용자) 이력 충돌. 공식05-17 본문은02-05 관련 조회공시를 확인하나 02-04 선행 기사를 부정하지 않음. 15:50·09:28:55·거래량 미검증|

LG전자 증빙 사본은 LG의 자회사 주요경영사항 신고이다. 경제적 주체 LG전자와 신고인 LG를 구별했다. KIND ID와 DART 접수번호를 임의 매핑하지 않았다. 공급 추진 예상4GWh/1.4조원과 확정4.8GWh/금액 비공개, 2026 사후금액을 다른 단계로 유지했다.

## 파일과 재현

- `event_market_review.csv`: 10개 사건의 누적 검수, 승인/검증 분리
- `publication_timeline.csv`: 기존25행과 신규10행, 시각 검증 별도
- `market_observations.csv`: 기존13행과 신규 일별7행·장중1행
- `evidence_registry.csv`, `source_checks.json`: 기존 증빙과 재열람4개, 파일 SHA-256·본문·URL
- `market_claim_comparison.json`: 사용자 수치와 로컬 재계산값 모두 보존
- `market_input_provenance.json`: 외부 로컬 가격/지수 파일 해시. 역사 거래량은 없으며 현재 기업목록 거래량으로 대체하지 않음
- `active_events.csv`, `active_event_mapping.csv`: 기존 EV14 비활성/EV21 활성 유지, 3건 중요성 승인만 갱신
- `protected_before_sha256.json`: 이번 작업 전 보호 파일 해시

생성은 `eval/append_market_review_008_010.py` 일회성 실행. 기록은 `eval/record_market_review_008_010.py` 일회성 실행. 읽기 전용 재검증은 `python -B eval/validate_market_review_008_010.py`. 과거 3건/7건 검증기는 각 역사 버전을 검사한다.

## 실제 실행 결과
'''
    for run in runs:report+='\n`'+' '.join(run['command'][2:])+'` 종료코드 '+str(run['exit_code'])+'\n\n```text\n'+run['stdout']+run['stderr']+'\n```\n'
    report+='\n기존 README.txt 줄바꿈 해시 실패 및 팀원 코드 통합 보존 해시 실패는 아래 실제 unittest 출력으로 구분한다. 기대 해시나 기존 테스트는 수정하지 않았다.\n\n## 전체 작업트리 상태 (이전 미커밋 포함)\n\n```text\n'+stat+status+'```\n'
    (OUT/'review_report.md').write_text(report,encoding='utf-8')
    (OUT/'README.md').write_text('# fact-008~010 누적 조회본\n\n이전7건을 보존한 10건 버전입니다. [검증 보고서](review_report.md)를 먼저 읽어 주세요. 사용자 중요성 승인은 원문·시장 수치 검증 완료와 다릅니다. 공식 저장 원문4개 재열람, 가격은 로컬 CSV만 대조했으며 장중 관측·단순 시장조정·CAR를 구분합니다.\n',encoding='utf-8')
    print(json.dumps(dict(check=result['check'],returncodes=[r['exit_code'] for r in runs]),ensure_ascii=False))
if __name__=='__main__':main()
