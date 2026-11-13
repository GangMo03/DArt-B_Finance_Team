"""Read-only integrity validation and explicit recording of the 18–23 migration."""
import csv,hashlib,json,subprocess,sys
from pathlib import Path
from decimal import Decimal
import score
from review_revision import top_before
from review_1823 import ROOT,BASE,OLD,OUT,REV,IDS,read,sha,dump

def seal():
    """Record actual hashes only for files backed up before authorized changes."""
    before=json.loads((REV/'before_hashes.json').read_text(encoding='utf-8'))
    ledger={}
    for p in (REV/'before').rglob('*'):
        if not p.is_file():continue
        name=p.relative_to(REV/'before').as_posix()
        assert sha(p)==before[name],name
        ledger[name]=dict(before_sha256=sha(p),after_sha256=sha(ROOT/name),reason='Explicit 18–23 question replacement, current pointer, and version-aware regression maintenance; historical expected hashes unchanged')
    dump(REV/'authorized_changes.json',ledger)

def check():
    hashes=json.loads((REV/'before_hashes.json').read_text(encoding='utf-8'));ledger=json.loads((REV/'authorized_changes.json').read_text(encoding='utf-8'))
    for name,old in hashes.items():
        assert hashlib.sha256(top_before(ROOT/name)).hexdigest()==(ledger[name]['after_sha256'] if name in ledger else old),name
        if name in ledger:assert sha(REV/'before'/name)==old
    original=(REV/'before/eval/golden_set.jsonl').read_bytes().splitlines(keepends=True)
    current=top_before(ROOT/'eval/golden_set.jsonl').splitlines(keepends=True)
    assert len(original)==len(current)==50
    gs={r['id']:r for r in map(json.loads,current)};patch=json.loads((REV/'replacements.json').read_text(encoding='utf-8'))
    for a,b in zip(original,current):
        ident=json.loads(a)['id'];assert ident==json.loads(b)['id']
        if ident not in IDS:assert a==b,ident
        else:assert json.loads(b)==patch[ident]['golden']
    oldrules=json.loads((REV/'before/eval/scoring_rules.json').read_text(encoding='utf-8'));nowrules=json.loads(top_before(ROOT/'eval/scoring_rules.json').decode('utf-8'))
    assert set(oldrules['items'])==set(nowrules['items'])
    for ident,r in oldrules['items'].items():
        assert nowrules['items'][ident]==(patch[ident]['rule'] if ident in IDS else r),ident
        assert nowrules['items'][ident]['fingerprint']==score.rubric_fingerprint(gs[ident]),ident
    assert gs['num-007']['event_ids']==['EV22'] and gs['fact-007']['event_ids']==['EV21']
    assert sum(r['verified'] for r in gs.values())==32
    assert not gs['num-013']['verified'] and gs['num-013']['event_ids']==['EV13']
    assert all(gs[i]['human_materiality_approved']=='PENDING' for i in IDS)
    groups={n:read(OUT/(n+'.csv')) for n in ['event_market_review','publication_timeline','market_observations','evidence_registry']}
    for name,key in [('event_market_review','event_id'),('publication_timeline','stage_id'),('market_observations','observation_id'),('evidence_registry','evidence_id')]:
        rows=groups[name];assert len(rows)==len({r[key] for r in rows}),name
        current_by={r[key]:r for r in rows}
        for r in read(OLD/(name+'.csv')):assert all(current_by[r[key]][k]==v for k,v in r.items()),r[key]
    reviews=groups['event_market_review'];assert len(reviews)==23
    assert sum(r['human_materiality_approved']=='YES' for r in reviews)==17
    assert sum(r['human_materiality_approved']=='PENDING' for r in reviews)==6
    assert len(read(OUT/'active_events.csv'))==24
    active={r['event_id'] for r in read(OUT/'active_events.csv')}
    assert {'EV01','EV02','EV04','EV08','EV12','EV13','EV21','EV22','EV23','EV24','EV25'}<=active and 'EV14' not in active
    for r in reviews:assert r['car_status']=='NOT_CALCULATED'
    for r in groups['market_observations']:
        if r['event_id'] not in {'EV16','EV20','EV23','EV24','EV25','EV13'}:continue
        assert r['car_status']=='NOT_CALCULATED' and r['causal_attribution']=='NOT_ESTABLISHED'
        if r.get('local_stock_return_percent'):
            assert abs(Decimal(r['local_stock_return_percent'])-Decimal(r['local_market_return_percent'])-Decimal(r['local_market_adjusted_return_pp']))<Decimal('1e-20')
    assert not any(r['event_id']=='EV20' for r in groups['market_observations'])
    assert not any(r['event_id']=='EV16' and r.get('end_date')=='2026-09-14' for r in groups['market_observations'])
    infos={r['information_id'] for r in read(OUT/'information_registry_additions.csv')}|{r['information_id'] for r in read(BASE.parent/'information_history.csv')}
    for i in IDS:
        assert set(gs[i]['information_ids'])<=infos
        for e in gs[i]['evidence']:
            if e.get('source_snapshot'):assert sha(ROOT/'eval'/e['source_snapshot'])==e['source_sha256']
    assert sha(ROOT/'eval/score.py')==hashes['eval/score.py']
    return dict(status='PASS',golden_count=50,verified_count=32,changed_questions=sorted(IDS),unchanged_question_and_rule_count=46,review_records=23,approved_materiality_events=17,pending_materiality_events=6,active_events=24,new_events=['EV23','EV24','EV25'],prior_17_records_preserved=True,scorer_original_csvs_and_team_code_preserved=True,hmm_complete_answer_verified=False)

def record():
    assert not (OUT/'validation_results.json').exists()
    seal();score.load_rules.cache_clear();results=[]
    commands=[['eval/validate_review_1823.py'],['eval/validate_review_1117.py'],['eval/validate_review_update.py'],['eval/validate_market_review_008_010.py'],['-c',"import sys,json;sys.path.insert(0,'research/disclosure_features/event_market_review');import validate_review;print(json.dumps(validate_review.check(),ensure_ascii=False))"],['-m','unittest','discover','-s','eval','-p','test*.py','-v'],['eval/validate_golden.py','--file','eval/golden_set.jsonl','--min-verified','32']]
    for args in commands:
        r=subprocess.run([sys.executable,'-B',*args],cwd=ROOT,capture_output=True,encoding='utf-8',errors='replace');results.append(dict(command=args,exit_code=r.returncode,stdout=r.stdout,stderr=r.stderr))
    payload=dict(check=check(),runs=results);dump(OUT/'validation_results.json',payload);report(payload)
    print(json.dumps(dict(check=payload['check'],returncodes=[r['exit_code'] for r in results]),ensure_ascii=False))

def report(payload):
    old=json.loads((REV/'replacements.json').read_text(encoding='utf-8'))
    lines=['# 18~23번 공시 검수 누적 및 문항 교체 (2026-11-13)','',
    '현재 조회본은 이 폴더이며 상위 current_review.json에 연결했다. 이전17건의 사건·공개이력·관측·증빙 행은 그대로 보존했다. 기존17건 중요성 승인 YES, 이번6건은 모두 PENDING이다. 원문검증과 중요성 승인을 구분한다.','',
    '|문항|사건|처리|원문 검증|','|---|---|---|',
    '|num-008|EV16 삼성E&A|질문·정답·규칙 그대로|저장DART본문 재열람: 본사2,486,579,757,834원·27.54%,법인포함약4.7조.09-09체결/09-11공개 분리,본사금액은전체포함|',
    '|num-009|EV20 대한항공|질문·정답·규칙 그대로|공식KIND새로확보:777-9 20+787-10 20확정/787-10옵션10;29,785,272,479,000원은Boeing2024년List가격 환산.실지급액아님|',
    '|num-010|EV23 KB금융|독립사건 신규등록·질문교체|10-24공식KIND와당일IR설명 재대조.연말13%초과자본→다음해배당·상반기매입/소각,하반기13.5%초과자본→추가매입/소각|',
    '|num-011|EV24 POSCO홀딩스|독립사건 신규등록·질문교체|07-12 DART기보유소각1,691,425주와KIND신규매입후소각255,428주 모두확보.예정·집행완료구별|',
    '|num-012|EV25 셀트리온|독립사건 신규등록·질문교체|09-23회사공식발표:미국법인인수,약4600억은초기운영비등총7000억에포함.별도추가증설최소7000억은초기총액과별개|',
    '|num-013|EV13 HMM|기존사건 유지·질문확장|07-08기사 원문전재확보.발레·25년협상·8척·성사시4조추정.07-09지면해명→09-08확정은동일기사제목·관련공시연결 확인.확정본문에8척/선박별25년미기재이므로전체정답미검증|','',
    '골든셋50문항 유지. 검증완료는33→32: 새HMM질문은추가조건전체를입증하지못해 verified=false. KB·POSCO·셀트리온은새공식근거로전체정답을재검증하여 verified=true이며이전상태를승계한것이아니다. 사용자 최종중요성승인은6건모두 PENDING이다.','',
    '활성사건21→24: 신규EV23/24/25추가. 기존HD현대중공업·LS ELECTRIC·삼성SDI·한화오션은삭제하지않았다. EV14체코비활성/EV21요금정책활성,EV22하이닉스도유지했다. 원본CSV7개는변경하지않고확장등록부에새event/information을기록했다. 새문항 sample_ids는빈목록이며기존샘플ID를가상으로재사용하지않았다.','',
    '## 변경된 질문·정답과 채점','']
    for ident,patch in old.items():
        g=patch['golden'];lines+=['### '+ident,'',g['question'],'',g['answer'],'',f"verified={g['verified']}; 사람 중요성 승인=PENDING. 완전문장 승인/제한된 전체문장 문법과 manual_review 유지. 이전답변은더이상자동정답아님.",'']
    lines+=['KB는숫자13/13.5만나열하면보류. 연말/다음연도/하반기와초과자본조건을요구한다. CET1수치의구조화단위는정확기준임을명시하여기존%반올림오차를허용하지않는다. POSCO는주체별수량및신규현금매입계획·미완료상태를요구한다. 셀트리온은0.46조/0.7조정확환산을승인하되포함관계·중복합산금지가필수다. HMM은후보정답이있어도 verified=false가우선하여자동정답처리하지않는다. score.py는변경하지않았다.','',
    '현행인용기는DART/KIND만지원한다. 셀트리온공식발표URL을예측citations에넣으면오답이되는기존한계가있다. 셀트리온은허위접수번호없이must_cite빈목록과회사증빙을보관했다. KB보조IR·HMM언론URL도인용기미지원. KB금융추가와기존금융업수집제외거절정책의범위정합성은별도사람검토가필요하며이번에정책을임의변경하지않았다.','',
    '## 시장 관측·미해결','',
    '가격은기존로컬주가/코스피CSV만재계산했다. 공식거래소시세를새로확인한것이아니므로공식검증완료로표시하지않았다. 원자료에KB금융시계열이없어10-25조사값은미검증이다. 거래량을생성하지않았고대한항공시장관측·삼성E&A09-14는만들지않았다. 모든시장조정은단순종가수익률차이며CAR/독립인과효과가아니다.','',
    '|사건|날짜|로컬주가%|코스피%|시장조정%p|사용자주가%|사용자시장조정%p|검증상태|','|---|---|---:|---:|---:|---:|---:|---|']
    for r in read(OUT/'market_observations.csv'):
        if r['event_id'] in {'EV16','EV20','EV23','EV24','EV25','EV13'}:lines.append('|'+ '|'.join(r.get(k,'') for k in ['event_id','end_date','stock_return','market_return','market_adjusted_return','user_stock_return','user_market_adjusted_return','verification_status'])+'|')
    lines+=['','三星E&A9月11日장전정확시각/최초보도선후는미확인.대한항공MOU와03-21~24선행발표본문은일부미확인. KB실적·POSCO경영전략·셀트리온CMO동시발표를별도기록. HMM6월선박투자와협상단계는후속본문참조/사용자기록으로구분하고,25년/척·8척·순차운송의공식추가근거확보전확정하지않았다.7월8일온라인과7월9일지면발생일도구분했다.','',
    '## 검증·원본 보존','',
    '기존1~17번과다른46문항·46규칙,원본CSV7개·score.py·src및기존검수CSV의시작해시를검사했다. 교체전4문항/규칙은revision에보존. 과거테스트는그질문의과거fixture로재생하고현재질문은신규회귀로검증한다. 이전기대해시는수정하지않는다.','']
    lines=[s.replace('三星E&A','삼성E&A') for s in lines]
    for r in payload.get('final_runs',payload['runs']):lines+=['`'+' '.join(r['command'])+'` 종료코드 '+str(r['exit_code']),'','```text',r['stdout']+r['stderr'],'```','']
    ledger=json.loads((REV/'authorized_changes.json').read_text(encoding='utf-8'))
    lines+=['## 변경한 기존 파일','']+['- `'+name+'`' for name in ledger]+['','신규: eval/review_1823.py,eval/validate_review_1823.py,eval/test_review_1823.py; 이조회본폴더와최소revision기록.','',
    '## 최종 Git 상태 (기존 미커밋 포함)','', '```text']
    for args in [['diff','--stat'],['status','--short']]:lines.append(subprocess.run(['git','-c','safe.directory='+ROOT.as_posix(),*args],cwd=ROOT,capture_output=True,encoding='utf-8').stdout)
    lines+=['```',''];(OUT/'review_report.md').write_text('\n'.join(lines),encoding='utf-8')
    (OUT/'README.md').write_text('# 18~23번 누적 검수\n\n[검증 보고서](review_report.md)를 먼저 읽어 주세요. 전체23개 기록 중중요성승인17건,대기6건.활성24사건.골든셋50문항중32검증.HMM확장질문은전체근거미확보로미검증.이전자료는별도버전으로보존했습니다.\n',encoding='utf-8')

if __name__=='__main__':record() if '--record' in sys.argv else print(json.dumps(check(),ensure_ascii=False,indent=2))
