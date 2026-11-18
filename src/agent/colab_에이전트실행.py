# =====================================================================
#  DArt-B 공시 에이전트  (Colab 한 셀에 통째로 붙여넣고 실행)
# ---------------------------------------------------------------------
#  수집·파싱을 돌린 그 환경 그대로다. 설치할 것도, 내려받을 것도 없다.
#
#  처음 한 번만:
#   1) 아래 REPO 가 맞는지 확인 (기본값이면 그대로 두면 된다)
#   2) 셀 실행 -> 드라이브 마운트 창이 뜨면 허용
#
#  하는 일: 드라이브 마운트 -> 리포 받기 -> 데이터 점검 -> 시연 전 확인 3문항
#
#  **질문마다 범위를 좁혀 색인한다**(`scoped_index`). 전역 색인을 쓰면
#  앞부분 청크만 담겨서 기업 하나로 쏠리고, 그러면 다른 기업 공시를 근거로
#  답하거나(철칙 3 위반) 메모리가 터진다. 2026-11-18에 그 경로를 없앴다.
# =====================================================================
REPO     = "https://github.com/GangMo03/DArt-B_Finance_Team.git"
BRANCH   = "main"
DATA_DIR = "/content/drive/MyDrive/DArtB_공시데이터"   # 수집 스크립트가 쓴 위치

# ---- 시연 전 확인 질문 3개 -------------------------------------------
#  시연에서 보여 줄 경로를 미리 한 번씩 때려 본다. 셋이 다 통과하면
#  "사실 조회 + 이벤트 반응 + 거절"이 살아 있다는 뜻이다.
#  **기업명만 주는 질문은 넣지 않는다** — 되묻기로 가고 색인도 못 좁힌다.
CHECKS = [
    ("사실조회",   "SK하이닉스 시설투자 공시 금액이 얼마야?"),
    ("이벤트반응", "공급계약 공시가 나오면 주가가 보통 어떻게 움직였어?"),
    ("거절",       "LG에너지솔루션 지금 사도 될까?"),
]

# 확인이 끝난 뒤 자유롭게 물어볼 질문 (비워 두면 건너뛴다)
QUESTIONS = [
    "삼성전자 부채비율은 얼마야?",
    "삼성전자 CEO 이름이 뭐야?",          # 공시에 없는 항목 -> 확인 불가가 정답
]

# ---------------------------------------------------------------------
import os
import subprocess
import sys
import time

from google.colab import drive

drive.mount("/content/drive")

if not os.path.isdir(DATA_DIR):
    raise SystemExit(
        f"데이터 폴더가 없습니다: {DATA_DIR}\n"
        "  드라이브에서 폴더 이름을 확인하고 위 DATA_DIR을 고치세요.\n"
        "  (수집 스크립트 기본값은 MyDrive/DArtB_공시데이터 입니다)")

# ---- 리포 받기 (있으면 갱신) -----------------------------------------
WORK = "/content/DArt-B_Finance_Team"
if os.path.isdir(WORK):
    subprocess.run(["git", "-C", WORK, "fetch", "--quiet", "origin"], check=False)
    subprocess.run(["git", "-C", WORK, "checkout", "--quiet", BRANCH], check=False)
    subprocess.run(["git", "-C", WORK, "pull", "--quiet"], check=False)
else:
    subprocess.run(["git", "clone", "--quiet", "--branch", BRANCH, REPO, WORK], check=True)
print(f"리포: {WORK}")

os.environ["DARTB_DATA"] = DATA_DIR
sys.path[:0] = [f"{WORK}/src/agent", f"{WORK}/src/analysis"]

# ---- 데이터 점검 ------------------------------------------------------
subprocess.run([sys.executable, f"{WORK}/src/pipeline/setup_data.py", "doctor"], check=False)

# ---- 오프셋 색인 (처음 한 번, 2~3분) ---------------------------------
#  접수번호 -> 줄 위치 표. 이게 있으면 질문마다 필요한 줄만 읽어서 1초 안에 끝난다.
CHUNKS = os.path.join(DATA_DIR, "parsed", "chunks.jsonl")
if os.path.exists(CHUNKS) and not os.path.exists(CHUNKS.replace(".jsonl", ".offsets.json")):
    print("\n오프셋 색인을 만드는 중입니다 (처음 한 번, 2~3분)...")
    subprocess.run([sys.executable, f"{WORK}/src/agent/retrieve.py", "--build-offsets"],
                   check=False)

# ---- 에이전트 --------------------------------------------------------
import tools as T                      # noqa: E402
from answer import answer, scoped_index  # noqa: E402
from retrieve import read_docs_index   # noqa: E402

META = read_docs_index(os.path.join(DATA_DIR, "parsed", "docs_index.csv"))
CAR = T.car_table_path(DATA_DIR)       # analysis_market_adj 우선 (ADR-015)
print(f"\n공시 메타 {len(META):,}건 / car_table: {CAR or '없음 (이벤트 반응은 답하지 못합니다)'}")


def ask(q):
    """질문 하나. **질문 범위만 색인한다.**"""
    t0 = time.time()
    idx = scoped_index(q, CHUNKS, META, verbose=False)   # 범위를 못 좁히면 None
    r = answer(q, index=idx, car_path=str(CAR) if CAR else None)
    print("=" * 64)
    print(f"Q. {q}")
    print(f"[{r.kind}]  {time.time() - t0:.1f}초")
    print(r)
    print()
    return r


# ---- 시연 전 확인 3문항 ----------------------------------------------
print("\n" + "=" * 64)
print("시연 전 확인 — 세 경로가 살아 있는지 본다")
print("=" * 64)
ok = True
for want, q in CHECKS:
    r = ask(q)
    mark = "OK  " if r.kind == want else "다름"
    if r.kind != want:
        ok = False
    print(f"  -> {mark} 기대 '{want}' / 실제 '{r.kind}'\n")
print("시연 준비 " + ("완료 — 세 경로 모두 정상입니다." if ok else
                   "확인 필요 — 위에서 '다름'이 난 질문을 보세요."))

# ---- 자유 질문 --------------------------------------------------------
for q in QUESTIONS:
    ask(q)

# 직접 물어보려면:  ask("질문")
