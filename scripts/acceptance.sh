#!/usr/bin/env bash
# 交班校准场景一键验收：单元/契约测试 + 性能基准 + 端到端回放与校准单产物。
set -euo pipefail
cd "$(dirname "$0")/.."

echo "== 1/3 交班校准测试 =="
python3 -m pytest -q tests/test_shift_handover.py tests/test_shift_performance.py

echo "== 2/3 性能基准（100 次连查，至少 95 次 <= 8ms） =="
python3 scripts/shift_benchmark.py

echo "== 3/3 完整交班回放（产物写入 artifacts/） =="
python3 scripts/run_handover.py --out-dir artifacts

echo "ALL ACCEPTANCE CHECKS PASSED"
