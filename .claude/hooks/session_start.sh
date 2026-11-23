#!/bin/bash
# Claude Code 클라우드 세션의 공시그널 최종 자료를 준비한다.
[ "$CLAUDE_CODE_REMOTE" = "true" ] || exit 0
cd "${CLAUDE_PROJECT_DIR:-.}" 2>/dev/null || exit 0

mkdir -p data
if ! timeout 300 python3 src/pipeline/fetch_final_data.py > data/.fetch_final.log 2>&1; then
  echo "공시그널 최종 자료 다운로드를 확인해 주세요. 로그는 data/.fetch_final.log에 있습니다."
fi
python3 src/pipeline/fetch_final_data.py --check
exit 0
