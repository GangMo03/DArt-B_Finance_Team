"""Record authorized migration boundaries and actual checks without replacing old logs."""
import csv,json,re,subprocess,sys
from pathlib import Path
import score
from validate_review_1117 import ROOT,BASE,OUT,REV,sha,read,check
def dump(p,x):p.write_text(json.dumps(x,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
def table(name,rows):
    fields=list(dict.fromkeys(k for r in rows for k in r))
    with (OUT/name).open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fields);w.writeheader();w.writerows(rows)
def finalize():
    patch=json.loads((REV/'replacement.json').read_text(encoding='utf-8'))
    rule=patch['rule']
    conversion='확정된 팹 건설 투자액 5.2962조원보다 장기 총투자 계획액 20조원 이상이 더 큽니다. 건설비와 향후 장비투자를 포함하므로 합산하지 않습니다.'
    numeric='확정된 팹 건설 투자액 5296200000000원보다 장기 총투자 계획액 20000000000000원 이상이 더 큽니다. 건설비와 향후 장비투자를 포함하므로 합산하지 않습니다.'
    for text in [conversion,numeric]:
        if text not in rule['accepted_answers']:rule['accepted_answers'].append(text)
    rule['statement_forms']=[f for f in rule['statement_forms'] if f.get('reason')!='교체 전 고려아연 수량 답변은 새 문항 정답 아님']
    rule['statement_forms'].append(dict(pattern='(?:'+'|'.join(re.escape(score.norm(s)) for s in patch['prior_rule']['accepted_answers'])+')',reject=True,reason='교체 전 고려아연 수량 답변은 새 문항 정답 아님'))
    dump(REV/'replacement.json',patch)
    rules=json.loads((ROOT/'eval/scoring_rules.json').read_text(encoding='utf-8'));rules['items']['num-007']=rule;dump(ROOT/'eval/scoring_rules.json',rules)
    infos=read(OUT/'information_registry_additions.csv')
    for row in infos:
        if row['event_id']=='EV22':
            row.update(publication_date='2024-04-24',occurrence_date='2024-04-24',stage='CONSTRUCTION_DECISION' if row['information_id']=='EV22-I01' else 'LONG_TERM_PLAN',url=row['source_url'])
    table('information_registry_additions.csv',infos)
    timeline=read(OUT/'publication_timeline.csv')
    for r in timeline:
        if r['event_id']=='EV08':
            r['contract_reference']='EV08-DATA_CENTER_2' if r['stage_type']!='RENEWABLE_SEPARATE_CONTRACT' else 'EV08-RENEWABLE'
        if r['event_id']=='EV12' and r['stage_type']=='OFFER_RESULT':r['source_status']='SAVED_OFFICIAL_RESULT_BODIES_REOPENED_QUANTITIES_MATCHED'
        if r['event_id']=='EV22':r['source_status']='OFFICIAL_BODY_NEWLY_REOPENED' if r['stage_type']!='EARLIER_PROJECT_PLAN' else 'RELATED_NOTICE_REFERENCE_ONLY_NOT_2022_BODY'
    table('publication_timeline.csv',timeline)
    # Record exact source assertions, rather than treating user approval as source verification.
    checks=json.loads((OUT/'source_checks.json').read_text(encoding='utf-8'))
    assertions=[]
    for suffix,terms in [('00681.htm',['3,623,075','2,040,030']),('00654.htm',['4,140,657','2,331,302'])]:
        r=next(x for x in checks if x['event_id']=='EV12' and x['url'].endswith(suffix))
        assert all(t in r['body_text'] for t in terms)
        assertions.append(dict(event_id='EV12',url=r['url'],checked_terms=terms,status='MATCH'))
    for name,terms in [('m15x_kind.json',['5,296,200,000,000','2024-04-24']),('m15x_press.json',['20 trillion','equipment investment'])]:
        r=json.loads((OUT/'sources'/name).read_text(encoding='utf-8'));assert all(t in r['text'] for t in terms)
        assertions.append(dict(event_id='EV22',url=r['url'],checked_terms=terms,status='MATCH'))
    dump(OUT/'source_assertions.json',assertions)
    allowed={p.relative_to(REV/'before').as_posix():dict(before_sha256=sha(p),after_sha256=sha(ROOT/p.relative_to(REV/'before')),reason='User-authorized num007 replacement, additive review pointer, and version-aware preservation tests; no baseline expected hash changed') for p in (REV/'before').rglob('*') if p.is_file()}
    dump(REV/'authorized_changes.json',allowed)
    score.load_rules.cache_clear()

def run():
    assert not (OUT/'validation_results.json').exists(),'Do not overwrite existing recorded runs'
    finalize()
    runs=[]
    commands=[['eval/validate_review_1117.py'],['eval/validate_review_update.py'],['eval/validate_market_review_008_010.py'],['-c',"import sys,json;sys.path.insert(0,'research/disclosure_features/event_market_review');import validate_review;print(json.dumps(validate_review.check(),ensure_ascii=False))"],['-m','unittest','discover','-s','eval','-p','test*.py','-v'],['eval/validate_golden.py','--file','eval/golden_set.jsonl','--min-verified','33']]
    for args in commands:
        r=subprocess.run([sys.executable,'-B',*args],cwd=ROOT,capture_output=True,encoding='utf-8',errors='replace')
        runs.append(dict(command=args,exit_code=r.returncode,stdout=r.stdout,stderr=r.stderr))
    dump(OUT/'validation_results.json',dict(check=check(),runs=runs))
    write_report(runs)
    print(json.dumps(dict(check=check(),returncodes=[r['exit_code'] for r in runs]),ensure_ascii=False))

def write_report(runs):
    observations=read(OUT/'market_observations.csv')
    report='''# 11~17번 사용자 승인 검수 반영 (2026-11-12)

현재 누적 조회본은 `current_review.json`이 가리키는 이 폴더다. 과거 3건·7건·10건 데이터 및 기록은 보존했다. 이번 누적 검수는 경제적 중요성 사용자 승인17사건이며 골든셋50문항 전체 사람 최종 검수완료를 뜻하지 않는다.

## 사건 및 문항 처리

|번호/문항|사건|반영 결과와 출처 검증 수준|
|---|---|---|
|11 num-001|EV03 삼성전자|총10조 계획·우선3조 계획 및11-18 첫 정규장 반응. 2025-03사업보고서 사본을 재열람한 회고 근거이며11-15당시3조 전체 원문·장후시각 신규검증 아님. 골든셋 질문은2025-03 회고 기준 그대로 유지|
|12 num-002|EV04 삼성SDI|최초증자/1차146,200원/05-16선행보도/05-19최종140,000원 별도 단계. 정정본문은 기존 검증기록만 확인; 선행보도·주가반응 미검증. 발행가 산식 결과와 주가 인과 구별|
|13 num-003|EV06 현대차|08월정책과11-27구체취득결정 구분,7000억/3000억 계획. 기존 정답 검증기록 확인이며 이번 직접원문 재확보 아님.11-28종가·거래량 검증 대기|
|14 num-004|EV07 한화에어로스페이스|주주배정3.6조→2.3조, 별도제3자약1.3조 추진 구분. 원문은 기존 검증기록만 확인.04-08로컬수익률은 조사값과 반올림일치하나 주식분할·가격조정 기준은 미해결|
|15 num-005|EV08 LS ELECTRIC|동일 상대방이나 데이터센터2차와 신재생은 별개 `contract_reference`. 기존 검증기록만 확인.12-01정정은 데이터센터만 연결. 합산하거나 연결매출증가액으로 단정하지 않음|
|16 num-006|EV12 고려아연|가격조건과10-28회사/공동 예정·실제수량을 한 사건의 단계로 보존. 최초·정정·결과보고서 저장사본4개 직접 재열람, 결과수량 문자열 대조|
|17 num-007|EV22 SK하이닉스|원본4표에 없고 EV21까지 사용 중인 것을 확인하여 EV22 등록. KIND 신공시와 회사 공식 영어 발표를 신규 확보·해시 보관.49문항·49규칙 보존,새문항 원문검증은 새로 수행했고 사람 중요성승인만YES,사람 최종정답검수PENDING|

고려아연 수량 비교의 이전 질문·정답·규칙·근거는 `retired_num007_zinc_history.json` 및 revision의 원래50행 파일에 보존했다. 기존 num-006은 변경하지 않았다. EV12는 삭제/비활성화하지 않았으며 독립 사건은1개다. SK하이닉스 추가로 활성사건20→21,누적중요성승인10→17이다. EV14체코 비활성/EV21요금정책 활성 상태를 유지한다. 20건을 맞추려 다른 사건을 삭제하지 않았다.

## SK하이닉스 새 질문과 정답

질문: 2024년 4월 24일 SK하이닉스의 청주 M15X 투자 계획에서 확정된 팹 건설 투자액과 장기 총투자 계획액 중 어느 쪽이 더 큰가?

정답: 장기 총투자 계획액인 20조 원 이상이 확정된 팹 건설 투자액 5조 2,962억 원보다 크다. 장기 총투자액에는 건설비와 향후 장비투자가 포함되므로 두 금액을 합산해서는 안 된다.

- [KIND 건설 투자 결정](https://kind.krx.co.kr/external/2024/04/24/000613/20240424001620/61361.htm): 5,296,200,000,000원. SK스퀘어의 자회사 SK하이닉스 주요경영사항 신고이며 SK스퀘어 직접 투자로 기록하지 않음. 결정금액은 집행완료·불변금액을 뜻하지 않음.
- [SK하이닉스 공식 발표](https://news.skhynix.com/en/sk-hynix-to-produce-dram-from-m15x-in-cheongju/): 건설약5.3조와 순차장비투자 포함 장기20조원 초과 계획. 2022선행계획은 KIND의 관련공시 참조로만 확인; 당시본문 미재열람. 정확 최초시각·두 공식출처 선후는 미확정.
- event/group=`EV22`,information=`EV22-I01`(KIND)/`EV22-I02`(회사발표),종목=`000660`. sample_id는 원본샘플을 임의생성하지 않고 빈 목록. 원본 연구CSV 대신 확장 등록부에 정보ID와 출처를 등록.
- 완전진술 허용목록·제한된 전체문장 문법으로 수치·단위·하한·방향·합산금지를 검사. 정확5.2962조 환산 허용. 다른 추가문장은manual_review. 기존 고려아연 답변은 명시적 오답. score.py는 변경하지 않음.
- 인용기 제한: 회사 보도자료는 원문증빙에 저장하지만 현행 scorer는 KIND/DART만 지원한다. 필수인용은 확인한 KIND번호이며 회사발표 URL을 예측citations에 넣으면 오답 처리된다. 이 한계는 이번 범위에서 수정하지 않았다. KIND와 DART 대응번호를 생성하지 않음.

## 시장 관측과 미해결

로컬 주가·코스피 CSV를 전거래일 종가대비 재계산했다. 공식 거래소 원천을 새로 열람한 것은 아니며 조정가격 기준·거래량은 미검증이다. 사용자 수치와 재계산 수치를 별도 보존하고, 단순수익률 차이를 CAR나 인과효과로 부르지 않았다. 삼성전자11-15 장중을 사후반응으로 사용하지 않았다. SK하이닉스04-25실적과 미국반도체주 약세를 동시영향으로 기록했다.

|사건|날짜|로컬 종가|주가%|코스피%|단순 시장조정%p|조사값 일치|
|---|---|---:|---:|---:|---:|---|
'''
    for r in observations:
        if r['event_id'] in {'EV03','EV04','EV06','EV07','EV08','EV12','EV22'}:report+='|'+ '|'.join(r.get(k,'') for k in ['event_id','end_date','local_end_close_krw','stock_return','market_return','market_adjusted_return','user_display_match'])+'|\n'
    report+='''
LS ELECTRIC11-27은 반올림 전 수익률 차감시+3.47%p,조사값+3.46%p라 확정하지 않았다. 한화에어로스페이스04-08은 로컬표시값+8.72%/+8.46%p가 일치하지만 기사별차이와 조정기준은 미해결로 유지한다. 삼성SDI최종가 시장반응은 관측행을 만들지 않았다. 거래량은 생성하지 않았다.

## 보존과 재현

원본CSV7·score.py·src·기존10건CSV는 시작해시 그대로 검사한다. `eval/revisions/20261112_review_1117/before/`에는 변경한 기존파일만1회 백업하고, `before_hashes.json`/`authorized_changes.json`에 실제 전후 해시를 기록했다. 이전 기대해시·이전 revision파일은 수정하지 않았다. 역사회귀는 이전 고려아연 질문으로 재생하고 새SK하이닉스는 별도 회귀로 검사한다. 검증코드의 보존검사는 승인된 전후변경만 인식하도록 확장했으며 팀원코드 해시실패를 면제하지 않았다.

주요 파일: `event_market_review.csv`, `publication_timeline.csv`, `market_observations.csv`, `evidence_registry.csv`, `active_events.csv`, `active_event_mapping.csv`, `event_registry_additions.csv`, `information_registry_additions.csv`, `source_checks.json`, `source_assertions.json`, `user_review_claims.json`, `retired_num007_zinc_history.json`, `sources/`, `validation_results.json`.

읽기 전용 재검증: `python -B eval/validate_review_1117.py`. 생성 스크립트는 일회성이며 기존 결과를 덮어쓰지 않는다.

## 실제 실행 결과
'''
    for r in runs:report+='\n`'+' '.join(r['command'])+'` 종료코드'+str(r['exit_code'])+'\n\n```text\n'+r['stdout']+r['stderr']+'\n```\n'
    status=subprocess.run(['git','-c','safe.directory='+ROOT.as_posix(),'status','--short'],cwd=ROOT,capture_output=True,encoding='utf-8').stdout
    stat=subprocess.run(['git','-c','safe.directory='+ROOT.as_posix(),'diff','--stat'],cwd=ROOT,capture_output=True,encoding='utf-8').stdout
    changed=json.loads((REV/'authorized_changes.json').read_text(encoding='utf-8'))
    report+='\n## 이번 변경 파일\n\n'+'\n'.join('- `'+n+'`' for n in changed)+'\n\n신규 스크립트: apply_review_1117.py,record_review_1117.py,validate_review_1117.py,test_review_1117.py. 새누적폴더 및 최소revision기록 추가.\n\n## Git 상태 (기존 미커밋 포함)\n\n```text\n'+stat+status+'```\n'
    (OUT/'review_report.md').write_text(report,encoding='utf-8')
    (OUT/'README.md').write_text('# 11~17번 누적 검수\n\n현재17사건·활성21사건. [검증 보고서](review_report.md)에 승인·원문·시장검증 상태를 구분했습니다. 이전10건은 그대로 포함하고 원본 연구표는 수정하지 않았습니다.\n',encoding='utf-8')

if __name__=='__main__':run()
