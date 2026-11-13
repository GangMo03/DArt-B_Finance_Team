"""Apply the user-approved narrower question and session-aware EV39 prices once."""
import csv,hashlib,json,re,sys
from copy import deepcopy
from decimal import Decimal,ROUND_HALF_UP
from pathlib import Path
import score
from ev39_revision import ROOT,REV
OUT=ROOT/'research/disclosure_features/event_market_review/updates_20261113_resp001_006'
NEW=OUT/'ev39_regular_session_20261113'
QUESTION='삼성중공업의 2026년 9월 14일 LNG운반선 4척 공급계약에서 확정된 계약금액, 최근 매출액 대비 비중, 계약기간 및 대금 지급조건은 무엇이며, 계약 체결일과 공시일은 어떻게 다른가?'
ANSWER='LNG운반선 4척의 계약금액은 1,407,800,000,000원이며 2025년 연결매출액 대비 13.2%다. 계약기간은 2026-09-11부터 2029-09-28까지이고, 계약 체결일은 2026-09-11, 공시일은 2026-09-14다. 계약금·선급금이 있으며 공사진척에 따라 대금을 수금한다.'
VARIANT='LNG운반선 4척 계약은 1조 4,078억원으로 최근 매출액의 13.2%입니다. 2026년 9월 11일 체결했으며 계약기간은 같은 날부터 2029년 9월 28일까지입니다. 공시는 2026년 9월 14일에 공개됐습니다. 계약금과 선급금이 있고 공사진척에 따라 수금합니다.'
KEY=['4척','1,407,800,000,000','13.2%','2026-09-11','2026-09-14','2029-09-28','계약금','선급금','공사진척']
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def dump(p,x):p.write_text(json.dumps(x,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
def read(p):
    with p.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def write(p,rows):
    keys=list(dict.fromkeys(k for r in rows for k in r))
    with p.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,keys);w.writeheader();w.writerows(rows)

def apply():
    assert not REV.exists(),'Never overwrite an existing revision'
    sources=json.loads((NEW/'source_checks.json').read_text(encoding='utf-8'))
    body=next(s for s in sources if s['name']=='dart_body')
    for token in ['LNG운반선 4척','1,407,800,000,000','13.2','2026-09-11','2029-09-28','계약금','선급금','공사진척에 따른 수금']:assert token in body['text'],token
    assert body['http_status']==200
    REV.mkdir();(REV/'before').mkdir()
    paths=['eval/golden_set.jsonl','eval/scoring_rules.json','eval/review_3439.py','eval/correct_review_3439.py','eval/review_revision.py','eval/validate_review_3439.py','eval/test_review_3439_correction.py']
    paths += [(p.relative_to(ROOT).as_posix()) for p in OUT.glob('*.csv')]
    paths += [(OUT/'review_report.md').relative_to(ROOT).as_posix()]
    paths += [(OUT/n).relative_to(ROOT).as_posix() for n in ['review_claims.json','source_checks.json']]
    for name in paths:
        p=REV/'before'/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes((ROOT/name).read_bytes())
    protected=[ROOT/'eval/score.py']+list((ROOT/'research/disclosure_features').glob('*.csv'))+[p for p in (ROOT/'src').rglob('*') if p.is_file() and '__pycache__' not in str(p)]
    dump(REV/'protected_hashes.json',{p.relative_to(ROOT).as_posix():sha(p) for p in protected})
    raw=(ROOT/'eval/golden_set.jsonl').read_bytes().splitlines(keepends=True)
    old=next(json.loads(x) for x in raw if json.loads(x)['id']=='resp-006');g=deepcopy(old)
    g.update(question=QUESTION,answer=ANSWER,answer_key=KEY,verified=True,source_verified=True,verified_by='Codex: newly retrieved official DART body directly compared',verified_date='2026-11-13',verification_reason=None,unresolved_issues='Supplement only: six-ship company original and exact DART receipt time remain unconfirmed; these are outside the narrowed core question.',revision=dict(date='2026-11-13',original_backup='revisions/20261113_ev39_regular_session/before/eval/golden_set.jsonl',reason='User-approved DART-only core question; six-ship media context removed from required answer'))
    e=g['evidence'][0]
    e.update(title='단일판매ㆍ공급계약체결',checked_finding='LNG운반선 4척; 1,407,800,000,000원; 2025년 연결매출 대비13.2%; 계약/시작2026-09-11; 공시2026-09-14; 종료2029-09-28; 계약금ㆍ선급금 유; 공사진척 수금',locator='표제 2026.09.14 및 본문 1·2·5·6·7·9',source_snapshot='../'+(NEW/'sources/dart_body.html').relative_to(ROOT).as_posix(),source_sha256=body['sha256'],checked_by='Codex: official DART body retrieved and directly compared 2026-11-13')
    g['note']='Core answer is DART-only. Six-ship media investigation is supplementary and not required for scoring. Materiality YES is separate from final human answer approval (PENDING).'
    (ROOT/'eval/golden_set.jsonl').write_bytes(b''.join((json.dumps(g,ensure_ascii=False)+'\n').encode('utf-8') if json.loads(x)['id']=='resp-006' else x for x in raw))
    rules=json.loads((ROOT/'eval/scoring_rules.json').read_text(encoding='utf-8'));oldrule=deepcopy(rules['items']['resp-006'])
    negatives=[old['answer'],ANSWER.replace('13.2%','12.3%'),ANSWER.replace('1,407,800,000,000','1,647,600,000,000'),ANSWER.replace('계약금·선급금이 있으며','계약금·선급금이 없으며'),ANSWER+' 주가 상승은 이 공시만의 인과효과로 입증됐다.']
    rule=dict(fingerprint=score.rubric_fingerprint(g),mode='complete_statement_allowlist',required_relations='LNG4척; 1,407,800,000,000원; 최근매출 대비13.2%; 기간2026-09-11~2029-09-28; 계약일09-11/공시일09-14 구분; 계약금ㆍ선급금 유; 공사진척 수금. 6척 전체 금액은 필수 아님.',accepted_answers=[ANSWER,VARIANT,'공개 내용을 정리하면 다음과 같습니다. '+ANSWER],aliases={},on_unmatched='manual_review',basis='User-approved EV39 narrowed question; direct DART body check; full statements only, no keyword scoring',statement_forms=[dict(pattern=re.escape(score.norm(a)),reject=True,reason='이전 질문의 불완전 답변 또는 금액·비중·지급조건·인과효과 오류') for a in negatives])
    rules['items']['resp-006']=rule;dump(ROOT/'eval/scoring_rules.json',rules)
    patch=json.loads((ROOT/'eval/revisions/20261113_review_3439/replacements.json').read_text(encoding='utf-8'))['resp-006']
    patch.update(golden=g,rule=rule,negative_answers=negatives)
    dump(REV/'replacement.json',dict(before_golden=old,before_rule=oldrule,response_patch=patch))
    # Keep six-ship claims and unresolved source distinctions outside scoring.
    dump(NEW/'supplementary_six_ships.json',dict(event_id='EV39',source_type='MEDIA_REPORT_OF_COMPANY_STATEMENT_NOT_COMPANY_ORIGINAL',url='https://www.yna.co.kr/view/AKR20260914080700003',published_date='2026-09-14',lng_ships=4,oil_ships=2,total_ships=6,reported_usd=1200000000,reported_krw=1647600000000,relationship='FOUR_LNG_INCLUDED_IN_SIX_TOTAL_DO_NOT_ADD',company_original_verified=False,required_for_core_answer=False,prior_source_snapshots='../correction_20261113/sources/shi_yna.bin'))
    dump(NEW/'regular_session_evidence.json',dict(source_url='https://view.asiae.co.kr/article/2026091515233296480',retrieval_mode='WEB_TOOL_CACHED_RENDERED_QUOTE',quote_datetime='2026-09-15T15:30:00+09:00',stock_code='010140',regular_close_krw=20950,previous_close_krw=22100,display_return_percent='-5.20',volume=4014857,verification_level='TIMESTAMPED_SECONDARY_QUOTE_NOT_DIRECT_KRX_EXPORT',raw_current_html_caveat='Direct request now shows a live 2026-11-13 widget; do not claim that saved current HTML contains the historic price.',competing_price_krw=20700,competing_price_session='UNKNOWN_NOT_PROVEN_AFTERMARKET',session_policy_url='https://help.pay.naver.com/faq/content.help?faqId=18245'))
    for path in OUT.glob('*.csv'):
        rows=read(path);changed=False
        for r in rows:
            if r.get('event_id')!='EV39' and r.get('question_id')!='resp-006':continue
            for k,v in list(r.items()):
                if v==old['question']:r[k]=QUESTION;changed=True
            if path.name=='market_observations.csv':
                r.update(regular_session_close_krw=r['portal_stock_end_close'],regular_session_close_time='15:30:00+09:00',regular_session_price_source='https://view.asiae.co.kr/article/2026091515233296480',regular_session_source_type='TIMESTAMPED_SECONDARY_RENDERED_QUOTE',aftermarket_final_trade_krw='',competing_price_basis='UNKNOWN_NOT_PROVEN_AFTERMARKET',adoption_status='REGULAR_SESSION_SECONDARY_CONFIRMED_NOT_DIRECT_KRX',price_basis_status='KRX_REGULAR_SESSION_15_30_SECONDARY_TIMESTAMPED',verification_status='REGULAR_SESSION_BASIS_CONFIRMED_SECONDARY_QUOTE')
                for target,source in [('stock_return','portal_stock_return_percent'),('market_return','portal_market_return_percent'),('market_adjusted_return','portal_market_adjusted_candidate_pp')]:r[target]=str(Decimal(r[source]).quantize(Decimal('.01'),rounding=ROUND_HALF_UP))
                r['notes']='EV39 regular-session adoption supersedes earlier all-withheld status. 20,700 is an unresolved competing price, not a proven aftermarket final trade. KRX direct export still unavailable. See ev39_regular_session_20261113/report.md.'
                r['regular_session_price_evidence_role']='CURRENT_QUOTE_2026-09-15_15:30' if r['end_date']=='2026-09-15' else 'PREVIOUS_CLOSE_FIELD_OF_2026-09-15_QUOTE'
                r['stock_return_provenance']='ASIAE_TIMESTAMPED_SECONDARY_QUOTE_CROSSCHECKED_WITH_NAVER; NOT_DIRECT_KRX'
                r['market_return_provenance']='NAVER_SISEJSON_KOSPI_REGULAR_SESSION; SESSION_POLICY_NAVER_OFFICIAL_FAQ18245'
                r['adjusted_return_provenance']='UNROUNDED_REGULAR_STOCK_RETURN_MINUS_REGULAR_KOSPI_RETURN; NOT_CAR'
                changed=True
            elif path.name=='event_market_review.csv':
                r.update(fact_verification_status='OFFICIAL_NARROWED_ANSWER_CHECKED',market_verification_status='REGULAR_SESSION_SECONDARY_TIMESTAMPED_NOT_DIRECT_KRX',unresolved_issues=g['unresolved_issues'],evidence_urls=json.dumps(g['source_urls'],ensure_ascii=False));changed=True
                r.update(primary_observation_id='EV39-3439-2026-09-14',first_reaction_trading_date='2026-09-14',observation_start_date='2026-09-11',observation_end_date='2026-09-14',stock_return='3.27',market_return='-3.26',market_adjusted_return='6.54',return_unit='PERCENT',market_adjusted_return_unit='PERCENTAGE_POINT',return_method='REGULAR_SESSION_CLOSE_TO_CLOSE_UNROUNDED_DIFFERENCE_NOT_CAR',secondary_observation_id='EV39-3439-2026-09-15')
            elif path.name=='question_importance_approvals.csv':r['source_verified']='true';changed=True
            elif path.name=='publication_timeline.csv' and r.get('stage_type')=='CONTRACT_DISCLOSED':
                r['content']='LNG4척 금액·13.2%·계약기간·계약금/선급금 유·공사진척 수금 확인. 6척 언론 맥락은 보조 조사로 분리.';changed=True
        if changed:write(path,rows)
    # Make the source-of-truth generator reflect only this authorized replacement.
    p=ROOT/'eval/review_3439.py';text=p.read_text(encoding='utf-8');import review_3439
    s=review_3439.specs()['resp-006'];s.update(question=QUESTION,answer=ANSWER,key=KEY,verified=True,why=g['unresolved_issues'],markets=[('2026-09-14','3.27','-3.26'),('2026-09-15','-5.20','-.85')],bad=negatives[3])
    s['stages'][-1]=('2026-09-14','CONTRACT_DISCLOSED','LNG4척 금액·13.2%·기간·계약금/선급금 유·공사진척 수금 확인; 6척은 보조 맥락')
    s['sources']=[('shi','2026-09-14',['LNG운반선 4척','1,407,800,000,000','13.2','2029-09-28','계약금','선급금','공사진척'],'DART','20260914800075')]
    text='\n'.join(" 'resp-006':"+repr(s)+',' if line.startswith(" 'resp-006':") else line for line in text.splitlines())+'\n';p.write_text(text,encoding='utf-8')
    claims=json.loads((OUT/'review_claims.json').read_text(encoding='utf-8'));claims['resp-006']=s;dump(OUT/'review_claims.json',claims)
    checks=json.loads((OUT/'source_checks.json').read_text(encoding='utf-8'))
    for entry in checks:
        if entry.get('question_id')=='resp-006':entry.update(g['evidence'][0]);entry['core_answer_verified']=True
    dump(OUT/'source_checks.json',checks)
    p=ROOT/'eval/correct_review_3439.py';text=p.read_text(encoding='utf-8');text=text.replace('    assert REV.exists()\n',"    assert REV.exists()\n    if (ROOT/'eval/revisions/20261113_ev39_regular_session/replacement.json').exists():\n        raise RuntimeError('Historical six-event candidate refresh is frozen after EV39 regular-session adoption; do not overwrite it')\n",1);p.write_text(text,encoding='utf-8')
    p=OUT/'review_report.md';p.write_text('> EV39最新: [정규장 기준·DART 핵심 질문 정정](ev39_regular_session_20261113/report.md). 34~38번은 그대로이며, 아래 39번 이전 질문/미검증 상태는 역사 기록입니다.\n\n'+p.read_text(encoding='utf-8'),encoding='utf-8')
    dump(REV/'authorized_changes.json',{n:dict(before_sha256=sha(REV/'before'/n),after_sha256=sha(ROOT/n),reason='EV39-only authorized question/session migration; before bytes retained') for n in paths if sha(REV/'before'/n)!=sha(ROOT/n)})
    print('Applied EV39; complete regression adapters before sealing code hashes')

if __name__=='__main__':apply()
