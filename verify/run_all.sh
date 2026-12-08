#!/usr/bin/env bash
# 一键复现「合同工作台渐进统计」全部取证：
#   1) 启动后端 FastAPI（:8000，若未运行）
#   2) 启动前端 Vite dev（:5173，若未运行）
#   3) 甲/乙签收顺序矩阵（纯标准库 Python，37 项断言）
#   4) Playwright 真实浏览器慢末页时序 + 页面读数 + 签收/导出（26 项断言）
# 产物：reports/sign_matrix.{md,json}、reports/ui_proof.{md,json}、截图与 CSV。
set -euo pipefail

ROOT="/workspace"
VERIFY="$ROOT/verify"
export WORKBENCH_BASE="${WORKBENCH_BASE:-http://127.0.0.1:8000}"
export WORKBENCH_API="${WORKBENCH_API:-http://127.0.0.1:8000}"
export WORKBENCH_WEB="${WORKBENCH_WEB:-http://127.0.0.1:5173}"

wait_http() { # url timeout_seconds
  local url="$1" timeout="${2:-60}" i
  for ((i=0; i<timeout*2; i++)); do
    curl -sf -m 2 "$url" >/dev/null 2>&1 && return 0
    sleep 0.5
  done
  echo "等待服务就绪超时：$url" >&2
  return 1
}

if ! curl -sf -m 3 "$WORKBENCH_BASE/api/health" >/dev/null 2>&1; then
  echo "[run_all] 启动后端 ..."
  mkdir -p "$ROOT/backend/runtime"
  (
    cd "$ROOT/backend"
    WORKBENCH_DB="$ROOT/backend/runtime/workbench.sqlite3" \
      nohup .venv/bin/uvicorn app.main:app --app-dir "$ROOT/backend" \
        --host 127.0.0.1 --port 8000 > "$VERIFY/backend.log" 2>&1 &
  )
  wait_http "$WORKBENCH_BASE/api/health" 60
fi

if ! curl -sf -m 3 "$WORKBENCH_WEB/contract" >/dev/null 2>&1; then
  echo "[run_all] 启动前端 Vite ..."
  (
    cd "$ROOT/frontend"
    nohup npm run dev > "$VERIFY/frontend.log" 2>&1 &
  )
  wait_http "$WORKBENCH_WEB/" 60
fi

echo "[run_all] 运行甲/乙签收矩阵 ..."
cd "$VERIFY"
python3 run_sign_matrix.py

echo "[run_all] 运行 Playwright 真实页面取证 ..."
node run_proof_ui.mjs

echo "[run_all] 完成。证据见 $VERIFY/reports/"
