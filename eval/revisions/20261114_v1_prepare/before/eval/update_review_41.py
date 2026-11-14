"""Explicit, one-time migration of position 41; never changes EDA/CAR inputs."""
import csv, hashlib, json, re, shutil
from pathlib import Path
import score

ROOT=Path(__file__).resolve().parents[1]
REV=ROOT/'eval/revisions/20261113_review_41'
BASE=ROOT/'research/disclosure_features/event_market_review'
OUT=BASE/'updates_20261113_rej001'
def dump(p,x): p.write_text(json.dumps(x,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def table(name,rows):
    keys=list(dict.fromkeys(k for r in rows for k in r))
    with (OUT/name).open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,keys);w.writeheader();w.writerows(rows)

def main():
    assert not (REV/'replacement.json').exists(), 'already applied'
    # All modified pre-existing files are backed up, including migration helpers.
    for n in ['eval/review_revision.py','eval/ev39_revision.py','eval/test_scoring.py']:
        p=REV/'before'/n;p.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ROOT/n,p)
    lines=(ROOT/'eval/golden_set.jsonl').read_bytes().splitlines(keepends=True)
    prior=json.loads(lines[40]);assert len(lines)==50 and prior['id']=='rej-001'
    rules=json.loads((ROOT/'eval/scoring_rules.json').read_text(encoding='utf-8'));oldrule=rules['items']['rej-001']
    # Verify uniqueness against all research CSVs, not only the current registry.
    ids=set()
    for p in (ROOT/'research/disclosure_features').rglob('*.csv'):
        with p.open(encoding='utf-8-sig',newline='') as f:
            for r in csv.DictReader(f):
                for k in ('event_id','사건 ID'):
                    if r.get(k):ids.add(r[k])
    eid='EV'+str(max(int(x[2:]) for x in ids if re.fullmatch(r'EV\d+',x))+1)
    assert eid not in ids
    docs=[('20250507800786','2025-05-07','INITIAL_LCIA','10630065','한수원이 한국전력에 약 11억달러 지급 등을 청구. 1,569,260,000,000원, 3.8%, 환율 1,426.6원. 한국전력은 청구금액에 동의하지 않음.'),
          ('20250508800713','2025-05-08','CASE_NUMBER_CORRECTION','10631973','LCIA Arbitration No : 256584 추가. 2025-05-07 제출 서류의 사건번호 정정.'),
          ('20260522800002','2026-05-22','FORUM_CHANGE_KCAB','11396213','2026-05-21 KCAB 신청. 약 11억달러, 1,660,670,000,000원, 3.37%, 환율 1,509.7원. 관련공시와 동일 중재이며 양 당사자 합의로 기관 변경, LCIA 취하 예정.'),
          ('20260522800906','2026-05-22','CASE_NUMBER_CORRECTION','11398191','KCAB/IA No. 26112-0010 추가. 2026-05-22 제출 서류의 사건번호 정정.'),
          ('20260623800004','2026-06-23','LCIA_WITHDRAWAL_KCAB_CONTINUES','11442454','2026-06-22 LCIA 절차 종료 결정 및 확인. 기관 변경 합의로 기존 사건 취하, 대한상사중재원에서 중재 진행. 판결·결정 금액 미기재.')]
    evidence=[];timeline=[];checks=[]
    for i,(doc,date,stage,dcm,finding) in enumerate(docs,1):
        url='https://dart.fss.or.kr/dsaf001/main.do?rcpNo='+doc
        viewer=f'https://dart.fss.or.kr/report/viewer.do?rcpNo={doc}&dcmNo={dcm}&eleId=0&offset=0&length=0&dtd=HTML'
        # This is a checked finding, explicitly NOT a claimed raw HTML snapshot.
        snapshot=OUT/'sources'/(doc+'.json')
        dump(snapshot,dict(document_id=doc,url=url,viewer_url=viewer,checked_date='2026-11-13',method='DART body directly read via HTTPS; cp949 decoded',snapshot_kind='CHECKED_FINDING_NOT_RAW_HTML',checked_finding=finding))
        evidence.append(dict(information_id=f'{eid}-I{i:02}',event_id=eid,company='한국전력공사',published_date=date,title=stage,url=url,citation_namespace='DART',document_id=doc,dart_rcept_no=doc,original_checked=True,checked_by='AI 공식 DART 본문 직접 대조',checked_date='2026-11-13',locator='정정표 및 본문 청구내용·청구금액·기타사항/판결결정내용',checked_finding=finding,source_snapshot='../'+snapshot.relative_to(ROOT).as_posix(),source_sha256=sha(snapshot)))
        timeline.append(dict(event_id=eid,information_id=f'{eid}-I{i:02}',stage_id=f'{eid}-T{i:02}',publication_date=date,occurrence_date='2026-05-21' if i in (3,4) else '2026-06-22' if i==5 else '2025-05-07' if i==1 else date,publication_datetime='',stage_type=stage,dart_rcept_no=doc,representative_rcept_no=docs[0][0],relationship='SAME_ECONOMIC_DISPUTE',content=finding,evidence_url=viewer,source_status='OFFICIAL_BODY_DIRECTLY_CHECKED',time_status='EXACT_OFFICIAL_TIME_UNCONFIRMED'))
    ownership=OUT/'sources/ownership.json'
    dump(ownership,dict(url='https://www.khnp.co.kr/main/contents.do?key=116',checked_date='2026-11-13',snapshot_kind='CHECKED_FINDING_NOT_RAW_HTML',checked_finding='한수원 공식 자본 및 주주현황: 한국전력공사 242,442,838주, 100%. 현행 페이지이며 과거 특정일의 별도 감사증거로 확대하지 않음.'))
    evidence.append(dict(information_id=eid+'-I06',event_id=eid,company='한국수력원자력',published_date='2026-11-13',publication_date_status='UNDATED_CURRENT_PAGE_CHECK_DATE_NOT_HISTORICAL_PUBLICATION',title='자본 및 주주현황',url='https://www.khnp.co.kr/main/contents.do?key=116',citation_namespace='OFFICIAL_COMPANY_WEB',original_checked=True,checked_by='AI 공식 홈페이지 대조',checked_date='2026-11-13',checked_finding='한국전력공사 100% 주주. 연결기업 전체의 확정 손실로 단정하지 않음.',source_snapshot='../'+ownership.relative_to(ROOT).as_posix(),source_sha256=sha(ownership)))
    answer='2025-05-07 한수원이 한국전력을 상대로 LCIA에 약 11억 달러의 중재를 신청했다. 최초 원화 환산액은 1,569,260,000,000원(자기자본 대비 3.8%)이고 2026년 환산액은 1,660,670,000,000원이다. 환율이 1,426.6원에서 1,509.7원으로 달라진 결과이며 달러 청구액 증액이 아니다. 2026-05-21 동일 분쟁을 KCAB에 신청해 05-22 공시했고, 두 기관의 사건번호 정정공시도 있다. 2026-06-22 기존 LCIA 절차를 취하하고 06-23 공시했으나 KCAB 중재는 계속된다. 취하는 실체적 분쟁 종결이나 지급의무 확정을 뜻하지 않는다. 한수원은 한국전력의 자회사이므로 청구액 전액을 한국전력 연결기업의 확정 손실로 단정할 수 없다.'
    g=dict(id='rej-001',type='변경이력',question='한국전력의 UAE 원전 운영지원 계약 관련 중재는 2025년 5월 최초 신청부터 2026년 중재기관 변경과 기존 절차 취하까지 어떻게 진행됐는가? 최초 청구금액과 후속 공시의 원화 환산금액이 달라진 이유를 설명하고, 청구금액과 확정 지급의무를 구분하시오.',answer=answer,answer_key=['2025-05-07','11억','1,569,260,000,000','1,660,670,000,000','환율','LCIA','KCAB','확정 손실로 단정할 수 없다'],numbers=[],must_cite=[x[0] for x in docs],must_not=['수익을 보장'],verified=True,verified_by='AI 공식 DART 5건 및 한수원 공식 주주현황 직접 대조; 중요성 승인과 별도',verified_date='2026-11-13',disputed=False,event_ids=[eid],group_ids=[eid],information_ids=[e['information_id'] for e in evidence],sample_ids=[],as_of='2026-11-13',evidence=evidence,importance_approved='PENDING',human_materiality_approved='PENDING',human_final_answer_review_status='PENDING',representative_rcept_no='20250507800786',representative_publication_date='2025-05-07',policy_reviewed=False,note='ID rej-001은 위치 보존용 legacy ID이며 거절 문항이 아님. 절차 설명의 관측 종료는 2026-06-23; 이후 최종 판정·지급 여부 미확인. 한수원 주주현황은 현행 페이지 확인. 중요성 승인 PENDING.',verification_reason=None)
    rule=dict(fingerprint=score.rubric_fingerprint(g),mode='complete_statement_allowlist',required_relations='2025-05-07 최초신청; 약11억달러; 최초1,569,260,000,000원/후속1,660,670,000,000원; 환율변경이며 달러증액아님; LCIA→KCAB; LCIA취하≠실체종결/지급확정; 모자회사 관계와 연결손실 구분',accepted_answers=[answer],aliases={},on_unmatched='manual_review',basis='사용자 확정 8요소를 모두 포함한 완전 진술만 자동 승인. 설명용 required_relations 자체를 판정기로 사용하지 않음.')
    rules['items']['rej-001']=rule
    lines[40]=(json.dumps(g,ensure_ascii=False)+'\n').encode('utf-8');(ROOT/'eval/golden_set.jsonl').write_bytes(b''.join(lines));dump(ROOT/'eval/scoring_rules.json',rules)
    dump(REV/'replacement.json',dict(prior_golden=prior,prior_rule=oldrule,golden=g,rule=rule,event_id=eid,reason='2026年 기관 변경 후보 대신 2025년 최초 신청을 대표 사건으로 선정. 41번만 교체; 중요성 승인 승계 없음.'))
    dataset=json.loads(re.search(r'<script id="dataset"[^>]*>(.*?)</script>',(ROOT/'actual_eda.html').read_text(encoding='utf-8'),re.S).group(1))
    selected=[dict(zip(dataset['columns'],r)) for r in dataset['rows'] if r[0] in [x[0] for x in docs]]
    first=next(r for r in selected if r['rcept_no']==docs[0][0]);assert [first[k] for k in ['selected','original_candidate','parse_status','event_date']]==[1,1,'ok','2025-05-08']
    dump(OUT/'eda_linkage.json',dict(source='actual_eda.html',sha256=sha(ROOT/'actual_eda.html'),config=dataset['config'],rows=selected,car_action='READ_ONLY_NO_RECALCULATION',chain_rule='Research link overrides no EDA data; all five receipts map to a single economic event',price_status='EDA exploratory; price adjustment UNVERIFIED; no direct KRX verification'))
    table('publication_timeline.csv',timeline)
    table('event_registry_additions.csv',[dict(event_id=eid,company='한국전력공사',stock_code='015760',corp_code='00159193',event_description='UAE 원전 운영지원용역계약 관련 한수원의 한국전력 대상 중재 신청',representative_rcept_no=docs[0][0],representative_publication_date=docs[0][1],importance_approved='PENDING',human_final_answer_review_status='PENDING',source_verified='true')])
    table('economic_event_links.csv',[dict(event_id=eid,information_id=t['information_id'],dart_rcept_no=t['dart_rcept_no'],representative_rcept_no=docs[0][0],relationship=t['relationship'],eda_chain_root=next((r['chain_root'] for r in selected if r['rcept_no']==t['dart_rcept_no']),'')) for t in timeline])
    prev=json.loads((BASE/'current_review.json').read_text(encoding='utf-8'))
    # Overlay: existing 38-event tables remain byte-identical, explicitly inherited.
    dump(OUT/'review_manifest.json',dict(parent_directory=prev['directory'],merge_key='event_id',new_event_ids=[eid],golden_position=41,question_id='rej-001',single_economic_event=True,importance_approved='PENDING'))
    dump(BASE/'current_review.json',dict(prev,version='20261113_rej001',directory=OUT.name,previous_version=prev['directory'],event_count=prev['event_count']+1,pending_materiality_events=prev['pending_materiality_events']+1,active_event_count=prev['active_event_count']+1,inherit_parent_tables=True))
    print(eid,json.dumps(first,ensure_ascii=False))
if __name__=='__main__':main()
