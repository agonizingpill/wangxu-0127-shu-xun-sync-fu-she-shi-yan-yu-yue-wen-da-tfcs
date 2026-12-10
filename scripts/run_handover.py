#!/usr/bin/env python3
"""完整回放交班校准场景，并把校准单写到输出目录（默认 ./artifacts）。

用法：
    python3 scripts/run_handover.py --out-dir /workspace
    python3 scripts/run_handover.py --database data/service.sqlite3 --out-dir artifacts
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from domain import handover  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", help="复用已有 SQLite；缺省使用临时库")
    parser.add_argument("--out-dir", default="artifacts")
    args = parser.parse_args()

    report = handover.run(args.database, args.out_dir)
    # 校准单正文已写入文件；这里打印精简结论与验收位，完整报告可用 --json。
    summary = {
        "artifacts": report["artifacts"],
        "conclusion": report["conclusion"],
        "order_ref": report["order"]["order_ref"],
        "kind": report["order"]["kind"],
        "retry_same_key_returns_original": report["retry_same_key_returns_original"],
        "proposal_checks": report["proposal_checks"],
        "next_shift_empty_order": report["next_shift_empty_order"],
        "benchmark_pass": report["benchmark"]["pass"],
        "benchmark": report["benchmark"],
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if report["benchmark"]["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
