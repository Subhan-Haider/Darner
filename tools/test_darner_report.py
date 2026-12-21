"""Run with python -B -m unittest discover -s tools -p test_darner_report.py"""
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import darner_report as dr

DATA = """launch    DARNER_D3D12_DRED=1 DARNER_FILE_BUFFERED=1 DARNER_HOME=secret
nvidia    shader heap: 1024 MiB
2026-12-21T20:40:22Z INFO times between presents over 73 frames: shortest 5.4 ms, median 16.7, 95th percentile 19.8, 99th 28.1, longest 10258.6
host: 6.4 fps, 157.0 ms/frame (copies) 42 draws/frame; dropped per frame: 0 without a host pipeline; the card about 5% busy
card memory: own in use 5000 MB of a budget of 7000 MB, shared in use 400 MB
2026-12-21T20:40:27Z INFO times between presents over 150 frames: shortest 15.0 ms, median 30.0, 95th percentile 43.2, 99th 70.1, longest 100.0
host: 30.0 fps, 33.3 ms/frame (copies) 4200 draws/frame; dropped per frame: 0 without a host pipeline
2026-12-21T20:41:28Z ERROR host GPU device removed after 2 lists; no breadcrumbs (0x887A0005)
darner: host GPU failure: host GPU device removed after 2 lists; no breadcrumbs (0x887A0005)
"""


class ReportTests(unittest.TestCase):
    def test_folder_and_zip_match_without_extraction(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            log = base / "secret.log"
            log.write_text(DATA)
            archive = base / "test.zip"
            with zipfile.ZipFile(archive, "w") as z:
                z.writestr("dir/secret.log", DATA)
                z.writestr("ignored.ini", DATA)
            self.assertEqual(dr.report(log), dr.report(base))
            self.assertEqual(dr.report(log), dr.report(archive))
            self.assertFalse((base / "dir").exists())
            self.assertNotIn("secret", json.dumps(dr.report(archive)))
            with patch.object(dr, "LIMIT", 20), self.assertRaises(ValueError):
                dr.report(archive)

    def test_windows_and_failure(self):
        import io
        r = dr.parse(io.BytesIO(DATA.encode()))
        self.assertEqual(r["heap_mib"], 1024)
        self.assertEqual(r["switches"]["FILE_BUFFERED"], "1")
        self.assertEqual(r["all_windows"]["frames"], 223)
        self.assertEqual(r["over_2500_draws"]["median_window_fps"], 30)
        self.assertEqual(r["all_windows"]["windows_above_ms"]["100"], 1)
        self.assertEqual(r["windows"][0]["gpu_busy_pct"], 5)
        self.assertEqual(r["windows"][0]["budget_mb"], 7000)
        self.assertNotIn("budget_mb", r["windows"][1])
        self.assertEqual([e["event"] for e in r["timeline"]], ["slow_window", "gpu_failure"])
        self.assertEqual(r["timeline"][1]["codes"], ["0x887A0005"])

    def test_single_interval_and_exact_counters(self):
        import io
        line = DATA.splitlines()[2].replace("73 frames", "1 frame")
        counts = "present intervals above 33.3/50/100/250/500/1000 ms: [1, 1, 1, 1, 1, 1]"
        row = dr.parse(io.BytesIO((line + "\n" + counts).encode()))["windows"][0]
        self.assertEqual(row["frames_above_ms"]["1000"], 1)
        self.assertNotIn("frames_above_ms", dr.parse(io.BytesIO(DATA.encode()))["windows"][0])

    def test_unknown_or_oversized(self):
        with tempfile.TemporaryDirectory() as folder:
            log = Path(folder) / "sample.log"
            for content in (b"unrecognized", b"x" * (dr.MAX_LINE + 1)):
                log.write_bytes(content)
                with self.assertRaises(ValueError):
                    dr.report(log)
