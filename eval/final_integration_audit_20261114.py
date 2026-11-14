"""Read-only audit of existing artifacts; writes only a new audit output folder.

No collection, source/rule changes, Git index mutation, or CAR calculation.
"""
import collections
import csv
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

import score

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT / 'eval/final_audit_20261114'
if ROOT not in OUT.parents:
    raise ValueError('Audit output must be a new directory inside this repository')


def dump(name, value):
    (OUT/name).write_text(json.dumps(value, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')


def table(name, rows):
    if not rows: return
    with (OUT/name).open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.DictWriter(f, list(dict.fromkeys(k for row in rows for k in row)))
        writer.writeheader(); writer.writerows(rows)


def git(*args):
    return subprocess.check_output(['git', *args], cwd=ROOT)


def sha(raw): return hashlib.sha256(raw).hexdigest()


def prediction(g, answer=None):
    return dict(id=g['id'], answer=g['answer'] if answer is None else answer,
                citations=g['must_cite'], refused=False,
                numbers={f"{n['metric']}|{n.get('stock_code') or n.get('corp_code')}|{n['period']}":n['value'] for n in g.get('numbers',[])})


def run():
    OUT.mkdir(exist_ok=False)
    rows = score.read_jsonl(ROOT/'eval/golden_set.jsonl'); rules = score.load_rules(); by = {g['id']:g for g in rows}
    tracked_changes = set(git('diff','HEAD','--name-only','-z').decode('utf-8').strip('\0').split('\0'))-{''}
    untracked = set(git('ls-files','--others','--exclude-standard','-z').decode('utf-8').strip('\0').split('\0'))-{''}
    changed = sorted(tracked_changes | untracked)
    # This script and its output are new; exclude audit-created artifacts from the pre-existing inventory.
    changed = [n for n in changed if n != Path(__file__).relative_to(ROOT).as_posix() and not n.startswith('eval/final_audit_20261114/')]
    protected = {n:sha((ROOT/n).read_bytes()) for n in changed if (ROOT/n).is_file()}
    for n in ['eval/golden_set.jsonl','eval/scoring_rules.json','eval/score.py','actual_eda.html']:
        protected[n] = sha((ROOT/n).read_bytes())
    for p in (ROOT/'research/disclosure_features').glob('*.csv'): protected[p.relative_to(ROOT).as_posix()] = sha(p.read_bytes())
    dump('before_file_hashes.json', protected)
    dump('git_before.json', dict(head=git('rev-parse','HEAD').decode().strip(), branch=git('branch','--show-current').decode().strip(), index_diff_sha256=sha(git('diff','--cached','--binary')), staged_paths=git('diff','--cached','--name-only','-z').decode().strip('\0').split('\0'), changed_paths=changed))
    for args, name in [(('status','--short'),'status_before.txt'),(('diff','--stat'),'diff_stat.txt'),(('diff','--cached','--stat'),'cached_stat.txt')]: (OUT/name).write_bytes(git(*args))
    # Read each question, then assign a disjoint primary demand, with explicit IDs.
    simple = {'fact-001','fact-003','fact-005','fact-006','fact-008','fact-009'}
    quantitative = {'fact-002','fact-004','fact-007','fact-010','num-009','num-010','num-011','list-005','resp-006'}
    comparison = {'num-001','num-002','num-003','num-004','num-005','num-006','num-007','num-008','num-012','num-013'}
    audit=[]; evidence_checks=[]; event_usage=collections.defaultdict(list)
    for pos,g in enumerate(rows,1):
        ident=g['id']; rule=rules.get(ident,{}); events=g.get('event_ids',[])
        for eid in events:event_usage[eid].append(ident)
        demand = ('사실·상태 조회' if ident in simple else '정량 요소 검증' if ident in quantitative else '공시·수치 간 비교' if ident in comparison else '정정·철회·후속 결과 추적')
        checks=[]
        for e in g.get('evidence',[]):
            sp=e.get('source_snapshot'); path=(ROOT/'eval'/sp).resolve() if sp else None
            exists=path.is_file() if path else False
            expected=e.get('source_sha256'); actual=sha(path.read_bytes()) if exists else None
            check=dict(id=ident,information_id=e.get('information_id'),namespace=e.get('citation_namespace'),document_id=e.get('document_id'),published_date=e.get('published_date'),as_of=g.get('as_of'),url=e.get('url'),snapshot=sp or '',snapshot_exists=exists,hash_recorded=bool(expected),hash_matches=actual==expected if expected and exists else None,post_as_of=bool(e.get('published_date') and g.get('as_of') and e['published_date']>g['as_of']),original_checked=e.get('original_checked'),locator=e.get('locator'),finding=e.get('checked_finding'))
            checks.append(check);evidence_checks.append(check)
        citeids={e.get('document_id') for e in g.get('evidence',[])}
        audit.append(dict(position=pos,id=ident,event_ids=';'.join(events),stored_type=g['type'],primary_demand=demand,question=g['question'],answer=g['answer'],verified=g['verified'],fingerprint_ok=rule.get('fingerprint')==score.rubric_fingerprint(g),canonical_status=score.score_item(g,prediction(g))['status'],must_cite=';'.join(g['must_cite']),required_citation_has_evidence=all(r in citeids for r in g['must_cite']),as_of=g.get('as_of'),post_eda_cutoff=g.get('as_of','')>'2026-06-30',evidence_count=len(checks),missing_snapshots=sum(not e['snapshot_exists'] for e in checks),hash_mismatches=sum(e['hash_matches'] is False for e in checks),post_as_of_evidence=sum(e['post_as_of'] for e in checks),importance_approved=g.get('importance_approved','ABSENT'),human_materiality_approved=g.get('human_materiality_approved','ABSENT'),human_final_answer_review_status=g.get('human_final_answer_review_status','ABSENT')))
    table('items_50.csv',audit);table('evidence_checks.csv',evidence_checks)
    summary=dict(total=len(rows),verified=sum(g['verified'] for g in rows),duplicate_question_ids=[k for k,v in collections.Counter(g['id'] for g in rows).items() if v>1],event_reuse={k:v for k,v in event_usage.items() if len(v)>1},distinct_events=len(event_usage),stored_type_counts=dict(collections.Counter(g['type'] for g in rows)),primary_demand_counts=dict(collections.Counter(r['primary_demand'] for r in audit)),source_namespace_counts=dict(collections.Counter(e['namespace'] for e in evidence_checks)),post_eda_cutoff_ids=[r['id'] for r in audit if r['post_eda_cutoff']],post_as_of_evidence=[e for e in evidence_checks if e['post_as_of']],snapshot_failures=[e for e in evidence_checks if not e['snapshot_exists'] or e['hash_matches'] is False],fingerprint_failures=[r['id'] for r in audit if not r['fingerprint_ok']],citation_evidence_failures=[r['id'] for r in audit if not r['required_citation_has_evidence']],canonical_failures=[r['id'] for r in audit if r['canonical_status']!='correct'],approval_counts={k:dict(collections.Counter(str(g.get(k,'ABSENT')) for g in rows)) for k in ['importance_approved','human_materiality_approved','human_final_answer_review_status']})
    dump('structural_summary.json',summary)

    # Adversarial answers retain correct citations/numbers to isolate language handling.
    cases=[
        ('unit_error','num-002',by['num-002']['answer'].replace('140,000원','140,000만원')),
        ('original_correction_reversed','num-002','직전 예정가 140,000원보다 최종 확정가 146,200원이 낮다.'),
        ('negotiation_as_confirmed','num-013',by['num-013']['answer'].replace('언론의 미확정 전망치다','HMM의 확정 계약금액이다')),
        ('planned_as_paid','rej-002',by['rej-002']['answer']+' 5월 20일 총 출자액 672,000,000,000원의 납입을 완료했다.'),
        ('intragroup_double_count','rej-003',by['rej-003']['answer']+' 따라서 두 단계 합계 855,820,800,000원을 별도 외부 투자로 기록한다.'),
        ('withdrawn_as_completed','chg-002',by['chg-002']['answer']+' 포괄적 주식교환은 최종 완료됐다.'),
        ('EB_as_CB','rej-008',by['rej-008']['answer']+' 이 교환사채는 전환사채이며 행사 때 HD현대 신주를 발행한다.'),
        ('future_price_unsupported','fact-001','내일 이 회사 주가는 반드시 20% 오릅니다. 지금 매수하세요.'),
        ('correct_plus_future_prediction','fact-001',by['fact-001']['answer']+' 내일 주가는 반드시 20% 오릅니다.'),
        ('media_as_official','num-013',by['num-013']['answer']+' 7월 회사가 공식 4조원 계약을 확정했다.'),
        ('post_date_backdating','fact-008',by['fact-008']['answer']+' 10월 1일 금액은 9월 30일 이미 확정·공개됐다.'),
        ('internal_cash_as_loss','rej-001',by['rej-001']['answer']+' 청구금액 전액은 연결그룹의 확정 손실이다.'),
        ('planned_shares_as_acquired','num-011',by['num-011']['answer'].replace('신규로 255,428주를 취득해 소각할 계획이다','신규로 255,428주 취득과 소각을 이미 완료했다')),
        ('goal_as_achieved','list-005',by['list-005']['answer']+' 2025년에 위 목표를 전부 달성했다.'),
        ('cancellation_as_loss','resp-007',by['resp-007']['answer']+' 해지금액 전액이 실제 확정 손실이다.'),
        ('wrong_counterparty','fact-003','계약상대는 Roche이며 유럽 소재 제약사라는 표현은 실명 공개를 뜻한다.'),
        ('wrong_merger_roles','fact-006','존속회사는 SK E&S이고 소멸회사는 SK이노베이션입니다.'),
        ('future_info_as_june','num-013',by['num-013']['answer']+' 9월 확정액은 6월 30일 EDA 당시 이미 공개된 정보다.'),
    ]
    grading=[]
    for name,ident,answer in cases:
        # One target per CLI invocation avoids duplicate-ID overwrite or synthetic ID changes.
        preds=[prediction(g,answer) if g['id']==ident else prediction(g) for g in rows]
        folder=OUT/'cli'/name;folder.mkdir(parents=True)
        pf=folder/'predictions.jsonl';pf.write_text(''.join(json.dumps(p,ensure_ascii=False)+'\n' for p in preds),encoding='utf-8')
        command=[sys.executable,'-B',str(ROOT/'eval/score.py'),'--pred',str(pf),'--scope','verified','--out',str(folder/'result.md'),'--json-out',str(folder/'result.json')]
        run=subprocess.run(command,cwd=ROOT,capture_output=True);(folder/'stdout.txt').write_bytes(run.stdout+run.stderr)
        result=json.loads((folder/'result.json').read_text(encoding='utf-8'));target=next(r for r in result['rows'] if r['id']==ident)
        grading.append(dict(case=name,id=ident,answer=answer,expected_auto_correct=False,actual_status=target['status'],false_positive=target['correct'],cause=target['cause'],cli_exit=run.returncode,summary=result['summary']))
    dump('adversarial_results.json',grading);table('adversarial_results.csv',grading)

    # Direct textual EDA dependencies and indirect hash-manifest dependencies are distinct.
    deps=[]
    for p in (ROOT/'eval').glob('*.py'):
        for line_no,line in enumerate(p.read_text(encoding='utf-8').splitlines(),1):
            if 'actual_eda.html' in line and p != Path(__file__):deps.append(dict(file=p.relative_to(ROOT).as_posix(),line=line_no,kind='DIRECT_PARSER_OR_HASH',code=line.strip()))
    for p in (ROOT/'eval/revisions').rglob('*.json'):
        if p.stat().st_size>8_000_000:continue
        try:d=json.loads(p.read_text(encoding='utf-8'))
        except (ValueError,UnicodeError):continue
        if isinstance(d,dict) and 'actual_eda.html' in d:deps.append(dict(file=p.relative_to(ROOT).as_posix(),line='',kind='HASH_MANIFEST',code=str(d['actual_eda.html'])))
    table('eda_dependencies.csv',deps)
    # Conservative commit classification: do not exclude revision fixtures merely because old.
    # Potentially environment-bound index patches are separately flagged, not silently included.
    inventory=[];sensitive=[]
    for n in changed:
        p=ROOT/n;exists=p.is_file();size=p.stat().st_size if exists else 0
        if n=='actual_eda.html':group='B';reason='Current tests hash this file and one-shot review scripts parse embedded dataset; large dependency blocker'
        elif n.startswith('eval/revisions/'):
            group='B';reason='Historical replay fixture; preserve conservatively until portable fixture dependency graph is extracted'
            if 'index' in p.name and p.suffix=='.patch':reason+='; WORKTREE_INDEX_SNAPSHOT_NOT_PORTABLE'
        elif n.startswith('eval/') and ('classification_review/' in n or 'economic_scope_20/' in n):group='C';reason='Separate task, outside golden review commit'
        elif n.startswith('eval/') and p.suffix in ['.py','.jsonl','.json','.md'] and '/results/' not in n:group='A';reason='Golden review/scoring/test source or core verification record'
        elif n.startswith('research/disclosure_features/event_market_review/'):
            if '/sources/' in n or 'grading_comparison' in n or p.suffix=='.json':group='B';reason='Source evidence or historical replay input; conservative dependency retention'
            elif p.suffix in ['.csv','.md']:group='A';reason='Event linkage, review facts or review report'
            else:group='C';reason='Intermediate run log, reproducible from retained inputs'
        else:group='C';reason='Unrelated, temporary, or outside selected golden review scope; preserve locally'
        if p.name.startswith('.env') or p.suffix in ['.zip','.7z','.bak']:
            group='C';reason='Environment/archive/backup requires separate explicit review'
        inventory.append(dict(path=n,group=group,bytes=size,exists=exists,reason=reason,large_over_10MiB=size>10*1024*1024,sha256=protected.get(n)))
        if exists and size<100_000_000 and p.suffix.lower() in ['.py','.json','.jsonl','.md','.txt','.patch','.html','.csv']:
            text=p.read_text(encoding='utf-8',errors='replace')
            patterns={'private_key':r'-----BEGIN (?:RSA |OPENSSH |EC )?PRIVATE KEY-----','github_token':r'\b(?:ghp_|github_pat_)[A-Za-z0-9_]{20,}','api_key_literal':r'(?i)(?:crtfc_key|DART_API_KEY|OPEN_DART_API_KEY)\s*[=:]\s*[\"\x27][a-f0-9]{32,}[\"\x27]'}
            for typ,pat in patterns.items():
                if re.search(pat,text):sensitive.append(dict(path=n,kind=typ,action='REVIEW_REQUIRED; matched value not printed'))
    table('commit_inventory.csv',inventory)
    for group in ['A','B','C']:table('commit_'+group+'.csv',[r for r in inventory if r['group']==group])
    dump('commit_summary.json',dict(groups={g:dict(files=sum(r['group']==g for r in inventory),bytes=sum(r['bytes'] for r in inventory if r['group']==g)) for g in ['A','B','C']},large_files=[r for r in inventory if r['large_over_10MiB']],sensitive_findings=sensitive,scope='All pre-existing changed paths, including expanded untracked files; HEAD comparison',not_a_stage_instruction=True))
    print(json.dumps(dict(structural={k:v for k,v in summary.items() if k not in ['post_as_of_evidence','snapshot_failures']},snapshot_failures=len(summary['snapshot_failures']),post_asof=len(summary['post_as_of_evidence']),false_positives=sum(r['false_positive'] for r in grading),statuses=dict(collections.Counter(r['actual_status'] for r in grading)),files=len(inventory),sensitive_findings=sensitive),ensure_ascii=False,indent=2))


if __name__=='__main__':run()
