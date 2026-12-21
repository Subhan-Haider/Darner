import unittest
from darner_dashboard import dashboard, signals, chart


class DashboardTests(unittest.TestCase):
    def test_growth_and_pressure(self):
        samples = [{"utc": f"2026-12-21T00:{i:02d}:00Z", "private_mb": str(i*100),
                    "pressure": "high", "cpu_pct": "96"} for i in range(12)]
        self.assertEqual(len(signals(samples)), 3)
        self.assertEqual(len(signals(samples[:2])), 1)
        for row in samples:
            row["private_mb"] = "1024"
        self.assertEqual(len(signals(samples)), 2)

    def test_escapes_and_marks_gaps(self):
        stats = dict(windows=0, windows_above_ms={"100": 0}, max_ms=None)
        session = dict(first_utc="<script>", windows=[], all_windows=stats,
                       timeline=[dict(event="gpu_failure", codes=["<bad>"])])
        page = dashboard([session], before=dict(complete_sequence=False))
        self.assertIn("Incomplete capture", page)
        self.assertIn("&lt;script&gt;", page)
        self.assertNotIn("<bad>", page)
        self.assertEqual(chart([{}], "x", "X"), "")
        with self.assertRaises(ValueError):
            chart([{"x": "nan"}], "x", "X")
