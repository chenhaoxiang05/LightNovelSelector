import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from tools.benchmark_large_library import (
    PerformanceBudget,
    ScanMeasurement,
    current_working_set_bytes,
    evaluate_budget,
    main,
)


class PerformanceBudgetTests(unittest.TestCase):
    def test_budget_loads_valid_bounded_values(self) -> None:
        with TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "budget.json"
            path.write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "file_count": 10_000,
                        "max_cold_scan_seconds": 180,
                        "max_warm_scan_seconds": 60,
                        "max_warm_to_cold_ratio": 0.75,
                        "max_cancel_latency_seconds": 2,
                        "max_peak_working_set_mib": 768,
                        "min_warm_cache_reuse_ratio": 0.99,
                    }
                ),
                encoding="utf-8",
            )

            budget = PerformanceBudget.load(path)

        self.assertEqual(budget.file_count, 10_000)
        self.assertEqual(budget.max_warm_scan_seconds, 60)
        self.assertEqual(budget.min_warm_cache_reuse_ratio, 0.99)

    def test_budget_rejects_boolean_and_out_of_range_ratio(self) -> None:
        with TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "budget.json"
            base = {
                "schema_version": 1,
                "file_count": 10_000,
                "max_cold_scan_seconds": 180,
                "max_warm_scan_seconds": 60,
                "max_warm_to_cold_ratio": 0.75,
                "max_cancel_latency_seconds": 2,
                "max_peak_working_set_mib": 768,
                "min_warm_cache_reuse_ratio": 0.99,
            }
            path.write_text(
                json.dumps({**base, "file_count": True}),
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "正整数"):
                PerformanceBudget.load(path)

            path.write_text(
                json.dumps({**base, "min_warm_cache_reuse_ratio": 1.1}),
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "0 到 1"):
                PerformanceBudget.load(path)

            path.write_text(
                json.dumps({**base, "max_warm_to_cold_ratio": 1.1}),
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "0 到 1"):
                PerformanceBudget.load(path)

    def test_evaluator_covers_time_memory_cache_and_plan_counts(self) -> None:
        budget = PerformanceBudget(
            file_count=10_000,
            max_cold_scan_seconds=180,
            max_warm_scan_seconds=60,
            max_warm_to_cold_ratio=0.75,
            max_cancel_latency_seconds=2,
            max_peak_working_set_mib=768,
            min_warm_cache_reuse_ratio=0.99,
        )
        cold = ScanMeasurement(
            seconds=50,
            plan_count=10_000,
            peak_working_set_mib=300,
            working_set_growth_mib=200,
            cache_stats={"reused_files": 0},
        )
        warm = ScanMeasurement(
            seconds=8,
            plan_count=10_000,
            peak_working_set_mib=350,
            working_set_growth_mib=100,
            cache_stats={"reused_files": 10_000},
        )

        checks = evaluate_budget(
            budget,
            file_count=10_000,
            cancellation_seconds=0.01,
            cold=cold,
            warm=warm,
        )

        self.assertTrue(all(check.passed for check in checks))
        self.assertEqual(
            {check.metric for check in checks},
            {
                "file_count",
                "cold_scan_seconds",
                "warm_scan_seconds",
                "warm_to_cold_ratio",
                "cancel_latency_seconds",
                "peak_working_set_mib",
                "warm_cache_reuse_ratio",
                "cold_plan_count",
                "warm_plan_count",
            },
        )

    def test_evaluator_keeps_a_meaningful_warm_scan_speedup(self) -> None:
        budget = PerformanceBudget(
            file_count=10_000,
            max_cold_scan_seconds=180,
            max_warm_scan_seconds=60,
            max_warm_to_cold_ratio=0.9,
            max_cancel_latency_seconds=2,
            max_peak_working_set_mib=768,
            min_warm_cache_reuse_ratio=0.99,
        )
        cold = ScanMeasurement(20, 10_000, 100, 20, {"reused_files": 0})
        warm = ScanMeasurement(19, 10_000, 100, 10, {"reused_files": 10_000})

        checks = evaluate_budget(
            budget,
            file_count=10_000,
            cancellation_seconds=0.01,
            cold=cold,
            warm=warm,
        )

        ratio_check = next(check for check in checks if check.metric == "warm_to_cold_ratio")
        self.assertFalse(ratio_check.passed)
        assert ratio_check.value is not None
        self.assertAlmostEqual(ratio_check.value, 0.95)

    @unittest.skipUnless(sys.platform == "linux", "Linux process RSS")
    def test_linux_measures_positive_current_rss(self) -> None:
        rss = current_working_set_bytes()
        self.assertIsNotNone(rss)
        assert rss is not None
        self.assertGreater(rss, 0)

    def test_missing_one_scan_peak_cannot_pass_the_memory_budget(self) -> None:
        budget = PerformanceBudget(10, 10, 5, 0.9, 1, 100, 0.99)
        for cold_peak, warm_peak in [(40.0, None), (None, 50.0), (None, None)]:
            with self.subTest(cold=cold_peak, warm=warm_peak):
                checks = evaluate_budget(
                    budget,
                    file_count=10,
                    cancellation_seconds=0.01,
                    cold=ScanMeasurement(3, 10, cold_peak, None, {}),
                    warm=ScanMeasurement(1, 10, warm_peak, None, {"reused_files": 10}),
                )
                memory = next(check for check in checks if check.metric == "peak_working_set_mib")
                self.assertIsNone(memory.value)
                self.assertFalse(memory.passed)

    def test_missing_samples_reach_cli_json_and_ci_summary(self) -> None:
        with TemporaryDirectory() as directory:
            output = Path(directory) / "result.json"
            summary = Path(directory) / "summary.md"
            with (
                patch.object(sys, "argv", ["benchmark", "--files", "5", "--enforce", "--output", str(output)]),
                patch.dict("os.environ", {"GITHUB_STEP_SUMMARY": str(summary)}),
                patch("tools.benchmark_large_library._configure_console_utf8"),
                patch("tools.benchmark_large_library.current_working_set_bytes", return_value=None),
                patch("tools.benchmark_large_library.measure_cancellation", return_value=0.001),
            ):
                self.assertEqual(main(), 2)
            report = json.loads(output.read_text(encoding="utf-8"))
            self.assertIsNone(report["measurements"]["peak_working_set_mib"])
            self.assertIn("峰值工作集 | 未采集完整", summary.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
