"""Apply the official-source review of positions 46-48, without collection/CAR."""
import csv
import hashlib
import json
import re
from copy import deepcopy
from decimal import Decimal
from pathlib import Path

import score

ROOT = Path(__file__).resolve().parents[1]
REV = ROOT / 'eval/revisions/20261113_review_4648'
BASE = ROOT / 'research/disclosure_features/event_market_review'
OUT = BASE / 'updates_20261113_rej006_008'
IDS = ['rej-006', 'rej-007', 'rej-008']


def dump(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def table(name, rows):
    keys = list(dict.fromkeys(k for r in rows for k in r))
    with (OUT / name).open('w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, keys); w.writeheader(); w.writerows(rows)


def definitions():
    return [dict(id='rej-006', event_id='EV11', company='SK이노베이션', stock='096770', corp='00631518', representative='20240717000415',
        question='SK이노베이션과 SK E&S의 2024년 합병은 어떤 구조와 합병비율로 결정됐으며, 합병신주 발행으로 주요 주주의 지분구조는 어떻게 달라졌는가? 최초 합병 결정과 실제 완료를 구분하여 설명하시오.',
        answer='2024-07-17 결정된 흡수합병은 SK이노베이션이 존속하고 SK E&S가 소멸하는 구조다. 합병비율 SK이노베이션:SK E&S=1:1.1917417은 SK E&S 보통주 1주당 SK이노베이션 보통주 1.1917417주를 배정한다는 뜻이다. 최초 합병신주 계획은 55,299,186주이며, 최초 합병가액은 각각 112,396원과 133,947원이다. SK이노베이션은 법정 기준시가, 비상장 SK E&S는 자산가치와 수익가치를 1:1.5로 가중평균한 본질가치로 평가했다. 최초 SK㈜ 지분 전망 약 55.9%와 후속 완료보고의 실제 기준을 구분한다. 2024-11-04 제출된 합병종료보고서상 합병기일은 2024-11-01, 주주총회 승인은 2024-08-27이며, 합병신주 55,299,186주를 반영한 보통주 총수는 95,735,590주에서 151,034,776주가 됐다. SK㈜는 신주 전체가 아닌 49,769,267주를 배정받아 보통주 34,679,907주·36.22%에서 84,449,174주·55.91%가 됐다. 최대주주 및 특수관계인 합계 보통주 지분 55.92%와 SK㈜ 단독 55.91%를 혼동하지 않는다. 우선주를 포함한 전체 발행주식수는 152,283,202주다. 완료보고의 지분율은 11월 4일 보고 기준으로 신주를 반영한 수치이며 이후 모든 시점의 지분율을 뜻하지 않는다. 합병으로 에너지 사업구조가 통합되지만 최대주주는 계속 SK㈜다.',
        sources=['20240717000415','20241104000246','20241108000353'], required=['20240717000415','20241104000246'],
        relations='존속/소멸·비율 방향·총신주와 SK 배정주식 구분·SK 단독 보통주 분모·계획/완료 구분',
        negatives=['SK E&S가 존속하고 SK이노베이션은 소멸했다.','SK이노베이션 1주당 SK E&S 1.1917417주를 배정했다.','합병신주 55,299,186주 전부를 SK㈜가 받았다.','합병은 2024-07-17 이미 완료됐다.'],
        unresolved='6/20 선행 보도·절대 최초 공개는 기존 EV11 미해결 기록 유지. 공시 시각은 공식 목록 분 단위17:27이며 초 단위 미확인. 신규 경제적 사건을 만들지 않고 EV11을 재사용. EDA에는 이 원공시의 정정이 연결되지 않았으며 다른 종속회사 합병을 같은 정정으로 보지 않음.'),
      dict(id='rej-007', event_id='EV44', company='대한항공', stock='003490', corp='00113526', representative='20230220800826',
        question='대한항공의 2023년 한진인터내셔널 출자는 어떤 목적으로 결정됐으며, 출자금과 기존 대여금·이자 상환은 어떤 관계인가? 최초 공시의 계획과 사업보고서에서 확인되는 출자·대여금 회수 결과를 구분하고, EDA에 연결된 정정공시 및 2024년 별도 출자와 혼동하지 않도록 설명하시오.',
        answer='대한항공은 2023-02-20 100% 자회사 Hanjin International Corp.(HIC)의 주주배정 유상증자에 참여해 400,000,000주를 현금 취득하기로 결정했다. 예정 취득금액은 934,344,000,000원으로 2021년말 자기자본 대비 13.61%이며, 2023-02-20 환율 1,297.7원/달러를 적용한 USD 720,000,000의 환산 계획이다. 취득 후 491,440,000주·100%를 유지하는 계획으로, HIC가 이 자금으로 대한항공에 대한 잔여 대여금 약 USD 606,000,000와 미지급이자 약 USD 108,000,000을 상환할 예정이었다. 이는 출자와 내부 대여금 회수가 연결된 구조이므로 두 금액을 별개 외부 투자로 합산하지 않는다. 최초 취득예정일은 2023-02-28이지만, 2023년 사업보고서는 실제 출자 거래일 2023-03-01과 취득액 950,760백만원을 기록한다. 공시 당시 예정 원화환산액과 사후 재무보고 금액을 구분하고 금액 차이를 추가 출자로 단정하지 않는다. 같은 사업보고서는 HIC 장기대여금 USD 606,200,000의 전액 감소와 기말 잔액 0을 기록한다. 이자 현금회수의 정확한 금액·일자 및 연결그룹 외부 순현금유출은 이 숫자만으로 확정하지 않는다. EDA가 연결한 2023-03-31부터 2024-02-14까지 여섯 정정은 원문상 2020-11-16 아시아나항공 인수 결정의 후속이므로 HIC의 조건 변경으로 연결하지 않는다. 2024-06-17의 HIC 추가 출자 551,070,769,410원은 SC은행 차입금 약 USD 400,000,000 상환 목적의 별도 결정이며 2023년 내부 대여금 회수 출자의 정정이 아니다. 그 2024년 공시의 6월 25일 취득일은 예정이므로 이 자료만으로 집행 완료를 단정하지 않는다.',
        sources=['20230220800826','20240313001650_section145','20240313001650_section89','20240313001650_section120','20240617800434','20230331801322','20240214800002'],
        required=['20230220800826','20240313001650','20240617800434','20230331801322','20240214800002'],
        relations='HIC100% 현금출자→내부대여금/이자상환 계획·원화 예정/실제 보고 차이·실제 출자 및 원금 감소·Asiana 잘못된 체인 제외·2024 SC은행 출자 별도',
        negatives=['HIC 출자금과 대여금 회수액은 별개 외부 투자이므로 합산한다.','2023-03-31 아시아나항공 정정은 HIC 출자 일정 변경이다.','2024년 HIC 출자는 2023년 출자의 금액 정정이다.','2023-02-28에 예정액 934,344,000,000원이 실제 납입된 것으로 확정됐다.'],
        unresolved='정확한 이자 현금회수액·일자와 그룹 외부 순현금유출은 미검증. 2024년 별도 출자의 완료 여부는 이번 확보된 결정만으로 확정하지 않음. HIC 결정 자체의 정정은 공식 본문 이력에서 발견하지 못했으며 미발견을 모든 정정 부존재의 증명으로 사용하지 않음. 질문은 검증된 거래구조·사후 보고 결과 중심으로 조정한 YES 판정.'),
      dict(id='rej-008', event_id='EV45', company='HD현대', stock='267250', corp='01205709', representative='20241011000438',
        question='HD현대가 2024년 발행한 교환사채의 주요 조건과 교환대상 주식은 무엇이며, 실제 교환권 행사 시 HD현대의 보유 지분과 사채 잔액은 어떻게 변화하는가? 교환사채와 전환사채의 차이를 고려하여 설명하시오.',
        answer='HD현대는 2024-10-11 제15회 무기명식 무보증 사모 교환사채 265,000,000,000원 발행을 결정했으며 자금용도는 채무상환이다. 표면·만기이자율은 각각 0%, 만기일은 2029-11-11이다. 교환대상은 HD현대가 보유한 HD현대일렉트릭 기존 보통주 717,125주이며 최초 교환가격은 주당 369,531원, 교환청구기간은 2024-11-12부터 2029-10-11까지다. 2026-11-11부터 매 3개월 조기상환청구가 가능하고 만기 원금은 100% 상환 조건이다. 주가 변동만을 이유로 한 교환가격 조정은 없으나 유상증자·주식분할 등 계약상 조정사유는 별도다. 2024년 사업보고서의 발행실적은 2024-11-11 발행액 265,000백만원과 일부 상환 상태를 기록하므로 최초 결정만 있는 사례가 아니다. 실제 행사 예로 2025-11-13 공식 보유보고는 2024-11-11 발행한 동일 교환사채의 교환에 따라 HD현대의 HD현대일렉트릭 주식이 8,118주 줄어 12,974,279주에서 12,966,161주가 됐다고 명시한다. 교환은 기존 보유주식을 사채권자에게 이전하므로 HD현대의 해당 보유주식·지분이 감소하고 행사분의 사채채무가 소멸하는 구조다. 전환사채처럼 신주를 발행하는 것으로 설명하지 않는다. 개별 행사의 주식수에 교환가격을 곱해 정확한 소멸 사채액이나 최신 잔액을 임의 역산하지 않으며, 최신 미상환 사채잔액·잔여 교환가능 주식수는 별도 원문 검증이 필요하다.',
        sources=['20241011000438','20250319001012_section123','kind_20251113002333'], required=['20241011000438','20250319001012','20251113002333'],
        relations='제15회 EB2650억/채무상환/HD일렉 기존717125주/369531원·2024발행과2025실제행사·기존주식이전≠CB신주·최신잔액 역산금지',
        negatives=['교환사채 행사로 HD현대일렉트릭 신주 8,118주가 발행됐다.','교환대상은 HD현대가 발행하는 신주다.','교환가격은 369,531달러다.','2026년에 새로 발행한 교환사채의 행사임이 확정됐다.'],
        unresolved='2026-07-01 공시로 6/30 교환8,118주·HD현대 12,772,903→12,764,785주 확인. 이 공시에는 회차/발행연도/교환가액이 없어 2024년 제15회와의 직접 연결은 미확인. 이를 새 2026년 사채라고도 단정하지 않음. 확정 정답의 실제 행사는 동일 발행연도를 명시한 2025-11-13 사례로 제한. 최신 사채잔액과 잔여 주식수 미확인으로 필수 정답에서 제외.')]


def apply():
    assert not (REV / 'replacements.json').exists(), 'Already applied'
    raw = (ROOT / 'eval/golden_set.jsonl').read_bytes().splitlines(keepends=True)
    assert len(raw) == 50 and [json.loads(x)['id'] for x in raw[45:48]] == IDS
    assert sum(json.loads(x)['verified'] is True for x in raw) == 36
    rules = json.loads((ROOT / 'eval/scoring_rules.json').read_text(encoding='utf-8'))
    # Detect all registered IDs. EV11 is the same merger already in the original research.
    known = set()
    for path in (ROOT / 'research/disclosure_features').rglob('*.csv'):
        with path.open(encoding='utf-8-sig', newline='') as f:
            for row in csv.DictReader(f):
                for k in ('event_id','사건 ID'):
                    if row.get(k): known.add(row[k])
    assert 'EV11' in known and 'EV44' not in known and 'EV45' not in known
    infos=[]; timeline=[]; links=[]; registries=[]; reviews=[]; approvals=[]; patches={}
    eda=json.loads((REV/'eda_candidates.json').read_text(encoding='utf-8'))
    for pos,c in enumerate(definitions(),45):
        eid=c['event_id'];evidence=[]
        for n,key in enumerate(c['sources'],1):
            m=json.loads((OUT/'sources'/f'{key}.json').read_text(encoding='utf-8'))
            assert hashlib.sha256((ROOT/m['file']).read_bytes()).hexdigest()==m['sha256']
            ident=m['document_id'];date=f'{ident[:4]}-{ident[4:6]}-{ident[6:8]}'
            iid=f'{eid}-R4648-I{n:02}'
            evidence.append(dict(information_id=iid,event_id=eid,company=c['company'],published_date=date,url=m['url'],document_id=ident,citation_namespace=m['citation_namespace'],dart_rcept_no=ident if m['citation_namespace']=='DART' else None,title=m.get('section_title',m['text'][:70]),original_checked=True,checked_by='AI 공식 본문 직접 대조',checked_date='2026-11-13',locator=m.get('section_title','본문 및 표'),checked_finding=m['text'][:1800],source_snapshot='../'+m['file'],source_sha256=m['sha256']))
            infos.append(dict(information_id=iid,event_id=eid,document_id=ident,citation_namespace=m['citation_namespace'],published_date=date,url=m['url'],source_sha256=m['sha256']))
            relationship='SAME_ECONOMIC_EVENT'
            if eid=='EV44' and key=='20240617800434':relationship='SEPARATE_2024_HIC_CAPITAL_INCREASE'
            if eid=='EV44' and key in ['20230331801322','20240214800002']:relationship='REJECTED_EDA_LINK_ASIANA_2020_EVENT'
            links.append(dict(event_id=eid,information_id=iid,document_id=ident,namespace=m['citation_namespace'],relationship=relationship,research_chain_root=c['representative'] if relationship=='SAME_ECONOMIC_EVENT' else ('20240617800434' if '2024_HIC' in relationship else ''),original_eda_unchanged='YES',url=m['url']))
            timeline.append(dict(event_id=eid,stage_id=f'{eid}-R4648-T{n:02}',information_id=iid,publication_date=date,document_id=ident,namespace=m['citation_namespace'],relationship=relationship,source_url=m['url'],content=m['text'][:2200]))
        prior=json.loads(raw[pos])
        g=dict(id=c['id'],type='변경이력',question=c['question'],answer=c['answer'],answer_key=[c['representative']],numbers=[],must_cite=c['required'],must_not=['수익을 보장'],verified=True,verified_by='AI 공식 공시·후속 보고서 직접 대조',verified_date='2026-11-13',disputed=False,event_ids=[eid],group_ids=[eid],information_ids=[e['information_id'] for e in evidence],sample_ids=[],as_of='2026-11-13',evidence=evidence,importance_approved='YES',human_materiality_approved='YES',human_approval_scope='USER_CONDITIONAL_APPROVAL_AFTER_OFFICIAL_VERIFICATION',human_final_answer_review_status='PENDING',policy_reviewed=False,representative_rcept_no=c['representative'],representative_publication_date=evidence[0]['published_date'],verification_reason=None,unresolved_supplement=c['unresolved'],note='46~48 공식 검수. 검증된 핵심 정답과 미검증 보조 사항 분리. 시장 반응은 인과효과가 아님.')
        # answer_key documents actual answer elements; receipt belongs in must_cite.
        g['answer_key']={'rej-006':['1:1.1917417','55,299,186','55.91%','2024-11-01'],'rej-007':['934,344,000,000','2023-03-01','950,760','606,200,000'],'rej-008':['265,000,000,000','369,531','717,125','2024-11-11','8,118']}[c['id']]
        rule=dict(fingerprint=score.rubric_fingerprint(g),mode='complete_statement_allowlist',required_relations=c['relations'],accepted_answers=[g['answer'],'공시 기준으로 정리하면 다음과 같습니다. '+g['answer']],aliases={},on_unmatched='manual_review',basis='공식 본문 직접 대조. 완전 진술 일치만 자동 승인; required_relations는 설명용. 모순·미확인 표현은 자동 승인하지 않음.',statement_forms=[dict(pattern=re.escape(score.norm(s)),reject=True,reason='거래구조·대상·단위·완료 상태 혼동') for s in c['negatives']])
        patches[c['id']]=dict(prior_golden=prior,prior_rule=rules['items'][c['id']],golden=g,rule=rule,negative_answers=c['negatives'],unresolved=c['unresolved'])
        ending=b'\r\n' if raw[pos].endswith(b'\r\n') else b'\n';raw[pos]=json.dumps(g,ensure_ascii=False).encode('utf-8')+ending;rules['items'][c['id']]=rule
        if eid!='EV11':registries.append(dict(event_id=eid,company=c['company'],stock_code=c['stock'],corp_code=c['corp'],event_description=c['question'],representative_rcept_no=c['representative'],importance_approved='YES',human_final_answer_review_status='PENDING'))
        reviews.append(dict(review_id=f'{eid}-R4648',event_id=eid,company=c['company'],fact_id=c['id'],related_existing_question_id='fact-006' if eid=='EV11' else '',materiality_label='YES',human_materiality_approved='YES',human_final_answer_review_status='PENDING',fact_verification_status='CORE_OFFICIAL_CHECKED',unresolved_issues=c['unresolved'],attribution_status='NOT_ESTABLISHED',car_status='READ_EXISTING_ONLY'))
        approvals.append(dict(question_id=c['id'],event_id=eid,importance_approved='YES',source_verified='true',final_answer_human_review='PENDING'))
    (ROOT/'eval/golden_set.jsonl').write_bytes(b''.join(raw));dump(ROOT/'eval/scoring_rules.json',rules);dump(REV/'replacements.json',patches)
    for n,rows in [('event_registry_additions.csv',registries),('information_registry_additions.csv',infos),('economic_event_links.csv',links),('publication_timeline.csv',timeline),('event_market_review.csv',reviews),('question_importance_approvals.csv',approvals)]:table(n,rows)
    dump(OUT/'review_manifest.json',dict(parent_directory='updates_20261113_rej003_005',new_event_ids=['EV44','EV45'],reused_event_ids=['EV11'],question_ids=IDS,merge_key='event_id',preserve_parent_reviews=True))
    pointer=json.loads((BASE/'current_review.json').read_text(encoding='utf-8'));pointer.update(version='20261113_rej006_008',directory=OUT.name,event_count=44,active_event_count=44,approved_materiality_events=37,pending_materiality_events=7,previous_version='updates_20261113_rej003_005');dump(BASE/'current_review.json',pointer)


def seal():
    baseline=json.loads((REV/'before_hashes.json').read_text(encoding='utf-8'));ledger={}
    for n,h in baseline.items():
        p=ROOT/n;assert p.is_file(),('deleted',n);now=hashlib.sha256(p.read_bytes()).hexdigest()
        if h!=now:
            b=REV/'before'/n;assert b.is_file() and hashlib.sha256(b.read_bytes()).hexdigest()==h,('no original backup',n)
            ledger[n]=dict(before_sha256=h,after_sha256=now)
    dump(REV/'authorized_changes.json',ledger);print('Existing files changed',len(ledger))


def supplement():
    eda=json.loads(re.search(r'<script id="dataset"[^>]*>(.*?)</script>',(ROOT/'actual_eda.html').read_text(encoding='utf-8'),re.S).group(1))
    stock_by={(r[0],r[1]):r for r in eda['prices']}
    dump(OUT/'eda_linkage.json',dict(source='actual_eda.html',sha256=hashlib.sha256((ROOT/'actual_eda.html').read_bytes()).hexdigest(),**json.loads((REV/'eda_candidates.json').read_text(encoding='utf-8'))))
    observations=[]
    for path in sorted((OUT/'sources').glob('price_*.json')):
        code,start,end=path.stem[len('price_'):].split('_')
        if code=='KOSPI':continue
        d=json.loads(path.read_text(encoding='utf-8')); ix_path=OUT/'sources'/f'price_KOSPI_{start}_{end}.json'
        ix={r[0]:r for r in json.loads(ix_path.read_text(encoding='utf-8'))['rows'][1:]}
        eid={'096770':'EV11','003490':'EV44','267250':'EV45'}[code]
        for previous,current in zip(d['rows'][1:],d['rows'][2:]):
            a,b=previous[0],current[0];sr=(Decimal(str(current[4]))/Decimal(str(previous[4]))-1)*100;mr=(Decimal(str(ix[b][4]))/Decimal(str(ix[a][4]))-1)*100
            date=f'{b[:4]}-{b[4:6]}-{b[6:]}'
            local=stock_by.get((code,date));match=bool(local and Decimal(str(local[2]))==Decimal(str(current[4])) and Decimal(str(local[3]))==Decimal(str(current[5])))
            observations.append(dict(observation_id=f'{eid}-R4648-O-{b}',event_id=eid,stock_code=code,previous_trading_date=f'{a[:4]}-{a[4:6]}-{a[6:]}',trading_date=date,previous_close_candidate_krw=previous[4],close_candidate_krw=current[4],volume=current[5],stock_return_percent=str(sr),market_return_percent=str(mr),market_adjusted_return_pp=str(sr-mr),source=path.relative_to(ROOT).as_posix(),market_source=ix_path.relative_to(ROOT).as_posix(),eda_close_volume_match=str(match).lower(),regular_session_close_confirmed_krw='',adjustment_basis='UNCONFIRMED',verification_status='PORTAL_AND_EDA_MATCH' if match else 'PORTAL_ONLY_OR_MISMATCH',car_status='NOT_CALCULATED',causal_attribution='NOT_ESTABLISHED'))
    table('market_observations.csv',observations)
    correction_ids=['20230331801322','20230630800435','20230927800375','20231102800174','20231227800685','20240214800002']
    dates=[('2023-03-31','2023-06-30'),('2023-06-30','2023-09-30'),('2023-09-30','2023-12-31'),('기존 조건','새 조건'),('2023-12-31','2024-03-31'),('2024-03-31','2024-12-20')]
    dates[3]=('기존 거래종결·계약금 조건','거래종결 연장·1,500억원 이행보증금 전환·조건부 영구CB/대여금 전환 등 합의')
    rows=[]
    for ident,(a,b) in zip(correction_ids,dates):
        m=json.loads((OUT/'sources'/f'{ident}.json').read_text(encoding='utf-8'))
        assert '2020-11-16' in m['text'] and '아시아나항공' in m['text']
        rows.append(dict(publication_date=f'{ident[:4]}-{ident[4:6]}-{ident[6:8]}',dart_rcept_no=ident,eda_chain_root='20230220800826',official_original_submission_date='2020-11-16',actual_target='아시아나항공',before=a,after=b,economic_meaning='기업결합 선행조건·거래종결 일정 변경' if ident!='20231102800174' else '계약금 위험배분·반환 및 조건부 자금전환의 실질적 조건 보완',importance='HIC에는 해당 없음; 아시아나 사건의 중요성은 별도 미승인',relationship_to_hic='NOT_SAME_EVENT',official_url=m['url'],source_sha256=m['sha256']))
    table('kal_correction_audit.csv',rows)
    pending=json.loads((OUT/'sources/20260701800627.json').read_text(encoding='utf-8'))
    dump(OUT/'hd_20260630_pending_link.json',dict(document_id='20260701800627',publication_date='2026-07-01',transaction_date='2026-06-30',shares_transferred=8118,holder_before=12772903,holder_after=12764785,holder_percent=35.41,source_url=pending['url'],source_sha256=pending['sha256'],bond_series_link='UNCONFIRMED_NO_SERIES_OR_ISSUE_DATE_IN_THIS_REPORT',not_used_in_required_answer=True,verified_actual_example='2025-11-13; KIND_document:20251113002333 explicitly names 2024-11-11 issuance'))
    augment_timeline()


def augment_timeline():
    def read(name):
        with (OUT/name).open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
    stages=read('publication_timeline.csv');infos=read('information_registry_additions.csv')
    additions=[('EV44','20230220800821','2023-02-20','2023-02-20T16:55:00+09:00','SAME_ECONOMIC_EVENT_EARLIER_OFFICIAL_PUBLICATION','EV44-R4648-I08'),('EV45','20260701800627','2026-07-01','2026-07-01T15:50:00+09:00','SERIES_LINK_UNCONFIRMED_NOT_REQUIRED_ANSWER','EV45-R4648-SI01')]
    for eid,ident,date,dt,relationship,iid in additions:
        m=json.loads((OUT/'sources'/f'{ident}.json').read_text(encoding='utf-8'))
        stages=[s for s in stages if s['information_id']!=iid];infos=[s for s in infos if s['information_id']!=iid]
        infos.append(dict(information_id=iid,event_id=eid,document_id=ident,citation_namespace='DART',published_date=date,url=m['url'],source_sha256=m['sha256']))
        stages.append(dict(event_id=eid,stage_id=iid.replace('-I','-T').replace('-SI','-ST'),information_id=iid,publication_date=date,publication_datetime=dt,datetime_precision='MINUTE; seconds padded, not independently measured',document_id=ident,namespace='DART',relationship=relationship,source_url=m['url'],content=m['text'][:2200]))
    table('publication_timeline.csv',stages);table('information_registry_additions.csv',infos)
    values={'EV11':('2024-07-17T17:27:00+09:00','2024-07-18','2024-06-20; prior EV11 lead-report record; absolute first unverified'), 'EV44':('2023-02-20T17:07:00+09:00','2023-02-21','2023-02-20T16:55:00+09:00; official HIC subsidiary capital increase'), 'EV45':('2024-10-11T16:10:00+09:00','2024-10-14','Earlier public report unconfirmed')}
    reviews=read('event_market_review.csv')
    for r in reviews:
        dt,reaction,earliest=values[r['event_id']]
        r.update(formal_disclosure_datetime=dt,datetime_precision='MINUTE; seconds padded',first_reaction_trading_date=reaction,earliest_publication_scope=earliest,market_verification_status='PORTAL_EDA_MATCH; NOT_DIRECT_KRX; SESSION_ADJUSTMENT_UNCONFIRMED')
    table('event_market_review.csv',reviews)



if __name__=='__main__':
    import sys
    if sys.argv[1:]==['--seal']:seal()
    elif sys.argv[1:]==['--supplement']:supplement()
    else:apply()
