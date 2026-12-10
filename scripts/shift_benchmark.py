#!/usr/bin/env python3
"""交班校准性能验收：三站各 64 笔登记时，连查 100 次当班校准结果。

验收线：至少 95 次耗时不超过 8 毫秒（任务叙述原文）。

用法：
    python3 scripts/shift_benchmark.py
    python3 scripts/shift_benchmark.py --database data/service.sqlite3
"""
import argparse
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from runtime import storage  # noqa: E402
from domain.seed import seed as seed_domain  # noqa: E402
from domain import shift  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", help="SQLite 路径；缺省使用临时库并自动播种")
    parser.add_argument("--shift", default=shift.DEFAULT_SHIFT_ID)
    parser.add_argument("--iterations", type=int, default=100)
    parser.add_argument("--threshold-ms", type=float, default=8.0)
    args = parser.parse_args()

    temporary = None
    if args.database:
        database = args.database
        with storage.transaction(database) as conn:
            seed_domain(conn)
            shift.seed_scenario(conn)
    else:
        temporary = tempfile.TemporaryDirectory(prefix="shift-bench-")
        database = str(Path(temporary.name) / "shift.sqlite3")
        with storage.transaction(database) as conn:
            seed_domain(conn)
            shift.seed_scenario(conn)

    conn = storage.connect(database)
    try:
        report = shift.benchmark_queries(
            conn, args.shift, args.iterations, args.threshold_ms
        )
    finally:
        conn.close()

    print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    if temporary is not None:
        temporary.cleanup()
    return 0 if report["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
