"""Analyze Darner benchmark CSVs offline. No sampling or extra frame-thread work."""
import argparse
import csv
import json
import math
import statistics
from pathlib import Path

LIMITS = (33.3, 50, 100, 250, 500, 1000)
PEAKS = ("proc_private_mb", "proc_ws_mb", "vram_used_mb", "shared_used_mb")
MINIMA = ("sys_avail_phys_mb", "sys_commit_left_mb", "vram_budget_mb")
TIMERS = ("present_call_ms", "waited_card_ms", "prep_ms", "make_frame_ms", "copyback_ms")


def analyze(stream):
    reader = csv.DictReader(stream)
    if not {"host_row", "frame_ms", "rows_lost"} <= set(reader.fieldnames or ()):
        raise ValueError("expected Darner per-frame CSV with host_row, frame_ms and rows_lost")
    frames, extremes, stalls = [], {}, []
    lost = previous = gaps = 0
    for row in reader:
        if None in row or None in row.values():
            raise ValueError(f"incomplete CSV record at line {reader.line_num}")
        index = int(row["host_row"])
        if index <= previous:
            raise ValueError("host_row must increase within one session")
        gaps += index - previous - 1
        previous = index
        lost += int(row["rows_lost"] or 0)
        if index == 1:  # time since recorder creation, not a present interval
            continue
        ms = float(row["frame_ms"])
        if not math.isfinite(ms) or ms <= 0:
            raise ValueError(f"invalid interval in row {index}")
        frames.append(ms)
        memory = {k: float(row[k]) for k in PEAKS + MINIMA if row.get(k)}
        for k, v in memory.items():
            extremes[k] = (max if k in PEAKS else min)(v, extremes.get(k, v))
        if ms > 100:
            timers = {k: float(row[k]) for k in TIMERS if row.get(k) and float(row[k]) > 0}
            stalls.append(dict(host_row=index, frame_ms=ms, elapsed_ms=row.get("elapsed_ms"),
                               timers_ms=timers, memory=memory))
    if not frames:
        raise ValueError("no complete frame intervals")
    frames.sort()
    n = len(frames)
    result = dict(intervals=n, rows_lost=lost, row_gaps=gaps, complete_sequence=not (lost or gaps),
                  mean_fps=1000 / statistics.fmean(frames), median_ms=statistics.median(frames),
                  max_ms=frames[-1], peaks={k: extremes.get(k) for k in PEAKS},
                  minima={k: extremes.get(k) for k in MINIMA}, over_100ms=stalls)
    for q in (95, 99, 99.9):
        result[f"p{q}_ms"] = frames[math.ceil(n * q / 100) - 1]
    for divisor in (100, 1000):
        tail = frames[-math.ceil(n / divisor):]
        result[f"low_{100/divisor:g}pct_fps"] = 1000 / statistics.fmean(tail) if n >= divisor else None
    result["frames_above_ms"] = {str(limit): sum(x > limit for x in frames) for limit in LIMITS}
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    parser.add_argument("--json", type=Path, help="new report file")
    args = parser.parse_args()
    try:
        with args.csv.open(encoding="utf-8-sig", newline="") as stream:
            result = analyze(stream)
        output = json.dumps(result, indent=2, allow_nan=False)
        if args.json:
            with args.json.open("x", encoding="utf-8") as out:
                out.write(output + "\n")
        else:
            print(output)
    except (ValueError, OSError, csv.Error) as exc:
        parser.error(str(exc))
