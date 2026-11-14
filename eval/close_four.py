"""One-shot source-backed closure of EV29-EV32. No API, market or CAR code."""
import csv
from copy import deepcopy
import hashlib
import json
import re
import score
from close_four_revision import ROOT,REV
OUT=ROOT/'research/disclosure_features/event_market_review/closing_20261114_four'
IDS=('list-005','chg-001','chg-002','chg-003')


def dump(path,data):path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')


def table(name,rows):
    with (OUT/name).open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,list(dict.fromkeys(k for r in rows for k in r)));w.writeheader();w.writerows(rows)


def evidence(g,name,date,title,finding,namespace='DART',locator=None):
    d=json.loads((OUT/'sources'/f'{name}.json').read_text(encoding='utf-8'))
    assert hashlib.sha256((ROOT/d['file']).read_bytes()).hexdigest()==d['sha256']
    iid=g['event_ids'][0]+'-CLOSE4-'+name
    e=dict(event_id=g['event_ids'][0],information_id=iid,company={'EV29':'삼성화재','EV30':'기아','EV31':'두산에너빌리티','EV32':'신한지주'}[g['event_ids'][0]],
           published_date=date,title=title,url=d['url'],body_url=d.get('viewer_url',d['url']),
           document_id=d.get('document_id'),citation_namespace=namespace,
           dart_rcept_no=d.get('document_id') if namespace=='DART' else None,
           dart_mapping_status='No KIND/DART alias inferred',original_checked=True,checked_date='2026-11-14',
           checked_by='Codex: official body directly checked; human final review remains separate',locator=locator or title,
           checked_finding=finding,source_snapshot='../'+d['file'],source_sha256=d['sha256'])
    g['evidence'].append(e);g['information_ids'].append(iid)
    return e


def apply():
    assert not (REV/'replacements.json').exists(),'Already applied; original revision must not be overwritten'
    raw=(ROOT/'eval/golden_set.jsonl').read_bytes().splitlines(keepends=True)
    oldrules=json.loads((ROOT/'eval/scoring_rules.json').read_text(encoding='utf-8'));rules=deepcopy(oldrules)
    patches={};facts=[]
    for i,line in enumerate(raw):
        old=json.loads(line)
        if old['id'] not in IDS:continue
        g=deepcopy(old);ident=g['id']
        if ident=='list-005':
            g['answer']=('K-ICS 비율은 중장기 220% 이상, 지속가능한 ROE는 11~13%, 주주환원율은 2028년 50%를 목표로 한다. '
                '보유 자사주 비중은 2024년 15.9%에서 2028년 5% 미만으로 소각을 통해 축소하는 계획이다. '
                '4년간 균등 소각을 가정하면 매년 발행주식총수의 2.5~3.0% 수준(보통주 약 136만주/년)이라는 참고 예상이며, 실제 소각 규모와 시점 등 세부 실행계획은 시장상황에 따라 추후 결정한다. '
                '사업환경·규제변화·경영상 필요에 따라 변경 가능하며 목표를 이미 달성했거나 소각을 완료했다는 뜻이 아니다.')
            evidence(g,'samsung_valueup_2025','2025-01-31','삼성화재 2025 기업가치 제고 공식 계획서',
                     '12쪽 K-ICS220%이상/ROE11~13; 15쪽 그래프2024자사주15.9→2028 5.0↓; 환원50; 균등소각은 가정, 상세규모/시점 추후결정',
                     'COMPANY_IR', 'PDF 12·15·21쪽; 15쪽 그래프를 로컬 렌더링 이미지로 직접 확인')
            g['unresolved_issues']='핵심 목표·기한 검증 완료. 개별 연도 소각의 실제 완료는 질문 범위 밖이며 계획의 균등소각 참고 가정을 확정 일정으로 사용하지 않음.'
            g['official_publication_datetime']='2025-01-31T11:28:00+09:00'
            g['publication_time_basis']='DART 해당일 공식 목록 20250131800220; 기존 KIND 문서와 번호 동치 매핑을 만들지 않음'
            negatives=[g['answer'].replace('2028년 5% 미만','2025년 5% 미만'),g['answer'].replace('중장기 220% 이상','중장기 220% 미만'),g['answer']+' 2025년부터 매년 136만주 소각 완료가 확정됐다.']
        elif ident=='chg-001':
            g['question']=old['question'].replace('EV 판매목표, 영업이익 목표','EV 판매목표, 2030년 영업이익 목표')
            g['answer']=('2025-04-09 발표 계획은 2025~2029년 투자 42조원, 2030년 전체 판매 419만 대, EV 약 126만 대(정확히 125.9만 대), 2030년 영업이익 18조원 목표다. '
                '2026-04-09 발표 계획은 2026~2030년 투자 49조원, 2030년 전체 판매 413만 대, EV 100만 대, 2030년 영업이익 17조원 목표다. '
                '18조원과 17조원은 각각 발표한 2030년 회사 목표이며 2025년 또는 2026년 단년도 실제 이익이나 증권사 컨센서스가 아니다. '
                '투자계획의 대상기간이 달라 동일 기간 투자액이 7조원 늘었다고 단정할 수 없고 목표와 실제 실적을 구분한다.')
            evidence(g,'kia_2025_official','2025-04-09','2025 Kia CEO Investor Day 공식 회사 보도자료',
                     '8쪽 2030년 영업이익18조원; 투자2025~2029 42조원. 본문 행사일4/9와 지역 사이트 배포 경로4/21을 구분', 'COMPANY_PRESS_RELEASE','PDF 1·8쪽; 18조원의 대상연도는2030')
            evidence(g,'kia_ir_notice','2025-03-12','2025 CEO Investor Day 개최 안내','4월9일14:00 행사 및 자료 게재 예정; 실제 최초 업로드 시각을 보증하지 않음','KIND_document','기업설명회 개최 안내 1·8·9')
            g['unresolved_issues']='핵심 2030년 목표 검증 완료. 2025년 발표의18조는2025년 단년도 목표가 아님. 특정 목표 조정의 원인을 하나로 확정하지 않음; 실제 최초 자료 게시시각은 미확인.'
            g['supplemental_observations']=dict(actual_2025_operating_profit='약9.08조원',source='https://www.hyundaimotorgroup.com/en/news/kia-announces-2025-annual-and-fourth-quarter-business-results',published_date='2026-01-28',status='OFFICIAL_2025_ANNUAL_RESULTS_SEPARATE_FROM_2030_TARGET',original_2025_single_year_target='12.4조원은 별도2025연간가이던스; 본 질문의18조와 다름')
            negatives=[g['answer'].replace('2030년 영업이익 18조원','2025년 실제 영업이익 18조원'),g['answer'].replace('2026~2030년 투자 49조원','2025~2029년 투자 49조원'),g['answer']+' 동일 기간 투자가 정확히 7조원 증가했다.']
        elif ident=='chg-002':
            g['answer']=('2024-07-11 두산에너빌리티 투자사업부문을 두산로보틱스가 흡수하는 분할합병을 결정했다. '
                '두산밥캣 1주당 두산로보틱스 0.6317462주를 교부하는 별도 포괄적 주식교환은 주주·시장 의견과 거래 불확실성을 고려해 2024-08-29 철회했지만 분할합병 추진은 유지했다. '
                '2024-10-21 두산에너빌리티 1주당 교부할 두산로보틱스 주식의 분할합병비율을 0.0315651주에서 0.0432962주로 변경했다. '
                '이는 철회된 포괄적 주식교환비율의 변경이 아니라 분할합병비율 변경이다. '
                '2024-12-10 주가 하락에 따른 주식매수청구 부담과 승인 불확실성으로 남은 분할합병계약도 해제하고 절차를 중단했다. '
                '8월의 일부 철회를 전체 개편 취소로 해석하거나 철회된 거래를 완료로 처리하지 않는다.')
            g['answer_key']=old['answer_key']+['0.6317462','0.0315651','0.0432962']
            g['must_cite']=old['must_cite']+['20240829800492','20240829001253','20241021000165','20241210000298']
            for name,date,title,finding in [
                ('20240711000263','2024-07-11','최초 회사분할합병 결정','분할대상 투자사업부문·승계회사두산로보틱스; 1주당0.0315651'),
                ('20240829800492','2024-08-29','포괄적 주식교환 철회 정정','두산밥캣-두산로보틱스; 0.6317462→공란은 철회이지 다른 비율로 변경 아님'),
                ('20240829001253','2024-08-29','분할합병 결정 정정','포괄적 교환 철회 기재, 분할합병 유지'),
                ('20241021000165','2024-10-21','분할합병 비율 변경','로보틱스:에너빌리티1:0.0315651→1:0.0432962; 에너빌리티1주당로보틱스교부수량'),
                ('20241210000298','2024-12-10','분할합병 계약 해제','주가하락·주식매수청구권부담·승인불확실성; 계약효력 상실, 전체절차중단')]:evidence(g,name,date,title,finding)
            g['unresolved_issues']='핵심 단계·두 비율의 대상과 방향 검증 완료. 최종 공시15:04이며10:37은 조회요구 시각으로 구분. 7월15일 작성 문서는 공식 연결목록상7월16일 공개로 표시되어 별도 기록.'
            negatives=[g['answer'].replace('분할합병 추진은 유지했다','분할합병도 전부 완료했다'),g['answer'].replace('0.0432962','0.6317462'),g['answer']+' 10월21일에는 포괄적 주식교환비율을 상향했다.']
        else:
            g['question']=('신한지주의 2025년 7월 25일 자기주식 취득계획과 2026년 1월 30일 실제 취득 결과에서 예정 주식 수, 실제 취득 주식 수, 취득대금은 어떻게 달라졌으며 소각 장부가액과 어떻게 구분되는가?')
            g['answer']=('최초 신탁계약금액은 800,000,000,000원이고 예정 취득수량은 11,544,011주였다. '
                '계약기간은 2025-07-31부터 2026-01-30까지이며 계약 시작일이 실제 첫 매수일이라는 뜻은 아니다. '
                '1월30일 신탁해지 결과보고서상 실제 취득은 10,840,573주, 수수료를 제외한 체결금액은 799,999,984,300원이다. '
                '계획액보다 15,700원 적으며 보고서상 미달 사유는 주가단차다. '
                '이 금액은 같은 날 소각 공시의 소각 대상 주식 장부가액과 일치하지만 소각 시 신규 현금 유출을 뜻하지 않는다. '
                '신탁 취득분 전량이 소각 대상으로 연결되며 별도 기타 취득 자기주식 1주는 포함하지 않는다. '
                '수량 감소만으로 계획금액 축소라고 단정할 수 없고 2026-02-06은 1월30일 현재 소각 예정일이지 완료일이 아니다.')
            g['answer_key']=old['answer_key']+['15,700','주가단차','장부가액','수수료']
            g['must_cite']=old['must_cite']+['20260130000693','20260130000650']
            evidence(g,'20260130000693_section9','2026-01-30','신탁계약해지 결과보고서 취득 현황','10,840,573주;799,999,984,300원; 수수료 제외 체결금액; 법인계좌 반환','DART','4. 취득·처분 현황 및 주1·2')
            evidence(g,'20260130000693_section10','2026-01-30','신탁계약해지 결과보고서 예정 대비 실제','8000억원 대비15,700원 미달; 사유 주가단차','DART','5. 예정 내용과 실제 취득 일치 여부')
            evidence(g,'20260130000693_section11','2026-01-30','신탁해지 후 자기주식 보유','신탁취득분만10,840,573주;기존기타단주1주 제외','DART','6. 해지 후 보유 현황 주1~3')
            evidence(g,'20260130000650','2026-01-30','신탁계약 해지 결정','7/31~1/30계약기간; 실물10,840,573주 반환 후전량소각 예정')
            evidence(g,'20260130801379','2026-01-30','주식소각 결정 정정','같은 수량·소각예정금액은 현재 장부가액;2/6예정;발행주식485,494,934주;자본금감소없음')
            g['supplemental_observations']=dict(source='https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20260710800969',published_date='2026-07-10',scope='POST_CUTOFF_NOT_REQUIRED_ANSWER',finding='후속 별도5000억원 소각 정정에서 2026-02-06 기존10,840,573주 소각 완료를 명시;485,494,934→474,654,361주. 후속5000억원 취득과 이번8000억원을 합치지 않음')
            g['unresolved_issues']='핵심 취득금액·장부가액 동일성 및15,700원 차이 원인 검증 완료. 일별 실제 주문 시작·종료일과 수수료 포함 총현금유출은 이 보고서에 없어 확정하지 않음. 실제소각완료는 기준일 이후 별도 보조자료로만 기록.'
            negatives=[g['answer'].replace('수수료를 제외한 체결금액','수수료를 포함한 총현금유출액'),g['answer'].replace('10,840,573주','11,544,011주'),g['answer']+' 1월30일 소각으로 799,999,984,300원이 새로 지출됐다.']
        g.update(verified=True,source_verified=True,verified_by='Codex: official source body and attachments directly checked; human final review PENDING',verified_date='2026-11-14',verification_reason=None)
        g['revision_history']=old.get('revision_history',[])+[dict(date='2026-11-14',original_backup='revisions/20261114_close_four/before/eval/golden_set.jsonl',reason='Only missing official evidence added; economic meaning and human approval retained')]
        g['source_urls']=list(dict.fromkeys(e['url'] for e in g['evidence']))
        r=deepcopy(oldrules['items'][ident]);r.update(fingerprint=score.rubric_fingerprint(g),required_relations=g['answer'],accepted_answers=[g['answer'],'공개 내용을 정리하면 다음과 같습니다. '+g['answer']],basis='2026-11-14 official closure; whole-statement matches; unmatched remains manual_review')
        r['statement_forms']=oldrules['items'][ident].get('statement_forms',[])+[dict(pattern=re.escape(score.norm(x)),reject=True,reason='명시적 기간·대상·비율·금액·실행상태 모순') for x in negatives]
        patches[ident]=dict(prior_golden=old,prior_rule=oldrules['items'][ident],golden=g,rule=r,negative_answers=negatives)
        rules['items'][ident]=r;raw[i]=(json.dumps(g,ensure_ascii=False)+('\r\n' if line.endswith(b'\r\n') else '\n')).encode('utf-8')
        for e in g['evidence']:
            fresh='-CLOSE4-' in e['information_id']
            facts.append(dict(item_id=ident,event_id=g['event_ids'][0],existing_answer=old['answer'],element=e['checked_finding'],official_url=e['url'],document_id=e['document_id'],namespace=e['citation_namespace'],publication_date=e['published_date'],locator=e['locator'],result='NEW_OFFICIAL_BODY_CONFIRMED' if fresh else 'STORED_OFFICIAL_BODY_REOPENED',changed='SCOPE_OR_EVIDENCE_SUPPLEMENT; see replacements.json' if fresh else 'EXISTING_VALUE_RETAINED',snapshot=e['source_snapshot']))
    assert set(patches)==set(IDS)
    dump(REV/'replacements.json',patches)
    (ROOT/'eval/golden_set.jsonl').write_bytes(b''.join(raw));dump(ROOT/'eval/scoring_rules.json',rules)
    table('answer_element_checks.csv',facts)
    table('verification_inventory.csv',[dict(id=g['id'],event_ids=';'.join(g['event_ids']),verified=g['verified'],reason=g.get('verification_reason') or '') for g in score.read_jsonl(ROOT/'eval/golden_set.jsonl')])
    print('Only four items updated; verified',sum(g['verified'] for g in score.read_jsonl(ROOT/'eval/golden_set.jsonl')))


if __name__=='__main__':apply()
