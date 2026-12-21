import io
import unittest
from frame_metrics import analyze


class Metrics(unittest.TestCase):
    header = "host_row,frame_ms,rows_lost,proc_ws_mb,sys_commit_left_mb,waited_card_ms\n"

    def test_startup_excluded_and_tails(self):
        data = self.header + "1,5000,0,0,0,0\n"
        data += "".join(f"{i},10,0,30,100,0\n" for i in range(2, 1001))
        r = analyze(io.StringIO(data + "1001,1010,0,50,20,800\n"))
        self.assertEqual(r["intervals"], 1000)
        self.assertEqual(r["p99.9_ms"], 10)
        self.assertAlmostEqual(r["low_1pct_fps"], 1000 / 110)
        self.assertAlmostEqual(r["low_0.1pct_fps"], 1000 / 1010)
        self.assertEqual(r["minima"]["sys_commit_left_mb"], 20)
        self.assertEqual(r["peaks"]["proc_ws_mb"], 50)
        self.assertEqual(r["over_100ms"][0]["timers_ms"], {"waited_card_ms": 800})

    def test_strict_threshold_and_gap(self):
        r = analyze(io.StringIO(self.header + "1,1,0,,,\n3,100,1,,,\n"))
        self.assertFalse(r["complete_sequence"])
        self.assertEqual(r["frames_above_ms"]["100"], 0)
        self.assertIsNone(r["low_1pct_fps"])

    def test_sparse_memory_and_wait_attribution(self):
        data = self.header.rstrip() + ",shader_misses\n1,0,0,,,,0\n2,20,0,34,200,1,1\n3,250,0,,,200,2\n4,300,0,,,1,0"
        result = analyze(io.StringIO(data))
        self.assertEqual(result["counters"]["shader_misses"], 3)
        a, b = result["over_100ms"]
        self.assertEqual(a["dominant_timer_candidate"], "waited_card_ms")
        self.assertIsNone(b["dominant_timer_candidate"])
        self.assertEqual(b["prior_samples"]["proc_ws_mb"], {"age_rows": 2, "mb": 34})

    def test_reject_malformed(self):
        for data in ["", "2,nan,0,,,", "2,1,0", "2,1,0,,,\n2,1,0,,,"]:
            with self.assertRaises(ValueError):
                analyze(io.StringIO(self.header + data))
