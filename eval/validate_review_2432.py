"""Validate/record only this explicit migration; historical artifacts stay immutable."""
import json, hashlib, subprocess, sys
from decimal import Decimal
from review_2432 import ROOT,BASE,OLD,OUT,REV,IDS,ALL_IDS,read,sha,dump
import score
from review_revision import response_before

def seal():
 before=json.loads((REV/'before_hashes.json').read_text(encoding='utf-8'));ledger={}
 for p in (REV/'before').rglob('*'):
  if not p.is_file():continue
  name=p.relative_to(REV/'before').as_posix();assert sha(p)==before[name]
  ledger[name]=dict(before_sha256=sha(p),after_sha256=sha(ROOT/name),reason='User-authorized 24–32 migration or version-aware historical regression maintenance; historical expectations unchanged')
 dump(REV/'authorized_changes.json',ledger)

def check():
 before=json.loads((REV/'before_hashes.json').read_text(encoding='utf-8'));ledger=json.loads((REV/'authorized_changes.json').read_text(encoding='utf-8'))
 for name,h in before.items():
  assert hashlib.sha256(response_before(ROOT/name)).hexdigest()==(ledger[name]['after_sha256'] if name in ledger else h),name
  if name in ledger:assert sha(REV/'before'/name)==h
 raw=response_before(ROOT/'eval/golden_set.jsonl').splitlines(keepends=True);original=(REV/'before/eval/golden_set.jsonl').read_bytes().splitlines(keepends=True)
 assert len(raw)==len(original)==50
 gs={g['id']:g for g in map(json.loads,raw)};repl=json.loads((REV/'replacements.json').read_text(encoding='utf-8'))
 for a,b in zip(original,raw):
  ident=json.loads(a)['id'];assert json.loads(b)['id']==ident
  if ident not in IDS:assert a==b,ident
  else:assert json.loads(b)==repl[ident]['golden']
 oldr=json.loads((REV/'before/eval/scoring_rules.json').read_text(encoding='utf-8'))['items'];newr=json.loads(response_before(ROOT/'eval/scoring_rules.json'))['items']
 for ident,r in oldr.items():
  assert newr[ident]==(repl[ident]['rule'] if ident in IDS else r),ident
  assert newr[ident]['fingerprint']==score.rubric_fingerprint(gs[ident]),ident
 groups={n:read(OUT/(n+'.csv')) for n in ['event_market_review','publication_timeline','market_observations','evidence_registry']}
 for name,key in [('event_market_review','event_id'),('publication_timeline','stage_id'),('market_observations','observation_id'),('evidence_registry','evidence_id')]:
  rows=groups[name];assert len(rows)==len({r[key] for r in rows}),name
  by={r[key]:r for r in rows}
  for r in read(OLD/(name+'.csv')):assert all(by[r[key]].get(k)==v for k,v in r.items()),r[key]
 reviews=groups['event_market_review'];assert len(reviews)==32
 assert sum(r['human_materiality_approved']=='YES' for r in reviews)==26
 assert sum(r['human_materiality_approved']=='PENDING' for r in reviews)==6
 approvals=read(OUT/'question_importance_approvals.csv');assert len(approvals)==9 and {r['question_id'] for r in approvals}==set(ALL_IDS)
 assert all(r['importance_approved']=='YES' for r in approvals)
 assert gs['list-003']['event_ids']==['EV15']
 active=read(OUT/'active_events.csv');assert len(active)==len({r['event_id'] for r in active})==32
 oldactive={r['event_id'] for r in read(OLD/'active_events.csv')};assert oldactive<={r['event_id'] for r in active}
 newids={repl[i]['golden']['event_ids'][0] for i in IDS};assert len(newids)==8 and newids.isdisjoint(oldactive)
 infos=read(OUT/'information_registry_additions.csv');originalinfos=read(BASE.parent/'information_history.csv');assert len(infos)==len({r['information_id'] for r in infos})
 lookup={r['information_id']:r['event_id'] for r in infos};lookup.update({r['information_id']:r['사건 ID'] for r in originalinfos})
 for ident in IDS:
  g=gs[ident];assert g['importance_approved']=='YES'
  for iid in g['information_ids']:assert lookup[iid]==g['event_ids'][0]
  for e in g['evidence']:assert sha(ROOT/'eval'/e['source_snapshot'])==e['source_sha256']
 for r in groups['market_observations']:
  if r['event_id'] not in newids|{'EV15'}:continue
  assert r['car_status']=='NOT_CALCULATED' and r['causal_attribution']=='NOT_ESTABLISHED'
  if r.get('local_stock_return_percent'):
   assert abs(Decimal(r['local_stock_return_percent'])-Decimal(r['local_market_return_percent'])-Decimal(r['local_market_adjusted_return_pp']))<Decimal('1e-20')
 # A many-side timeline must be aggregated before attaching it to one-row events.
 assert len({r['event_id'] for r in groups['publication_timeline']})==32
 return dict(status='PASS',golden_count=50,verified=sum(g['verified'] for g in gs.values()),unverified=sum(not g['verified'] for g in gs.values()),unchanged_questions_and_rules=42,importance_approved_9=True,old_review_events_preserved=23,new_events=sorted(newids),review_records=32,active_events=32,approved_materiality_events=26,pending_materiality_events=6,original_csv7_score_src_and_old_versions_preserved=True,one_to_many_join_warning='Aggregate stages/observations by event_id before 1:1 event joins')

def record():
 seal();score.load_rules.cache_clear();checks=check();runs=[]
 previous=json.loads((OUT/'validation_results.json').read_text(encoding='utf-8')) if (OUT/'validation_results.json').exists() else None
 predictions=[]
 for g in score.read_jsonl(ROOT/'eval/golden_set.jsonl'):
  predictions.append(dict(id=g['id'],answer=g['answer'],refused=False,citations=g['must_cite'],numbers={f"{n['metric']}|{n.get('stock_code') or n.get('corp_code')}|{n['period']}":n['value'] for n in g.get('numbers',[])}))
 pred=OUT/'synthetic_predictions.jsonl';pred.write_text(''.join(json.dumps(p,ensure_ascii=False)+'\n' for p in predictions),encoding='utf-8')
 suffix='_final' if previous else ''
 if (OUT/('verified_cli'+suffix+'.json')).exists():
  n=3
  while (OUT/f'verified_cli_run{n}.json').exists():n+=1
  suffix=f'_run{n}'
 commands=[['eval/validate_review_2432.py'],['eval/validate_review_1823.py'],['eval/validate_review_1117.py'],['eval/validate_review_update.py'],['eval/validate_market_review_008_010.py'],['-m','unittest','discover','-s','eval','-p','test*.py','-v'],['eval/validate_golden.py','--file','eval/golden_set.jsonl','--min-verified',str(checks['verified'])],['eval/score.py','--pred',str(pred),'--scope','verified','--out',str(OUT/('verified_cli'+suffix+'.md')),'--json-out',str(OUT/('verified_cli'+suffix+'.json'))],['eval/score.py','--pred',str(pred),'--scope','all','--out',str(OUT/('all_cli'+suffix+'.md')),'--json-out',str(OUT/('all_cli'+suffix+'.json'))]]
 for args in commands:
  r=subprocess.run([sys.executable,'-B',*args],cwd=ROOT,capture_output=True,encoding='utf-8',errors='replace');runs.append(dict(command=args,exit_code=r.returncode,stdout=r.stdout,stderr=r.stderr))
 payload=dict(check=checks,runs=runs)
 if previous:
  payload['initial_runs']=previous.get('initial_runs',previous['runs'])
  payload['previous_runs']=previous.get('previous_runs',[])+[previous['runs']]
 dump(OUT/'validation_results.json',payload)
 record_cases()
 report(payload,suffix)
 print(json.dumps(dict(check=checks,returncodes=[r['exit_code'] for r in runs]),ensure_ascii=False))

def record_cases():
 from review_revision import top_archived_scorer,top_archived_item,top_archived_prediction
 previous=top_archived_scorer();cases=[]
 for ident,p in json.loads((REV/'replacements.json').read_text(encoding='utf-8')).items():
  g=p['golden'];old=top_archived_item(ident)
  variants=[('candidate_or_checked_answer',g['answer']),('complete_natural_variant',p['rule']['accepted_answers'][1]),('missing_core_facts','일부 내용만 확인했습니다.'),('reversed_execution_state',p['wrong_state_answer']),('previous_company_answer',old['answer']),('contradictory_append',g['answer']+' 실제로는 반대입니다.')]
  for label,a in variants:
   before=top_archived_prediction(ident);before['answer']=a
   after=dict(id=ident,answer=a,numbers={},citations=g['must_cite'],refused=False)
   cases.append(dict(question_id=ident,case=label,answer=a,before_prediction=before,before_status=previous.score_item(old,before)['status'],after_prediction=after,after_status=score.score_item(g,after)['status'],source_verified=g['verified'],note='Before and after use their respective actual source IDs; unverified guard takes precedence over semantic rules'))
 dump(OUT/'before_after_cases.json',cases)

def report(payload,suffix):
 configs=json.loads((OUT/'review_claims.json').read_text(encoding='utf-8'));patch=json.loads((REV/'replacements.json').read_text(encoding='utf-8'))
 check=payload['check'];gs={g['id']:g for g in score.read_jsonl(ROOT/'eval/golden_set.jsonl')}
 lines=['# 24~32번 공시·기업정보 검수 반영 (2026-11-13)','',
 '9문항 모두 사용자의 경제적 중요성 승인 YES를 기록했다. 원문 검증과 사람의 중요성 승인은 별개다. 기존 23개 검수 사건·타임라인·시장 관측 및 이전 조회본은 보존했다. 교체 전 8문항·규칙·증빙은 revision에 보관했다. KT&G 문항과 규칙은 그대로다.','',
 '## A. 문항별 결과','',
 '|번호|문항|기업|사건|처리|중요성 승인|verified|미검증/주의사항|','|---|---|---|---|---|---|---|---|']
 for n,ident in enumerate(ALL_IDS,24):
  c=configs[ident];lines.append('|'+ '|'.join([str(n),ident,c['company'],c['eid'],'유지' if ident=='list-003' else '교체','YES',str(gs[ident]['verified']),c['issues']])+'|')
 lines+=['','새 문항의 미검증 정답은 후보이며 자동 정답 승인이 차단된다. 기존 verified=true를 승계하지 않았다. 회사 보도자료·정책 발표는 출처 유형을 표시했고 가짜 접수번호를 부여하지 않았다. KIND 문서번호와 DART 접수번호도 연결 추정하지 않았다.','',
 '### 실제 질문·답변·규칙','']
 for ident in ALL_IDS:
  g=gs[ident];lines+=['#### '+ident+' — '+configs[ident]['company'],'','질문: '+g['question'],'','현재 답변'+(' (전체 원문 검증 대기 후보)' if not g['verified'] else '')+': '+g['answer'],'']
  if ident in patch:lines+=['규칙: 완전한 답변 2개만 명시 승인. 알려진 상태 반전과 교체 전 답변은 전체문장 reject 규칙. 그 외 표현은 manual_review. verified=false 문항은 이보다 앞선 검증 상태 가드에 의해 정상 후보도 manual_review다. required_relations만으로 의미를 판정하지 않는다.','']
  else:lines+=['기존 문항·정답·규칙·verified 유지. 기존 2025년 보고서의 과거 공시 목록 기재를 검증한 것이며 2023~2024년 각 공시 원문 전문을 이번에 재검증했다는 뜻이 아니다.','']
 lines+=['## B. 사건과 정보 공개 단계','',
 '활성 사건 24→32, 신규 독립 사건 EV26~EV33 8건. KT&G는 EV15 유지. 검수 조회본은 23→32행이며 중요성 승인 26건·대기 6건이다. 이전 18~23번의 중요성 대기 상태도 그대로 보존했다. 기존 기업 사건은 삭제하지 않았다. 신규 사건·정보 ID에 중복은 없다. 원본 CSV 7개에 행을 삽입하지 않고 확장 등록부에 연결했다.','',
 'publication_timeline.csv는 인지·공개·계획·가처분·일부 철회·최종 해제·실행을 별도 행으로 기록한다. date_claim은 사용자 조사일이며 publication_date와 다르다. 원문 공개일이 확인되지 않은 단계는 공개일을 비워 두었다. earliest_confirmed_publication_date는 현재 저장·대조한 자료 중 가장 이른 공개일이며, 사건의 진정한 최초 공개일이 입증되었다는 뜻이 아니다(별도scope필드). 정확 시각은 추정하지 않았다. SKT 04-28 실행의 공식 확인 자료는 04-29이므로 질문 기준일은04-29다. 신한02-06 소각은01-30시점 미래예정이며 실행완료가 아니다. 삼성물산의 결정과 소각 완료·자본감소 절차는 미확인 상태를 구분한다.','',
 '사건은 event_id 유일키, 타임라인은 stage_id, 시장 관측은 observation_id, 증빙은 evidence_id가 유일하다. 타임라인/시장관측 두 다측 테이블을 event_id만으로 서로 JOIN하면 N:M 행 증가가 발생한다. 먼저 각 테이블을 사건별로 집계하거나 별도의 stage/observation 연결을 확정한 뒤 사건 표에 many_to_one으로 붙여야 한다. 임의 대응은 만들지 않았다.','',
 '## C. 골든셋과 실제 채점','',f"총50문항; verified=true {check['verified']}개, false {check['unverified']}개. 1~23번 및33~50번 41문항에 KT&G1문항을 더한42문항·규칙은 보존했다. 전체 검증 수는32→26으로 감소했지만, 이는 새 질문6건에 기존 검증을 자동 승계하지 않은 결과다.",'',
 'score.py는 변경하지 않았다. 기존 fact001~010·num001~013 및 다른 문항 규칙도 보존했다. 새 8문항은 정확한 전체 문장 승인과 명시적 반례만 사용한다. 숫자·날짜 키워드 포함만으로 통과시키지 않는다. 과거 감사125사례와 승인30개는 교체 전 질문과 그 규칙으로 재생한다. 과거 기대 해시를 바꾸지 않고 실제 before/after 해시를 가진 revision 경계만 추가했다.','',
 '현행 인용기는 회사 보도자료 URL을 예측 citations로 처리하지 못하는 한계가 있다. 회사 자료만 근거인 새 문항은 must_cite=[]이며 evidence에는 실제 URL과 저장 원문을 보관했다. 확인된 KIND 인용은 필수로 유지한다. 공식 회사 URL을 제출해도 현 인용기에서는 오답일 수 있으며 이번에는 score.py 변경 금지에 따라 고치지 않았다.','']
 for scope in ['verified','all']:
  result=json.loads((OUT/(scope+'_cli'+suffix+'.json')).read_text(encoding='utf-8'));lines+=['`'+scope+'` 합성 CLI 결과: `'+json.dumps(result['summary'],ensure_ascii=False)+'`','']
 lines+=['전체 범위의 거절10건에는 기존 공통 답변과refused=false를 사용했으므로 오답이다. 검증 범위26/26은 합성 답변 호환성 점검이며 실제 에이전트 성능이 아니다. 미검증6건과HMM1건·CAR7건은 자동 승인되지 않는다.','',
 '## 원문·시장 관측과 미해결','',
 'source_checks.json과 sources/에서 URL·본문/브라우저 발췌·SHA-256을 확인할 수 있다. SKT 직접 요청403은fetch_attempts.json에 남겼고, 별도브라우저로 읽은 원문 행 발췌를 보관했다. 이 발췌는 raw HTML 다운로드가 아니다. KT&G는 기존 저장 원문을 다시 열어 날짜를 대조했다.','',
 'LG화학02-07 회사 자료에 시각이 없었다. 같은 날 전자신문16:02 보도는 확보했으나 더 이른 공개의 부재를 입증하지 못하므로 최초 공식 발표가 장 마감 후라고 확정하지 않았다.02-08은 관측일로 기록하고 확정 최초반응일로 표시하지 않았다.2022가격은 로컬시계열 범위 밖이다.','',
 '주가/코스피는 기존 로컬 CSV의 종가를 전 거래일과 비교했다. 공식 거래소 시세를 새로 확인한 것이 아니다. 삼성화재·신한지주 종가 시계열은 로컬 자료에 없어 조사값을 관측 확정값으로 채우지 않았다. 거래량·장중시각을 추정 생성하지 않았다. 시장조정은 주식수익률−코스피수익률의 단순 차(%p)이며 CAR·인과효과가 아니다. 카카오와SM의 주가를 섞지 않았다.','',
 '|기업|관측일|로컬 주가%|코스피%|시장조정%p|검증 상태|','|---|---|---:|---:|---:|---|']
 for r in read(OUT/'market_observations.csv'):
  if '-2432-' in r['observation_id']:lines.append('|'+ '|'.join(r.get(k,'') for k in ['company','end_date','stock_return','market_return','market_adjusted_return','verification_status'])+'|')
 lines+=['','## D. 실행 검증','', '전체 unittest는 아래 원문 로그 참조. 기존 README.txt 줄바꿈 해시와 팀원 코드 통합 보존 해시의 두 실패는 기존과 동일한 실제/기대 해시인지 대조한다. 신규 실패를 기존 문제에 포함하지 않는다.','']
 for run in payload['runs']:
  lines+=['`'+' '.join(run['command'])+'` — 종료코드 '+str(run['exit_code']),'','```text',run['stdout']+run['stderr'],'```','']
 lines+=['## E. 파일·보존 위치','',
 '교체전 자료: `eval/revisions/20261113_review_2432/before/`. 실제 변경 해시: `authorized_changes.json`. 시작시 기존 파일 전체 해시: `before_hashes.json`. 이전 모든 조회본·원본CSV7개·score.py·src는 시작해시와 일치한다. 새8문항과 새규칙은replacements.json, 실제 판정 비교는before_after_cases.json에 있다.','',
 '기존 파일 변경:','']+['- `'+name+'`' for name in json.loads((REV/'authorized_changes.json').read_text(encoding='utf-8'))]+['',
 '신규 코드: `eval/review_2432.py`, `eval/validate_review_2432.py`, `eval/test_review_2432.py`. 신규 데이터·증빙·실행 기록은 이 조회본과 revision에만 저장했다. 피처 표준화·EDA·군집화·CAR를 수행하지 않았으며 commit/push하지 않았다.','',
 '### 최종 git diff / status (기존 미커밋 작업 포함)','', '```text']
 for args in [['diff','--stat'],['status','--short']]:lines.append(subprocess.run(['git','-c','safe.directory='+ROOT.as_posix(),*args],cwd=ROOT,capture_output=True,encoding='utf-8').stdout)
 lines+=['```',''];(OUT/'review_report.md').write_text('\n'.join(lines),encoding='utf-8')
 (OUT/'README.md').write_text('# 24~32번 누적 검수\n\n[전체 결과·미검증 사항·실행 로그](review_report.md). 9건 중요성 승인YES.8문항교체·KT&G유지.신규EV26~33.활성32사건.골든셋50문항중검증26·미검증24.미검증정답은후보이며자동승인하지않습니다.\n',encoding='utf-8')
 newfiles=[ROOT/'eval'/name for name in ['review_2432.py','validate_review_2432.py','test_review_2432.py']]+[p for directory in [OUT,REV] for p in directory.rglob('*') if p.is_file()]
 with (OUT/'review_report.md').open('a',encoding='utf-8') as f:
  f.write('\n## 이번 작업 신규 파일 전체\n\n'+'\n'.join('- `'+p.relative_to(ROOT).as_posix()+'`' for p in sorted(set(newfiles)))+'\n')

if __name__=='__main__':
 if '--seal' in sys.argv:seal()
 elif '--record' in sys.argv:record()
 else:print(json.dumps(check(),ensure_ascii=False))
