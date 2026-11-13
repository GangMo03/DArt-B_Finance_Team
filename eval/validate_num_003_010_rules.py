"""Run scoped/full regressions and schema; write a new, non-overwriting record."""
from collections import Counter
from html import unescape
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
REV=HERE/'revisions/20261112_num_003_010_rules'

def main():
    out=HERE/'num_003_010_validation_20261112'
    if out.with_suffix('.json').exists() or out.with_suffix('.md').exists():
        raise SystemExit('Refusing to overwrite existing validation records')
    from test_num_003_010_rules import compare, IDS
    from test_scoring import BY_ID
    cases=compare()
    runs=[]
    for args in [ ['-m','unittest','discover','-s','eval','-p','test_num_003_010_rules.py','-v'],
                  ['-m','unittest','discover','-s','eval','-p','test*.py','-v'],
                  ['eval/validate_golden.py','--file','eval/golden_set.jsonl','--min-verified','33'] ]:
        p=subprocess.run([sys.executable,'-B',*args],cwd=ROOT,capture_output=True,encoding='utf-8',errors='replace')
        runs.append(dict(command=[sys.executable,'-B',*args],returncode=p.returncode,stdout=p.stdout,stderr=p.stderr))
    evidence=[]
    for ident in sorted(IDS):
        for e in BY_ID[ident]['evidence']:
            record=dict(id=ident,**e)
            if e.get('source_snapshot'):
                raw=(HERE/e['source_snapshot']).read_bytes()
                encoding='cp949' if '90edb98' in e['source_snapshot'] else 'utf-8'
                text=unescape(re.sub('<[^>]+>',' ',raw.decode(encoding)))
                text=re.sub(r'\s+',' ',text)
                needles={'num-006':['830,000','890,000'], 'num-007':['3,623,075','4,140,657','20,703,283'],
                         'num-008':['2,486,579,757,834','사우디','4.7']} .get(ident,[])
                record['local_read']=True
                record['snapshot_hash_matches']=hashlib.sha256(raw).hexdigest()==e['source_sha256']
                record['excerpts']=[text[max(0,m.start()-90):m.end()+150] for s in needles for m in list(re.finditer(re.escape(s),text))[:3]]
            else:
                record['local_read']=False
                record['review_note']='기존 검증 기록 확인; 이번에 저장 원문 사본을 직접 읽은 것으로 표시하지 않음'
            evidence.append(record)
    old=json.loads((REV/'scoring_rules.json').read_text(encoding='utf-8'))['items']
    current=json.loads((HERE/'scoring_rules.json').read_text(encoding='utf-8'))['items']
    git=['git','-c','safe.directory='+ROOT.as_posix()]
    stat=subprocess.run([*git,'diff','--stat'],cwd=ROOT,capture_output=True,encoding='utf-8',errors='replace')
    status=subprocess.run([*git,'status','--short'],cwd=ROOT,capture_output=True,encoding='utf-8',errors='replace')
    payload=dict(cases=cases,passed=sum(c['passed'] for c in cases),failed=sum(not c['passed'] for c in cases),
                 rules={i:dict(before=old[i],after=current[i]) for i in sorted(IDS)},evidence=evidence,
                 runs=runs,git_diff_stat=stat.stdout,git_status=status.stdout)
    out.with_suffix('.json').write_text(json.dumps(payload,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    L=['# num-003~010 채점 기준 검수·실행 기록','',
       '2026-11-12. 외부 API·Git commit/push 없이 저장 자료만 확인했다. 골든셋·CSV·src·유형검수/CAR 자료는 변경하지 않았다.',
       '', '## 간결 답변과 숫자 계약', '',
       '| 문항 | 답변 | 수정 전(숫자 포함 / 생략) | 수정 후 |','|---|---|---|---|']
    for ident in ['num-003','num-004','num-005']:
        a=next(c for c in cases if c['id']==ident and c['case']=='concise_with_numbers')
        b=next(c for c in cases if c['id']==ident and c['case']=='concise_without_numbers')
        L.append(f"| {ident} | {a['answer']} | {a['before']} / {b['before']} | {a['after']} / {b['after']} |")
    L+=['','`numbers_optional_answers`는 정확히 승인된 완전 문장에만 적용한다. 이 문장으로 의미 판정이 correct이고 fingerprint도 일치할 때 빈/생략 numbers를 허용한다. num_ok=null은 검사를 통과한 수치가 있다는 뜻이 아니라 질문에 불필요한 숫자가 생략됐다는 뜻이다.',
        '숫자/단위가 하나라도 있으면 기존 전체 수치 검사로 돌아간다. 잘못된 숫자·시점·계약이 추가된 문장은 완전 일치하지 않아 자동 승인되지 않는다. 인용은 생략할 수 없다.',
        '문장 속 정확한 단위 환산은 명시된 형태만 지원한다. 구조화 numbers는 기존 골든셋 단위/키를 유지해야 하며 자동 단위 환산을 도입하지 않았다.', '',
        '## 문항별 검토', '']
    changes={6:'가격 인상이라는 결론만으로 승인. 83만원→89만원 환산과 날짜·방향을 전체 문법으로 검사. 실제 집행액으로 바꾸면 승인하지 않음.',
             7:'범위뿐 아니라 수량과 분모를 묻는 질문이므로 회사 예정 3,623,075주·공동 최대 예정 4,140,657주·분모 20,703,283주는 필수. 질문이 직접 요구하지 않는 근사 17.5%/20%는 생략 가능.',
             8:'해외법인 포함 전체가 본사보다 크다는 결론만 승인 가능. 본사 정확액 및 억원/조원 환산, 전체 약 4.7조원, 본사 포함 관계를 명시한 문법 추가. 프로젝트 전체를 본사와 합산하는 답은 승인하지 않음.',
             9:'확정 40대·옵션 10대라는 대수 대응은 필수. 자연스러운 조사와 비교 표현 추가. 확정 50대/수량 반전/대소 반전은 오답; 완료·인도 주장 등 새 표현은 보류.',
             10:'어느 쪽 비율이 큰지 묻는 질문이므로 HD현대중공업이 더 크다는 결론만 승인. 수치를 쓰면 16.96%/2.92%, bp 표현은 1696bp/292bp. 분모 연도를 쓰면 각각 2022/2024여야 함.'}
    for i in range(6,11):
        ident=f'num-{i:03}';g=BY_ID[ident]; rows=[c for c in cases if c['id']==ident]
        L += [f'### {ident}', '', '**질문 원문**', '', g['question'], '', '**기대 답변 전체(변경 없음)**', '',g['answer'],'',
              '**수정 근거와 실제 규칙**', '',changes[i], '',
              'verified='+str(g['verified'])+'; 기준일='+g['as_of']+'. accepted_answers와 fullmatch statement_forms가 실행 규칙이다. required_relations는 설명용이다.', '',
              '**원문 확인 상태**', '']
        for e in [e for e in evidence if e['id']==ident]:
            L.append(f"- {e.get('published_date')} · {e.get('citation_namespace')}:{e.get('document_id')} · [공식 링크]({e['url']}) · {e.get('locator')}")
            if e['local_read']:
                L.append(f"  저장 원문 직접 열람: `{e['source_snapshot']}`; SHA-256 일치={e['snapshot_hash_matches']}.")
            else: L.append('  기존 검증 기록만 재확인. 이번 직접 원문 재검증은 아님.')
        L+=['','**문항별 테스트 결과**','', '| 사례 | 수정 전 | 수정 후 |','|---|---|---|']
        for c in rows: L.append(f"| {c['case']} | {c['before']} | {c['after']} |")
        L+=['']
    L+=['## 사실 검토와 미해결 사항','',
        '- num-006: 2024-10-02 최초→10-11 정정, 주당 830,000→890,000원(60,000원 인상). 실제 취득완료 총액 비교가 아니다.',
        '- num-007: 10-28 보고서에 기록된 예정수량 비교다. 회사/공동 범위가 다르며 공동 최대 4,140,657=3,623,075+517,582. 분모 20,703,283주에 대해 각각 반올림 17.5%/20.0%. 실제 취득수량으로 바꾸지 않았다.',
        '- num-008: 2026-09-11 SAN-7 본사 2,486,579,757,834원은 사우디 법인 포함 전체 약 4.7조원에 포함된다. 전체가 근삿값이므로 정확한 해외법인 차액을 산출하지 않았다.',
        '- num-009: 2025-03-26 계획의 확정 40대·옵션 10대. 옵션을 확정에 더하지 않으며 목록가격은 실제 지급액이 아니다. 이번에는 기존 기록 확인에 한정.',
        '- num-010: 16.96% > 2.92%; 각각 2022/2024 연결 매출 분모. 동일 연도 성장률 비교가 아니다. 이번에는 기존 기록 확인에 한정.',
        '- KIND 문서 식별자는 DART 접수번호로 바꾸지 않았다. num-008만 저장 evidence의 DART namespace를 사용한다.',
        '- 원문 미확보 009/010의 재검증, 새로운 자유 표현·문장 순서·미지원 단위 환산, 불분명한 추가 설명은 미해결/수동 검토다. 원문 정답·질문·verified·fingerprint는 변경하지 않았다.',
        '', '## 실행과 보존', '',f"새 반례 {len(cases)}건: {payload['passed']} 통과 / {payload['failed']} 실패.",
        '기존 보존 테스트에는 이번 승인된 8개 규칙 스냅샷만 연결했다. 과거 해시는 그대로 두고, 변경 승인된 score.py는 수정 전 파일의 기존 해시와 현재 코드의 정확한 허용 delta를 각각 검사한다. 역사적 통합 해시는 scorer만 수정 전 bytes로 대조하여 기존 팀원 변경 문제와 분리했다.', '']
    for run in runs:
        L += ['`'+' '.join(run['command'][1:])+'` — 종료코드 '+str(run['returncode']), '', '```text',run['stdout']+run['stderr'],'```','']
    L+=['## Git diff', '', '현재 작업 트리에는 앞선 num-001~005 작업도 포함된다. 아래 stat은 누적이며 이번 승인 범위는 003~010이다.', '', '```text',stat.stdout,status.stdout,'```',
        '이번 코드/규칙: score.py, scoring_rules.json. 기존 보존 검사의 승인 범위 갱신: complete_general_golden.py, test_scoring.py, test_fact_rules.py, test_fact_006_010_rules.py, test_num_rules.py. 추가: revise_num_003_010_rules.py, test_num_003_010_rules.py, validate_num_003_010_rules.py, 이번 기록 JSON/MD 및 revisions/20261112_num_003_010_rules/.',
        '기존 검증 기록·CSV·골든셋·팀원 코드는 덮어쓰지 않았다. 전체 전후 판정과 before/after 규칙은 동일 이름 JSON에 저장했다.']
    out.with_suffix('.md').write_text('\n'.join(L)+'\n',encoding='utf-8')
    print(json.dumps(dict(cases=len(cases),passed=payload['passed'],failed=payload['failed'],returncodes=[r['returncode'] for r in runs]),ensure_ascii=False))

if __name__=='__main__':main()
