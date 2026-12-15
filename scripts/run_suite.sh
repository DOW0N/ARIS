#!/usr/bin/env bash
# ARIS 일괄 실행: TC 파일 여러 개를 차례로 돌리고, 실행 로그와 요약을 날짜별 폴더에 남긴다.
# 사용법: scripts/run_suite.sh TC1.xlsx testcases.yaml ...
# 종료 코드: 모두 통과 0 / 하나라도 실패 1 / 잘못된 사용 2  (CI·cron에서 그대로 판정용)
set -uo pipefail

ARIS_DIR="$(cd "$(dirname "$0")/.." && pwd)"
PYTHON="${PYTHON:-python3}"   # 윈도우 Git Bash면 PYTHON=python
# 윈도우 파이썬은 파이프 출력이 cp949라 한글 "결과:" 줄을 grep으로 못 찾는다 → UTF-8 고정
export PYTHONUTF8=1 PYTHONIOENCODING=utf-8
LOG_DIR="${ARIS_LOG_DIR:-$ARIS_DIR/logs}/$(date +%Y%m%d_%H%M%S)"

if [ $# -eq 0 ]; then
  echo "사용법: $0 <TC 파일(.xlsx/.yaml)> [...]" >&2
  exit 2
fi

mkdir -p "$LOG_DIR"
SUMMARY="$LOG_DIR/summary.txt"
{
  echo "ARIS 실행 요약 $(date '+%Y-%m-%d %H:%M:%S')"
  echo "환경: $(uname -sr) / $("$PYTHON" --version 2>&1)"
  echo "----------------------------------------"
} > "$SUMMARY"

fail=0
for tc in "$@"; do
  name="$(basename "$tc")"
  if [ ! -f "$tc" ]; then
    echo "[없음] $name" | tee -a "$SUMMARY"
    fail=1
    continue
  fi
  case "$tc" in
    *.xlsx) runner="excel_tc.py" ;;
    *.yaml|*.yml) runner="aris.py" ;;
    *) echo "[건너뜀] $name: 지원하지 않는 형식" | tee -a "$SUMMARY"; fail=1; continue ;;
  esac

  log="$LOG_DIR/${name%.*}.log"
  start=$(date +%s)
  echo "▶ $name 실행 중 (로그: $log)"
  "$PYTHON" "$ARIS_DIR/$runner" "$tc" 2>&1 | tee "$log"
  code=${PIPESTATUS[0]}
  secs=$(( $(date +%s) - start ))

  # 실행 엔진이 마지막에 찍는 "결과: n/m 통과" 줄을 요약으로 가져온다
  result=$(grep -E "^결과: " "$log" | tail -1 | tr -d '\r')  # 윈도우 줄바꿈(\r) 제거
  if [ "$code" -eq 0 ]; then status="통과"; else status="실패"; fail=1; fi
  printf '[%s] %s · %s · %d초\n' "$status" "$name" "${result:-결과 줄 없음}" "$secs" >> "$SUMMARY"
  # 실패한 파일은 에러 줄만 따로 모아 원인부터 보게 한다
  if [ "$code" -ne 0 ]; then
    # FAIL 줄과 그 아래 "  - 실패 사유" 줄, 파이썬 에러만 (PASS 줄의 TC 이름에 든 "오류"는 제외)
    grep -n -E "^FAIL|^ +- |Traceback|Error" "$log" | head -20 | tr -d '\r' | sed 's/^/    /' >> "$SUMMARY"
  fi
done

echo "----------------------------------------" >> "$SUMMARY"
echo
cat "$SUMMARY"
exit "$fail"
