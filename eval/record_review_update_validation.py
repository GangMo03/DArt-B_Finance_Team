"""Persist fresh test outputs without overwriting any earlier report."""
from collections import Counter
import json
from pathlib import Path
import subprocess
import sys

from review_revision import ROOT,REV,replacement
from validate_review_update import OUT,check,read

def main():
    outputs=[OUT/'validation_results.json',OUT/'review_report.md']
    if any(p.exists() for p in outputs):raise SystemExit('Refusing to overwrite existing migration validation')
    result=check();runs=[]
    for command in [['-m','unittest','discover','-s','eval','-p','test*.py','-v'],
                    ['eval/validate_golden.py','--file','eval/golden_set.jsonl','--min-verified','33'],
                    ['research/disclosure_features/validate_readme.py','--check-readme','--summary']]:
        p=subprocess.run([sys.executable,'-B',*command],cwd=ROOT,capture_output=True,encoding='utf-8',errors='replace')
        runs.append(dict(command=command,returncode=p.returncode,stdout=p.stdout,stderr=p.stderr))
    result=check()
    base_hashes=json.loads((REV/'before_hashes.json').read_text(encoding='utf-8'))
    changes=json.loads((REV/'authorized_changes.json').read_text(encoding='utf-8'))
    new_files=sorted(p.relative_to(ROOT).as_posix() for folder in [ROOT/'eval',OUT] for p in folder.rglob('*')
        if p.is_file() and '__pycache__' not in str(p) and p.relative_to(ROOT).as_posix() not in base_hashes)
    # Include the current-view pointer and outputs written below.
    new_files=sorted(set(new_files+['research/disclosure_features/event_market_review/current_review.json']+
                         [p.relative_to(ROOT).as_posix() for p in outputs]))
    git=['git','-c','safe.directory='+ROOT.as_posix()]
    stat=subprocess.run([*git,'diff','--stat'],cwd=ROOT,capture_output=True,encoding='utf-8',errors='replace').stdout
    status=subprocess.run([*git,'status','--short'],cwd=ROOT,capture_output=True,encoding='utf-8',errors='replace').stdout
    policy=replacement()['golden']
    payload=dict(validation=result,runs=runs,authorized_modified_files=sorted(changes),new_files=new_files,
        git_diff_stat=stat,git_status=status,policy_verified_from_new_source=True,policy_human_final_review='PENDING',
        source_citation_limitation=policy['citation_evaluation_limit'])
    outputs[0].write_text(json.dumps(payload,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    lines=['# fact-001~007 검수 누적 및 한국전력 사례 교체 결과','',
       '2026-11-12 (Asia/Seoul). 중요성 승인 7건을 누적 조회본에 반영했다. 원본 CSV 7개·다른 49문항·다른 42개 규칙·score.py·팀원 코드는 보존했다. 피처 표준화·EDA·군집화·CAR 계산·commit/push는 수행하지 않았다.', '',
       '## 반영 상태','', '| 문항 | 사건 | 반영 | 원문·시장 대조 및 제한 |','|---|---|---|---|',
       '| fact-001 | EV01 | 기존 ID·관측 재사용 | 1,533,700,000,000원·2022 연결 매출 대비 16.96%; 과거 검증 기록. 2023 보도 동일 프로젝트/계약 여부·독립 영향 미확정 |',
       '| fact-002 | EV02 | 기존 ID·관측 재사용 | 08-21 보도와 08-23 신주·예정가, 후속 1차·최종가 분리. -5.03%/-5.31%p 로컬 반올림 일치 |',
       '| fact-003 | EV05 | 기존 ID·가격 차이 보존 | 저장 공식 원문 350,773,297,800원·7.70%·유럽 고객 실명 비공개. 가격 기준 충돌·동시 정정 영향 미해결 |',
       '| fact-004 | EV09 | 추가 | NAVER 저장 공정공시의 3년 매년 1% 계획 확인. +5.56%/+5.07%p 일치. 08:08 기사 접근 실패·거래량 2.26배 원자료 미확보. 실적/AI 혼재 |',
       '| fact-005 | EV10 | 추가 | 2,500억원 기존 계획 집행 구체화. 결정 02-10/개시03-10/종료09-09 분리. +2.36%,+3.29% 일치. 2024-11 선행계획과 2025-11-11 원문 참조 연결 추가 확인 |',
       '| fact-006 | EV11 | 추가 | 06-20 보도, 07-17 장후 결정, 07-18 정규장 반응 분리. +15.57%,+5.65%,-3.17% 일치. 07-17 상승은 확정 공시 이후 반응 아님. SK온 동시 재편 미해결 |',
       '| fact-007 | EV21 | 문항 교체·사건 추가 | 정부·한국전력 공식 정책 원문에서 9.7%·10-24 적용을 신규 확인. +0.69%,+5.01%/+5.73%p 일치. 첫 보도 10시·연간4.7조 추정 원자료/가정은 미확정 |','',
       '## 새 fact-007','', '**질문**', '',policy['question'],'','**정답**','',policy['answer'],'',
       '평균 인상률과 시행일 모두 필요하다. 기존 법인 구분 승인 문장은 명시적 incorrect로 바뀌었다. 수치·날짜·방향이 파싱되는 모순은 incorrect, 미지원 새 표현/필수 사실 누락/추가 모순 문장은 manual_review다.',
       '새 verified=true는 공식 정책브리핑 원문을 이번에 대조한 결과다. 이전 질문의 verified/확인자를 승계하지 않았다. 사용자 중요성 승인 YES와 사람 최종 정답 검수 PENDING은 분리했다.',
       '공식 출처: '+policy['evidence'][0]['url'],
       '정부 정책 URL은 현 score.py의 DART/KIND 인용 검사에서 지원하지 않는다. must_cite에 가짜 번호를 넣지 않았으며 답변 의미의 자동 판정과 정책 근거 인용 검토를 분리했다. **정책 URL을 predictions.citations로 제출하면 현재 incorrect가 된다.** 실제 에이전트 평가에 사용하려면 정책 인용 지원을 별도로 수정하거나 사람 검토가 필요하다. 이번에는 score.py를 변경하지 않았다.','',
       '## 사건·공개이력·승인 정합성','',
       '- 원본 EV14 체코 원전 마스터/이력/피처/기존 참조는 그대로다. 신규 EV21 및 EV21-I01 발표·EV21-I02 시행을 보조 등록부에 추가했다. sample_id는 임의 생성하지 않았다.',
       '- 활성 사건 20개/기업20개에서만 EV14를 제외하고 EV21을 포함한다. 전체 매핑은 원본20+신규1의21행이다. active_events.csv 사용을 명시해야 하며 팀원 분석 코드에 자동 적용하지 않았다.',
       '- 기존3건은 동일 review_id를 재사용하고 개별 필드를 보존했다. 신규4건을 더한 현재 검수본은7행이다. 이전 표와 현재 표를 합쳐 중복 집계하지 않는다.',
       '- fact-008(LG전자 EV17), fact-009(SK EV18), fact-010(LGES EV19)은 기존 질문·정답·규칙을 보존하고 중요성 승인은 PENDING으로 유지했다.',
       '- 최초 보도·공식 발표·계약 개시·정책 시행일은 별도 단계다. 실제 수익률은 같은 구간의 종가/코스피 비교이며 CAR 또는 인과적 효과가 아니다.',
       '- 초기 3건 생성기와 과거 검증 로그는 그대로다. current_review.json이 새 조회본을 가리키고, 이전 해시는 바꾸지 않은 채 이번 승인된 변경의 before/after 원장만 추가했다.','',
       '## 무결성 결과','', '```json',json.dumps(result,ensure_ascii=False,indent=2),'```','',
       '## 실제 테스트와 스키마 실행','']
    for run in runs:lines+=['`'+' '.join(run['command'])+'` — 종료코드 '+str(run['returncode']),'','```text',run['stdout']+run['stderr'],'```','']
    lines+=['기존 README.txt 줄바꿈 해시와 팀원 코드 통합 보존 해시의 실패 2건은 원래 기대 해시를 그대로 유지한 결과다. 이 둘을 통과시키기 위해 원본 데이터나 역사적 해시를 수정하지 않았다.','',
            '## 변경 파일','', '기존 파일의 승인 변경:','']+['- `'+name+'`' for name in sorted(changes)]
    lines+=['','신규 파일(백업은 이번 교체 전 필요한 파일에 한정):','']+['- `'+name+'`' for name in new_files]
    lines+=['','## 최종 Git 상태','', '이전 미커밋 작업이 포함된 누적 diff이며, 이번에 다른 팀원 변경을 덮어쓰지 않았다.','', '```text',stat,status,'```']
    outputs[1].write_text('\n'.join(lines)+'\n',encoding='utf-8')
    print(json.dumps(dict(validation=result,returncodes=[r['returncode'] for r in runs]),ensure_ascii=False))

if __name__=='__main__':main()
