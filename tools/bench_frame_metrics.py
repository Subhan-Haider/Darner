"""Time the offline CSV reader with synthetic data and validate each repetition."""
import argparse
import csv
import io
import statistics
import time
from pathlib import Path
import re

from frame_metrics import analyze


def fixture(count):
    source = Path(__file__).resolve().parents[1] / "crates/darner-gpu/src/bench.rs"
    columns = re.findall(r'^\s+(\w+)\s+"(\w+)"\s+\w+ [GD],', source.read_text(encoding="utf8"), re.M)
    buf = io.StringIO()
    writer = csv.DictWriter(buf, [name for _, name in columns])
    writer.writeheader()
    for n in range(1, count + 1):
        writer.writerow(dict(host_row=n, frame_ms=250 if n % 501 == 0 else 31 + n % 6,
                             rows_lost=0, sys_avail_phys_mb=700 if n % 60 == 0 else "",
                             vram_budget_mb=6820, vram_used_mb=5210, pipe_wait_ms=1,
                             shader_misses=0, shader_hits=100))
    return buf


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--frames", type=int, default=30000)
    args = parser.parse_args()
    if not 2 <= args.frames <= 300000:
        parser.error("frame count must be 2 to 300000")
    data = fixture(args.frames)
    samples = []
    for _ in range(6):
        data.seek(0)
        start = time.perf_counter()
        result = analyze(data)
        samples.append((time.perf_counter() - start) * 1000)
        if result["intervals"] != args.frames - 1 or len(result["over_100ms"]) != args.frames // 501:
            raise RuntimeError("unexpected interval count")
    print("Parser time in ms, excluding warm-up", [round(n, 1) for n in samples[1:]])
    print("Median ms", round(statistics.median(samples[1:]), 1))
