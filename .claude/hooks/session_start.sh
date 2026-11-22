#!/bin/bash
# 이 스크립트가 답하는 질문: "클라우드 세션을 열면 수집 데이터가 자동으로 준비되나?"
#
# Claude Code 클라우드 세션(CLAUDE_CODE_REMOTE=true)에서만 동작한다. 로컬에서는 아무것도 하지 않는다
# (팀원 PC에 GB 단위 데이터를 몰래 받지 않기 위해).
#
#   session_start.sh          (동기) 작은 파일(small, 약 80MB)을 준비하고 데이터 상태를 출력 → Claude 컨텍스트로 들어감
#   session_start.sh large    (비동기) 큰 파일(sections·chunks·tables, 약 3.7GB)을 뒤에서 받음 → data/.fetch_large.log
#
# 환경 설정 스크립트(src/pipeline/cloud_setup.sh)를 붙여 두었다면 데이터가 /opt/dartb 에 캐시돼 있으므로
# 여기서는 링크만 걸고 드라이브와 크기만 대조한다(바뀐 파일만 다시 받음).
# 어떤 경우에도 exit 0 — 데이터 문제로 세션이 막히지 않게.

[ "$CLAUDE_CODE_REMOTE" = "true" ] || exit 0
cd "${CLAUDE_PROJECT_DIR:-.}" 2>/dev/null || exit 0

CACHE=/opt/dartb/DArtB_공시데이터
DATA=data/DArtB_공시데이터
mkdir -p data
if [ -d "$CACHE" ] && [ ! -e "$DATA" ]; then
  ln -s "$CACHE" "$DATA" 2>/dev/null
fi

# 이후 Bash 명령이 데이터 위치를 알게 한다 (src/analysis/paths.py의 DARTB_DATA 규약)
if [ -n "$CLAUDE_ENV_FILE" ]; then
  echo "export DARTB_DATA=\"$PWD/$DATA\"" >> "$CLAUDE_ENV_FILE"
fi

if [ "$1" = "large" ]; then
  python3 src/pipeline/fetch_data.py --from-set core --set full --quiet > data/.fetch_large.log 2>&1
  exit 0
fi

timeout 300 python3 src/pipeline/fetch_data.py --set small --quiet > data/.fetch_small.log 2>&1
rc=$?

echo "## DArtB 공시 데이터 (세션 시작 시 자동 준비)"
echo "- 위치: \`$DATA/\` (환경변수 DARTB_DATA로도 설정됨. 구글 드라이브 'DArtB 200' 폴더의 복사본(ADR-031), git 추적 안 함). 다시 받기·상태: \`python3 src/pipeline/fetch_data.py --check\`"
case $rc in
  0) echo "- small 세트(data_parsed 공시 메타·정정·검토 목록) 준비 완료." ;;
  2) echo "- ⚠ 드라이브가 파일 대신 로그인 페이지를 돌려줌 → 폴더 공유가 '링크가 있는 모든 사용자'인지 사용자에게 확인 요청. 로그: data/.fetch_small.log" ;;
  124) echo "- ⚠ small 세트 다운로드가 5분 안에 끝나지 않음. 로그: data/.fetch_small.log" ;;
  *) echo "- ⚠ 일부 파일을 받지 못함 (네트워크 허용 목록에 drive.usercontent.google.com 필요). 로그: data/.fetch_small.log" ;;
esac
echo "- observations.csv(160MB)는 백그라운드로 받는 중일 수 있음 — 쓰기 전에 \`--check\`, 진행은 data/.fetch_large.log. 본문 청크(parsed_200/)는 \`python3 src/pipeline/drive_zips.py --index && python3 src/pipeline/build_chunks_200.py --drive\`로 만든다(원문 ZIP 수만 개라 자동으로 받지 않음)."
echo "- 범위: 코스피 시총 상위 200 비금융(2026-10-30 기준), 공시 2022-01~2026-11, 에이전트 기준일 2026-10-30(ADR-031). 주가·지수·재무비율은 리포 research/datasets_200/에 있음. 옛 50개 기업 데이터는 fetch_data.py --legacy50."
echo
python3 src/pipeline/fetch_data.py --check 2>/dev/null | sed 's/^/    /'
exit 0
