# =====================================================================
#  DArt-B 공시 에이전트  (Colab 한 셀에 통째로 붙여넣고 실행)
# ---------------------------------------------------------------------
#  수집·파싱을 돌린 그 환경 그대로다. 설치할 것도, 내려받을 것도 없다.
#
#  처음 한 번만:
#   1) 아래 REPO 가 맞는지 확인 (기본값이면 그대로 두면 된다)
#   2) 셀 실행 -> 드라이브 마운트 창이 뜨면 허용
#
#  하는 일: 드라이브 마운트 -> 리포 받기 -> 데이터 점검 -> 에이전트 질문
# =====================================================================
REPO      = "https://github.com/GangMo03/DArt-B_Finance_Team.git"
BRANCH    = "main"
DATA_DIR  = "/content/drive/MyDrive/DArtB_공시데이터"   # 수집 스크립트가 쓴 위치
CHUNK_LIMIT = 20000      # 색인할 청크 수 (None이면 전부. 처음엔 줄여서 확인)

QUESTIONS = [
    "삼성전자 부채비율은 얼마야?",
    "공급계약 공시가 나오면 주가가 보통 어떻게 움직였어?",
    "LG에너지솔루션 지금 사도 될까?",
    "SK하이닉스 시설투자 공시 금액이 얼마야?",
    "삼성전자 CEO 이름이 뭐야?",
]

# ---------------------------------------------------------------------
import os
import subprocess
import sys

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

# ---- 에이전트 --------------------------------------------------------
from answer import answer          # noqa: E402
from retrieve import Index         # noqa: E402

print("\n색인을 만드는 중입니다. 청크가 많으면 1~2분 걸립니다...")
idx = Index.load(limit=CHUNK_LIMIT)
print(f"색인 완료: 청크 {len(idx.chunks):,}개\n")

car = os.path.join(DATA_DIR, "analysis", "car_table.csv")
car = car if os.path.exists(car) else None
if car is None:
    print("[안내] car_table.csv가 아직 없습니다. 이벤트 반응 질문은 사실조회로 넘어갑니다.\n")

for q in QUESTIONS:
    print("=" * 64)
    print(f"Q. {q}")
    r = answer(q, index=idx, car_path=car)
    print(f"[{r.kind}]")
    print(r)
    print()

# 직접 물어보려면:
#   r = answer("질문", index=idx, car_path=car); print(r)
