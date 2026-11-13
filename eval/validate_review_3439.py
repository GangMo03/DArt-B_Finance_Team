"""Read-only checks, plus explicit opt-in recording for the six-question migration."""
import json,hashlib,subprocess,sys
from collections import Counter
from decimal import Decimal
import score
from ev39_revision import before as ev39_before
from review_3439 import ROOT,BASE,OLD,OUT,REV,IDS,read,sha,dump

def seal():
 hashes=json.loads((REV/'before_hashes.json').read_text(encoding='utf-8'));ledger={}
 for p in (REV/'before').rglob('*'):
  if not p.is_file():continue
  name=p.relative_to(REV/'before').as_posix();assert sha(p)==hashes[name]
  ledger[name]=dict(before_sha256=sha(p),after_sha256=sha(ROOT/name),reason='Explicit 34–39 replacement and historical-regression version boundary; historical expected hashes unchanged')
 dump(REV/'authorized_changes.json',ledger)

def check():
 hashes=json.loads((REV/'before_hashes.json').read_text(encoding='utf-8'));ledger=json.loads((REV/'authorized_changes.json').read_text(encoding='utf-8'))
 for name,h in hashes.items():
  if name=='eval/review_3439.py':continue # New script created during this task, before inventory; not a pre-existing input.
  assert hashlib.sha256(ev39_before(ROOT/name)).hexdigest()==(ledger[name]['after_sha256'] if name in ledger else h),name
  if name in ledger:assert sha(REV/'before'/name)==h
 raw=ev39_before(ROOT/'eval/golden_set.jsonl').splitlines(keepends=True);oldraw=(REV/'before/eval/golden_set.jsonl').read_bytes().splitlines(keepends=True)
 assert len(raw)==len(oldraw)==50
 gs={r['id']:r for r in map(json.loads,raw)};patch=json.loads((REV/'replacements.json').read_text(encoding='utf-8'))
 assert [json.loads(x)['id'] for x in raw[33:39]]==IDS
 for a,b in zip(oldraw,raw):
  ident=json.loads(a)['id'];assert json.loads(b)['id']==ident
  if ident in IDS:assert json.loads(b)==patch[ident]['golden']
  else:assert a==b,ident
 oldrules=json.loads((REV/'before/eval/scoring_rules.json').read_text(encoding='utf-8'))['items'];rules=json.loads(ev39_before(ROOT/'eval/scoring_rules.json'))['items']
 assert set(rules)==set(oldrules)|set(IDS)
 for ident,rule in oldrules.items():assert rules[ident]==rule,ident
 for ident in IDS:
  g=gs[ident];assert rules[ident]==patch[ident]['rule'] and rules[ident]['fingerprint']==score.rubric_fingerprint(g)
  assert g['importance_approved']=='YES' and g['human_approval_scope']=='MATERIALITY_ONLY'
  assert g['type']!='이벤트반응' and 'answer_status' not in g and 'dependencies' not in g
  assert patch[ident]['prior_golden']['answer_status']=='pending_team_result'
  for e in g['evidence']:
   assert e['published_date']<=g['as_of'];assert sha(ROOT/'eval'/e['source_snapshot'])==e['source_sha256']
 groups={n:read(OUT/(n+'.csv')) for n in ['event_market_review','publication_timeline','market_observations','evidence_registry','active_events','event_registry_additions','information_registry_additions']}
 for name,key in [('event_market_review','event_id'),('publication_timeline','stage_id'),('market_observations','observation_id'),('evidence_registry','evidence_id'),('active_events','event_id'),('event_registry_additions','event_id'),('information_registry_additions','information_id')]:
  rows=groups[name];assert len(rows)==len({r[key] for r in rows}),name
  by={r[key]:r for r in rows}
  for row in read(OLD/(name+'.csv')):assert all(by[row[key]].get(k)==v for k,v in row.items()),row[key]
 active=groups['active_events'];assert len(active)==38
 reviews=groups['event_market_review'];assert len(reviews)==38 and sum(r['human_materiality_approved']=='YES' for r in reviews)==32
 approvals=read(OUT/'question_importance_approvals.csv');assert len(approvals)==6 and {r['question_id'] for r in approvals}==set(IDS) and all(r['importance_approved']=='YES' for r in approvals)
 newids={gs[i]['event_ids'][0] for i in IDS};assert len(newids)==6 and newids.isdisjoint({r['event_id'] for r in read(OLD/'active_events.csv')})
 info={r['information_id']:r['event_id'] for r in groups['information_registry_additions']}
 for i in IDS:
  for iid in gs[i]['information_ids']:assert info[iid]==gs[i]['event_ids'][0]
 for row in groups['market_observations']:
  if row['event_id'] not in newids:continue
  assert row['car_status']=='NOT_CALCULATED' and row['causal_attribution']=='NOT_ESTABLISHED'
  if row.get('local_stock_return_percent'):assert abs(Decimal(row['local_stock_return_percent'])-Decimal(row['local_market_return_percent'])-Decimal(row['local_market_adjusted_return_pp']))<Decimal('1e-20')
 money=read(OUT/'lgd_amount_reconciliation.csv')
 assert sum(int(r['original_187_56']) for r in money[:3])==int(money[3]['original_187_56'])
 assert sum(int(r['closing_187_56']) for r in money[:3])==int(money[3]['closing_187_56'])
 assert sum(int(r['closing_200_82']) for r in money[:3])-int(money[3]['closing_200_82'])==1 # Explicit source discrepancy, not silently repaired.
 return dict(status='PASS',golden_count=50,verified=sum(g['verified'] for g in gs.values()),unverified=sum(not g['verified'] for g in gs.values()),type_before=dict(Counter(json.loads(l)['type'] for l in oldraw)),type_after=dict(Counter(g['type'] for g in gs.values())),unchanged_question_and_rule_count=44,importance_approved=6,new_event_ids=sorted(newids),active_before=32,active_after=38,review_records=38,approved_materiality_events=32,pending_materiality_events=6,existing_inputs_preserved=True,lgd_source_total_discrepancy_krw=1)

def cases():
 rows=[]
 for ident,p in json.loads((REV/'replacements.json').read_text(encoding='utf-8')).items():
  g=p['golden']
  answers=[('canonical',g['answer']),('natural_variant',p['rule']['accepted_answers'][1]),('missing_core','계약이 있었습니다.'),('contradictory_unknown',g['answer']+' 실제로는 반대입니다.')]+[('explicit_negative_'+str(n),a) for n,a in enumerate(p['negative_answers'])]
  for label,a in answers:
   pred=dict(id=ident,answer=a,citations=g['must_cite'],numbers={},refused=False)
   before=score.score_item(p['prior_golden'],dict(pred,citations=p['prior_golden']['must_cite']))
   after=score.score_item(g,pred)
   rows.append(dict(question_id=ident,case=label,answer=a,before_status=before['status'],after_status=after['status'],after_correct=after['correct'],source_verified=g['verified']))
 return rows

def record():
 seal();score.load_rules.cache_clear();result=check();dump(OUT/'before_after_cases.json',cases())
 pred=OUT/'synthetic_predictions.jsonl';gs=score.read_jsonl(ROOT/'eval/golden_set.jsonl');pred.write_text(''.join(json.dumps(dict(id=g['id'],answer=g['answer'],citations=g['must_cite'],numbers={f"{n['metric']}|{n.get('stock_code') or n.get('corp_code')}|{n['period']}":n['value'] for n in g.get('numbers',[])},refused=False),ensure_ascii=False)+'\n' for g in gs),encoding='utf-8')
 old=json.loads((OUT/'validation_results.json').read_text(encoding='utf-8')) if (OUT/'validation_results.json').exists() else None
 suffix='' if old is None else '_final'
 commands=[['eval/validate_review_3439.py'],['eval/validate_review_2432.py'],['eval/validate_review_1823.py'],['eval/validate_review_1117.py'],['eval/validate_review_update.py'],['eval/validate_market_review_008_010.py'],['-m','unittest','discover','-s','eval','-p','test*.py','-v'],['eval/validate_golden.py','--file','eval/golden_set.jsonl','--min-verified',str(result['verified'])]]
 for scope in ['verified','all']:commands.append(['eval/score.py','--pred',str(pred),'--scope',scope,'--out',str(OUT/(scope+'_cli'+suffix+'.md')),'--json-out',str(OUT/(scope+'_cli'+suffix+'.json'))])
 runs=[]
 for args in commands:
  r=subprocess.run([sys.executable,'-B',*args],cwd=ROOT,capture_output=True,encoding='utf-8',errors='replace');runs.append(dict(command=args,exit_code=r.returncode,stdout=r.stdout,stderr=r.stderr))
 payload=dict(check=result,runs=runs)
 if old:payload['previous_runs']=old.get('previous_runs',[])+[old['runs']]
 dump(OUT/'validation_results.json',payload);report(payload,suffix)
 print(json.dumps(dict(check=result,returncodes=[r['exit_code'] for r in runs]),ensure_ascii=False))

def report(payload,suffix):
 patch=json.loads((REV/'replacements.json').read_text(encoding='utf-8'));claims=json.loads((OUT/'review_claims.json').read_text(encoding='utf-8'))
 lines=['# 34~39번 골든셋 수정·검수 (2026-11-13)','', '이 문서가 답하는 질문: 기존 CAR 대기 문항 6개를 실제 기업 사건의 사실·변경이력 질문으로 교체했으며, 공식 근거·시장 관측·보존 검사가 어디까지 완료됐는가?','',
 '## A. 문항별 수정','', '|번호|ID|기존 기업|신규 기업|신규 사건|중요성 승인|verified|','|---|---|---|---|---|---|---|']
 for n,i in enumerate(IDS,34):
  p=patch[i];c=claims[i];lines.append('|'+ '|'.join([str(n),i,p['prior_golden']['evidence'][0]['company'],c['company'],c['eid'],'YES',str(p['golden']['verified'])])+'|')
 for i in IDS:
  p=patch[i];g=p['golden'];c=claims[i];lines+=['','### '+i+' '+c['company'],'','기존 질문: '+p['prior_golden']['question'],'','새 질문: '+g['question'],'','정답'+(' (공식 근거 일부 미확보 후보)' if not g['verified'] else '')+': '+g['answer'],'','검증 범위·미해결: '+c['why'],'','공식 출처:']+['- ['+e['title']+']('+e['url']+'); '+str(e['document_id'])+' / '+e['citation_namespace']+' / '+e['published_date']+'; 저장: `'+e['source_snapshot']+'`' for e in g['evidence']]
 lines+=['','한국항공우주 질문의 “개발계획 승인”은 공식자료상 “최초 양산계획 의결”이다. 질문은 사용자 확정 문구대로 유지했고 답변에서 정확한 계획명을 구분했다. 정부07-10회고자료를 사용하므로as_of는07-10으로 두었으며 이를06-25당시입력으로 소급하지 않는다.20대는현재확보KAI본문에서직접확인되지않아필수정답에추가하지않았다.','',
 'LG디스플레이는04-11정정표를 통해09-26최초금액과의관계를직접검증했다.09-26당시본문전문을새로확보했다고주장하지않는다.2024년사업실적반영분의정량기여는미확인이다.양사합의종결대금과환산기준변화는원문확인했다.최종매수인정산에따라일부변동가능성을남긴공시를불변의최종실현액이라고표현하지않았다.법인별새환율금액3개합은기재총액보다1원크며,원인미확인으로원문수치를그대로보존했다.','',
 '삼성중공업의6척전체1조6476억원은이번공식본문에없다.언론검색에서해당보도존재는확인했지만회사공식발표원문은미확보여서전체정답은verified=false다.원문확보실패를중요성승인철회로바꾸지않았다.','',
 '## B. 사건·공개 이력','',
 '신규 독립 사건 EV34~EV39 6개를 추가하여 활성 사건32→38,검수사건32→38이다.중요성승인32건·대기6건이다.기존연구사건ID와CSV7개는보존하고확장등록부에새ID를추가했다.기존CAR문항이참조하던EV01/03/05/07/10/15도유지한다.기존1~33/40~50의44문항은행바이트와규칙이보존됐다.24~32와33번도변경하지않았다.','',
 '인지/승인·이사회결정·협상완료·체결·외부공개·합의·정정은publication_timeline.csv에서구분한다.정확공시시각은확인되지않아비워두었다.선행공개가없다는주장을하지않는다.원문이후속회고인경우현재단계공개일을임의확정하지않았다.공시번호와연구event_id는별개이며KIND/DART번호대응을추정하지않았다.','',
 '## C. 골든셋·채점','',json.dumps(payload['check'],ensure_ascii=False),'',
 '문항ID resp-001~006은유지했지만이벤트반응→변경이력5/사실조회1로변경했다.CAR값과표본창을묻지않는질문이기때문이다.기존CAR질문/대기정답/의존성은revision에보존했고현재문항에서는pending_team_result와dependencies를제거했다.팀원CAR자료·코드는변경하지않았다.','',
 '정답은완전문장승인2개와전체문장반례거절규칙으로평가한다.범위/시점/예정·확정/금액포함관계가틀리거나구CAR답변을제출하면자동승인되지않는다.명시반례는verified문항에서오답,미검증문항은검증상태가드가우선하여수동검토다.해석불가능한표현과임의추가문장은수동검토다.required_relations는설명용이며이필드만으로판정하지않는다.score.py는변경하지않았다.','',
 '기존build_golden.py는과거50문항기준을보존하는생성기이고현재와다른산출물덮어쓰기를거부한다.실행하여현재골든셋을재구성하지않았다.이번변경은review_3439.py와revision으로추적한다.','',
 '## 실제 시장 관측과 한계','',
 '기존주가.csv와코스피_코스닥_지수.csv를읽어단순전거래일종가수익률을대조했다.별도DARTB_DATA경로는준비되지않았다.현대로템·현대제철·LG디스플레이는이로컬주가표에없어종목수익률을미확인으로남겼다.알테오젠은코스닥을벤치마크로사용했다.거래량과정확공시시각은추정하지않았으며조정종가여부도확인불가로표시했다.관측일과다음거래일은공시의확정최초반응일이라고단정하지않는다.단순시장조정은종목수익률−지수수익률(%p)이며CAR/인과효과가아니다.','',
 '|기업|날짜|종목%|벤치마크|시장%|단순차%p|조사 종목%|검증상태|','|---|---|---:|---|---:|---:|---:|---|']
 for row in read(OUT/'market_observations.csv'):
  if '-3439-' in row['observation_id']:lines.append('|'+ '|'.join(row.get(k,'') for k in ['company','end_date','stock_return','benchmark','market_return','market_adjusted_return','user_stock_return','verification_status'])+'|')
 lines+=['','## D. 검증 실행','', '기존README.txt줄바꿈해시및팀원코드통합보존해시실패는아래실제로그에서신규실패와구분한다.과거기대해시를수정하지않았다.원본CSV7개·score.py·src·기존검수자료는작업전해시대조했다.','']
 lines+=['시장 관측의 별도 주의: 삼성중공업2026-09-15 사용자조사 -6.33%와로컬종가계산 약-5.20%가불일치한다.어느가격기준이정본인지공식원천추가확인전확정하지않는다.09-14 단순시장조정값은반올림전수익률차를마지막에반올림하여+6.54%p이며표시값3.27−(-3.26)의+6.53%p와0.01%p차이가있다.이를CAR로부르지않는다.','']
 for scope in ['verified','all']:
  p=OUT/(scope+'_cli'+suffix+'.json')
  if p.exists():lines+=['합성 CLI '+scope+': `'+json.dumps(json.loads(p.read_text(encoding='utf-8'))['summary'],ensure_ascii=False)+'`','']
 for run in payload['runs']:lines+=['`'+' '.join(run['command'])+'` 종료코드 '+str(run['exit_code']),'','```text',run['stdout']+run['stderr'],'```','']
 lines+=['## E. 파일과 복원 경계','', '교체 전 전체질문·답변·증빙·규칙 및 수정대상검증코드는 `eval/revisions/20261113_review_3439/before/`에보존했다.기존파일수정목록:','']+['- `'+name+'`' for name in json.loads((REV/'authorized_changes.json').read_text(encoding='utf-8'))]+['','신규파일전체:','']
 new=[ROOT/'eval'/name for name in ['review_3439.py','validate_review_3439.py','test_review_3439.py']]+[p for folder in [OUT,REV] for p in folder.rglob('*') if p.is_file()]
 lines+=['- `'+p.relative_to(ROOT).as_posix()+'`' for p in sorted(set(new))]+['','### Git 상태 (이전 미커밋 포함)','', '```text']
 for args in [['diff','--stat'],['status','--short']]:lines.append(subprocess.run(['git','-c','safe.directory='+ROOT.as_posix(),*args],cwd=ROOT,capture_output=True,encoding='utf-8').stdout)
 lines+=['```',''];(OUT/'review_report.md').write_text('\n'.join(lines),encoding='utf-8')
 (OUT/'README.md').write_text('# 34~39번 검수\n\n[검증 결과·질문과정답·원문·미해결·실행로그](review_report.md).6건중요성승인YES.검증5/부분검증1.활성38사건.이전자료를보존한별도조회본입니다.\n',encoding='utf-8')

if __name__=='__main__':
 if '--seal' in sys.argv:seal()
 elif '--record' in sys.argv:record()
 else:print(json.dumps(check(),ensure_ascii=False))
