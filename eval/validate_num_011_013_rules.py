"""New validation record; no historical output or input is overwritten."""
from collections import Counter
from html import unescape
import difflib
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
REV=HERE/'revisions/20261112_num_011_013_rules'

def main():
    out=HERE/'num_011_013_validation_20261112'
    if any(out.with_suffix(ext).exists() for ext in ['.json','.md']):
        raise SystemExit('Refusing to overwrite validation records')
    from test_num_011_013_rules import compare,previous_twenty,IDS
    from test_scoring import BY_ID
    cases=compare();previous=previous_twenty()
    old=json.loads((REV/'scoring_rules.json').read_text(encoding='utf-8'))['items']
    current=json.loads((HERE/'scoring_rules.json').read_text(encoding='utf-8'))['items']
    evidence=[]
    for ident in sorted(IDS):
        for e in BY_ID[ident]['evidence']:
            record=dict(id=ident,**e)
            if e.get('source_snapshot'):
                raw=(HERE/e['source_snapshot']).read_bytes()
                text=unescape(re.sub('<[^>]+>',' ',raw.decode('cp949')))
                text=re.sub(r'\s+',' ',text)
                record.update(local_original_read=True,sha256_matches=hashlib.sha256(raw).hexdigest()==e['source_sha256'],
                              text=text)
            else:record.update(local_original_read=False,review_scope='기존 검증 기록만 확인. 이번에 저장 원문 재검증한 것으로 주장하지 않음.')
            evidence.append(record)
    runs=[]
    commands=[['-m','unittest','discover','-s','eval','-p','test_num_011_013_rules.py','-v'],
              ['-m','unittest','discover','-s','eval','-p','test*.py','-v'],
              ['eval/validate_golden.py','--file','eval/golden_set.jsonl','--min-verified','33']]
    for args in commands:
        p=subprocess.run([sys.executable,'-B',*args],cwd=ROOT,capture_output=True,encoding='utf-8',errors='replace')
        runs.append(dict(command=[sys.executable,'-B',*args],exit_code=p.returncode,stdout=p.stdout,stderr=p.stderr))
    git=['git','-c','safe.directory='+ROOT.as_posix()]
    stat=subprocess.run([*git,'diff','--stat'],cwd=ROOT,capture_output=True,encoding='utf-8',errors='replace')
    status=subprocess.run([*git,'status','--short'],cwd=ROOT,capture_output=True,encoding='utf-8',errors='replace')
    changed=[i for i in old if old[i]!=current[i]]
    scoped_diff='\n'.join(difflib.unified_diff(json.dumps(old,ensure_ascii=False,indent=2).splitlines(),
        json.dumps(current,ensure_ascii=False,indent=2).splitlines(),fromfile='before/scoring_rules.json',tofile='after/scoring_rules.json'))
    payload=dict(cases=cases,previous_twenty=previous,evidence=evidence,runs=runs,changed_rule_ids=changed,
                 rules={i:dict(before=old[i],after=current[i]) for i in sorted(IDS)},
                 score_byte_identical=(HERE/'score.py').read_bytes()==(REV/'score.py').read_bytes(),
                 git_diff_stat=stat.stdout,git_status=status.stdout,scoped_rule_diff=scoped_diff)
    out.with_suffix('.json').write_text(json.dumps(payload,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    L=['# num-011~013 검수 및 채점 회귀 검증','',
       '2026-11-12 (Asia/Seoul). 외부 API 호출·Git commit/push 없음. 골든셋 질문·정답·verified·근거·CSV·src·유형검수/CAR 자료는 변경하지 않았다.', '',
       f"새 판정 사례 {len(cases)}개 중 {sum(c['passed'] for c in cases)}개 기대값 일치. 앞선 fact-001~010·num-001~010의 승인 표현/추가 모순/숫자 생략 전후 {len(previous)}개 중 {sum(c['passed'] for c in previous)}개 판정 동일.",
       'score.py는 수정 전후 바이트가 동일하다. 변경된 규칙은 num-011, num-012, num-013뿐이며 fingerprint는 유지한다.', '',
       '## 질문·기대 답변·근거', '']
    findings={
        'num-011': ('2025-05-19 확정 발행가를 반영한 유상증자 자금 용도의 두 항목이다. 타법인 1,300,840,000,000원 > 시설 354,100,000,000원. 차이는 946,740,000,000원. 13008.4억원/3541억원 및 1.30084조원/0.3541조원과 각각 같다. 실제 지급·집행 완료 금액으로 해석하지 않는다.',
                    '큰 항목만 묻는 질문에 맞춰 타법인 증권 취득자금이라는 비교 결론만 승인한다. 수치를 쓰면 항목별 값·단위·05-19 시점·기업 및 방향을 fullmatch 문법으로 검사한다. 금액·날짜·집행 완료 등 추가 주장은 자동 승인하지 않는다.'),
        'num-012': ('한화오션 2023-08-23 신고서의 신주 수 89,485,500주 > 삼성SDI 2025-05-19 공시의 11,821,000주. 차이는 77,664,500주. 각 8948.55만주/1182.1만주. 서로 다른 회사·시점·증자 사건의 신주 수를 비교하며 합산하거나 동일 사건으로 연결하지 않는다. 한화오션 당시 발행가 22,350원은 예정가이며 주식 수 비교와 분리한다.',
                    '어느 쪽이 많은지만 묻기 때문에 한화오션이라는 결론만 승인한다. 수치를 쓰면 회사별 수량·주/만주/억주 환산·명시한 공시일·비교 방향을 검사한다. 발행예정을 완료로 바꾼 답변은 자동 오답이다.'),
        'num-013': ('2026-07-09 미확정 해명과 2026-09-08 확정 공시의 상태를 비교한다. 계약일 09-07과 공개일 09-08은 다르다. 공시금액 4,697,159,508,000원 = 46971.59508억원 = 4.697159508조원. HMM의 Vale International SA 장기화물운송계약 금액이며 관련 신규시설투자 금액과 혼합하지 않는다. 원문은 환율·유가·항로·가동일수 및 계약 연장 등에 따른 변동 가능성을 명시한다. 확정 공시는 실제 수입/집행 완료 또는 불변 금액이라는 뜻이 아니다.',
                    '미확정 단계에서 확정액 기입 불가, 09-08 확정 공시금액, 계약일 09-07/공개일 09-08을 필수로 유지한다. 이 네 요소를 담은 간결 문장과 정확한 원/억원/조원 환산 문법을 추가했다. 구조화 금액 생략은 허용하지 않는다.')}
    for ident in sorted(IDS):
        g=BY_ID[ident]
        L += [f'### {ident}', '', '**질문 원문**', '', g['question'], '', '**현재 정답 전체(변경 없음)**', '', g['answer'], '',
              f"verified={g['verified']}; as_of={g['as_of']}; 사건={', '.join(g['event_ids'])}; 공개이력={', '.join(g['information_ids'])}.",'',
              '**근거와 원문 확인 상태**','']
        for e in [e for e in evidence if e['id']==ident]:
            L += [f"- {e['company']} / {e['published_date']} / {e['title']} / {e['citation_namespace']}:{e['document_id']}",
                  f"  [공식 원문]({e['url']}); 위치: {e['locator']}"]
            if e['local_original_read']:
                L.append(f"  이번에 저장 원문 직접 열람: `{e['source_snapshot']}`; SHA-256 일치={e['sha256_matches']}.")
            else:L.append('  이번에는 기존 golden evidence·검증 보고서만 확인. 해당 문서의 저장 원문 사본은 찾지 못했다. 새 원문 검증으로 보고하지 않는다.')
        L += ['', '**사실·범위·계산 검토**', '',findings[ident][0], '', '**발견한 문제와 수정한 실행 규칙**', '',findings[ident][1], '',
              'accepted_answers의 완전 문장 또는 statement_forms의 전체 문장 일치가 실행 규칙이다. required_relations는 설명용이며 독립 의미 판정기로 실행되지 않는다.', '',
              '| 사례 | 수정 전 | 수정 후 | 기대 일치 |','|---|---|---|---|']
        for c in [c for c in cases if c['id']==ident]:L.append(f"| {c['case']} | {c['before']} | {c['after']} | {c['passed']} |")
        L+=['']
    L+=['## 숫자 생략 예외와 경계','',
        '- num-011~012에만 승인된 간결 문장 목록을 추가했다. 기존 num-003~010의 목록과 fact/num-001~010 규칙은 변경하지 않았다.',
        '- 현재 예외는 num-003/004/005/006/008/010/011/012의 명시적 승인 문장에만 있다. 질문이 수량·분모를 직접 요구하는 num-007/009, 단계별 금액과 날짜를 요구하는 num-013에는 없다.',
        '- 숫자 필드가 전부 비었거나 생략됐을 때만 허용한다. 일부 값만 제출하거나 잘못된 값/단위를 제출하면 기존 엄격한 검사를 적용한다. 필수 인용은 유지한다.',
        '- 자연어의 명시된 정확한 단위 환산은 허용한다. 구조화 numbers는 기존 키·단위를 사용한다. 임의의 구조화 단위 환산을 추가하지 않았다.',
        '- 새 표현·추가 문장·다른 계약·틀린 시점이 승인 문법 밖이면 manual_review다. 정답으로 추정하지 않는다. 명시적 파싱으로 모순이 확인되는 경우만 incorrect다.', '',
        '## 원문 이력과 사람이 판단할 부분','',
        '- num-011: 기존 기록은 03-14 최초, 03-24 일정 변경, 04-09 1차 발행가, 04-30 특수관계인 참여, 05-19 최종 발행가 확정 이력을 기재한다. 이번에는 과거 각 본문을 직접 재확인하지 않았다. 05-19 자금 항목에 다른 날짜 금액을 섞지 않는다.',
        '- num-012: 한화오션 08-23 신고서와 SDI 05-19 정정본이라는 서로 다른 기준문서를 유지했다. 후속 한화오션 발행가 정정 이력을 해당 질문의 주식 수 비교에 소급하지 않는다. 이번 원문 직접 재검증은 미완료다.',
        '- num-013: 09-08 원문은 07-09 및 08-07 미확정 해명에 대한 확정공시임을 명시한다. 이는 정정 전후 가격 인상 비교가 아니며, 이 작업에서 08-07 원문을 직접 열람하지 않았다. 07-09 미확정액을 0원으로 해석하지 않는다.',
        '- KIND 식별자와 DART 접수번호는 namespace를 구분했다. num-011/012의 DART 대응번호는 미확인이며 생성하지 않았다.',
        '- num-011/012 저장 원문 재확보, 문법 밖의 자연어 표현 및 추가 주장의 사실 판정은 사람이 확인해야 한다. golden 정답 자체의 명백한 오류는 확인하지 못했다.', '',
        '## 테스트 실행 기록','']
    for run in runs:
        L += ['`'+' '.join(run['command'][1:])+'` — 종료코드 '+str(run['exit_code']),'','```text',run['stdout']+run['stderr'],'```','']
    L += ['기존 README.txt LF/CRLF 해시 실패와 팀원 코드의 과거 통합 보존 해시 실패는 이번 수정과 구분한다. 기대 해시는 변경하지 않았다. 이번 보존 테스트는 작업 시작 시점의 원본 입력과 score.py를 별도 SHA-256으로 확인한다.', '',
          '## 변경 파일과 Git diff','',
          'scoring_rules.json의 3개 규칙 및 새 회귀 테스트/실행 기록을 추가했다. 기존 보존 테스트와 complete_general_golden.py는 정확한 이번 승인 스냅샷을 사용하도록 갱신했다. 다른 문항 규칙이나 역사적 해시 값은 바꾸지 않았다.',
          '기존 미커밋 변경이 포함된 누적 stat:', '', '```text',stat.stdout,status.stdout,'```','',
          '이번 작업 시작 대비 규칙 diff:', '', '```diff',scoped_diff,'```','',
          'score.py의 이번 diff는 0이다. 전체 전후 판정·원문 발췌·규칙 before/after·프로세스 출력은 같은 이름 JSON에 기록했다.']
    out.with_suffix('.md').write_text('\n'.join(L)+'\n',encoding='utf-8')
    print(json.dumps(dict(cases=len(cases),passed=sum(c['passed'] for c in cases),previous_cases=len(previous),
                         previous_identical=sum(c['passed'] for c in previous),returncodes=[r['exit_code'] for r in runs],
                         changed_rules=changed,score_unchanged=payload['score_byte_identical']),ensure_ascii=False))

if __name__=='__main__':main()
