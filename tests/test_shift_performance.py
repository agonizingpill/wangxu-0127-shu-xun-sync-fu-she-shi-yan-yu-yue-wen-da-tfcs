"""性能验收：三站各 64 笔登记时，连查 100 次当班校准结果，至少 95 次 <= 8ms。"""
import time

from domain import shift
from tests.support import BusinessCase


class ShiftQueryPerformanceTests(BusinessCase):
    kind = "beams"

    def setUp(self):
        super().setUp()
        shift.seed_scenario(self.conn)

    def test_100_repeated_queries_at_least_95_within_8ms(self):
        report = shift.benchmark_queries(
            self.conn, shift.DEFAULT_SHIFT_ID, iterations=100, threshold_ms=8.0
        )
        self.assertEqual(report["iterations"], 100)
        self.assertEqual(report["threshold_ms"], 8.0)
        self.assertEqual(report["registration_count"], 192)
        self.assertEqual(report["station_count"], 3)
        self.assertGreaterEqual(report["passed_within_threshold"], 95)
        self.assertTrue(report["pass"], report)

    def test_each_individual_result_query_is_fast(self):
        # 单独再跑一轮原始计时，打印分位数便于验收输出。
        samples = []
        for _ in range(100):
            started = time.perf_counter_ns()
            shift.shift_result(self.conn, "S1")
            samples.append((time.perf_counter_ns() - started) / 1_000_000.0)
        samples.sort()
        within = sum(1 for value in samples if value <= 8.0)
        self.assertGreaterEqual(within, 95)
        self.assertLess(samples[94], 8.0)  # 第 95 快（0 基下标 94）仍在 8ms 内

    def test_benchmark_script_report_shape(self):
        report = shift.benchmark_queries(self.conn, "S1", iterations=20, threshold_ms=8.0)
        self.assertEqual(report["required_passed"], 19)
        self.assertTrue(report["pass"])
        for key in ("min_ms", "median_ms", "p95_ms", "p99_ms", "max_ms"):
            self.assertIn(key, report)
