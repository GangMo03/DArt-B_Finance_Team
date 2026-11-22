"""공시 겹침 분리 — 200개 기업 최종 공시, 한 번 실행하면 끝까지 자동으로 간다 (승문 개인 작업, 팀 사전등록 전)

입력(이미 준비됨)
  입력/공시목록_200.csv        팀 최종 공시 데이터셋 77,270건. 분석 대상 15,058건은 result (1).csv·DART_Final_Filing_Provenance.xlsx와
                               접수번호가 100% 일치한다. 나머지(제외 공시)는 겹침 통제에만 쓴다
  입력/본문필요_목록_200.csv    본문 값으로 방향(배당 증가/감소 등)을 정해야 하는 공시 9,388건
  market/                      200개 기업 주가(prices_krx — KRX 일치 확인) · KOSPI 지수 · 거래일 달력
  원문캐시/                     이미 받아 둔 본문 3,468건(50개 기업 실행분). 나머지는 1단계에서 받는다

단계
  0. 공시 목록 갱신  (--filings 줄 때만) 팀 최종 공시 데이터셋 변경 반영 (update_filings.py)
  1. 원문 수집       OpenDART API — 캐시에 없는 것만(약 6,100건, 약 1시간). 키는 .env에서 읽고 출력하지 않는다
  2. 방향 판정       본문 → 셀(유형 × 방향)                               (direction.py)
  3. 분리 + 검증     일별 AR 패널 회귀로 겹침 분리, V1~V5 검증             (겹침분리_v2.py, 유형 합치기 없음, 가짜 공시 1,000개)
  4. 추가 분석       A 표본 크기별 신뢰도 · B 민감도                       (추가분석.py)
  5. 보고서          결과/결과보고서_200기업.md + 분리된 주가반응 데이터셋   (report_200.py)
  6. 정리            공시별 유형 분류 데이터셋을 유형분류/로 복사

실행(Claude Code 입력창에, 맨 앞 ! 포함):
  python run_all.py <.env 경로>                                   # 지금 공시 목록 그대로 다시 실행
  python run_all.py <.env 경로> --filings <DART_Final_Filing_Provenance.xlsx>   # 팀 최종 공시가 바뀌었을 때
    → 0단계 update_filings.py가 새 공시 추가·선정 구분 변경·제외를 반영하고, 새 공시 본문만 1단계에서 받는다
    → 유형표에 없는 서식 등 문제가 있으면 0단계에서 멈춘다(조용히 빠지는 공시 없음)
  --skip-fetch : 원문캐시가 이미 다 있으면 1단계를 건너뛴다
진행 상황: 결과/자동실행_로그.txt   ·   중간에 멈추면 같은 명령을 다시 실행(받은 원문은 건너뜀)
"""
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
IN, OUT, CACHE = ROOT / "입력", ROOT / "결과", ROOT / "원문캐시"
TYPES = str(ROOT / "유형분류" / "공시유형표_v3_200.csv")
OUT.mkdir(exist_ok=True)
LOG = OUT / "자동실행_로그.txt"
import argparse
ap = argparse.ArgumentParser()
ap.add_argument("env", help="DART_API_KEY가 든 .env 경로(1단계 본문 수집용)")
ap.add_argument("--filings", help="팀 최종 공시 데이터셋 xlsx(DART_Final_Filing_Provenance.xlsx). 주면 0단계로 공시 목록을 먼저 갱신")
ap.add_argument("--skip-fetch", action="store_true", help="1단계(본문 수집)를 건너뛴다 — 원문캐시가 이미 다 있을 때")
A = ap.parse_args()
envp = A.env
PY = sys.executable


def log(msg):
    line = f"[{time.strftime('%m-%d %H:%M:%S')}] {msg}"
    print(line, flush=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def step(name, args, env=None):
    log(f"▶ {name} 시작")
    t0 = time.time()
    e = dict(os.environ, PYTHONIOENCODING="utf-8", **(env or {}))
    with open(OUT / f"단계로그_{name}.txt", "w", encoding="utf-8") as f:
        r = subprocess.run([PY, *args], cwd=HERE, stdout=f, stderr=subprocess.STDOUT, env=e)
    log(f"{'✔' if r.returncode == 0 else '✘'} {name} 끝 ({(time.time() - t0) / 60:.1f}분, 코드 {r.returncode}) — 자세히: 단계로그_{name}.txt")
    return r.returncode == 0


log("===== 200개 기업 겹침 분리 자동 실행 시작 =====")
if A.filings:
    if not step("0_공시목록갱신", ["update_filings.py", A.filings]):
        log("✘ 0단계에서 멈춤 — 단계로그_0_공시목록갱신.txt의 [멈춤] 메시지를 고친 뒤 같은 명령을 다시 실행")
        sys.exit(2)
need = str(IN / "본문필요_목록_200.csv")
if not A.skip_fetch:
    step("1_원문수집", ["fetch_api.py", need, str(CACHE), envp])
if not step("2_방향판정", ["direction.py", need, str(CACHE), str(OUT / "방향판정.csv")]):
    log("✘ 2단계 실패 — 단계로그_2_방향판정.txt 확인"); sys.exit(1)
env = {"NO_MERGE": "1", "PLACEBO_REPS": "8", "PLACEBO_CELLS": "125", "ANALYSIS_START": "2022-01-01"}
args = [TYPES, str(IN / "공시목록_200.csv"), str(OUT / "방향판정.csv"), str(ROOT / "market")]
if step("3_분리_검증", ["겹침분리_v2.py", *args, str(OUT)], env):
    step("4_추가분석", ["추가분석.py", *args, str(OUT / "추가분석")], env)
step("5_보고서", ["report_200.py", str(OUT)])
for src, dst in (("1_공시별_셀.csv", "공시별_유형분류_200기업.csv"), ("방향판정.csv", "본문_방향판정_200기업.csv")):
    if (OUT / src).exists():
        shutil.copy(OUT / src, ROOT / "유형분류" / dst)
log("6_정리: 유형분류/ 에 공시별 유형 분류 데이터셋 복사")
log("===== 자동 실행 끝 — 결과/결과보고서_200기업.md 를 열어 보세요 =====")
