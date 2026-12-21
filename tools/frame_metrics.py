"""Analyze Darner benchmark CSVs offline. No sampling or extra frame-thread work."""
import argparse
import csv
from bisect import bisect_right
import json
import math
import statistics
from pathlib import Path

LIMITS = (33.3, 50, 100, 250, 500, 1000)
PEAKS = ("proc_private_mb", "proc_ws_mb", "vram_used_mb", "shared_used_mb")
MINIMA = ("sys_avail_phys_mb", "sys_commit_left_mb", "vram_budget_mb")
TIMERS = ("present_call_ms", "waited_card_ms", "prep_ms", "make_frame_ms", "copyback_ms",
          "pipe_wait_ms", "copytable_lock_wait_ms")
COUNTS = ("shader_hits", "shader_misses", "pipe_made", "pipe_loaded", "compile_put_off",
          "alloc_failed", "drop_not_made")
FIELDS = ("host_row", "frame_ms", "rows_lost", "elapsed_ms") + PEAKS + MINIMA + TIMERS + COUNTS


def projected(stream):
    """Skip dictionary entries for the other ~115 columns on every frame."""
    reader = csv.reader(stream)
    header = next(reader, [])
    if not {"host_row", "frame_ms", "rows_lost"} <= set(header) or len(set(header)) != len(header):
        raise ValueError("expected unique Darner CSV columns with host_row, frame_ms and rows_lost")
    columns = [(k, header.index(k)) for k in FIELDS if k in header]
    for cells in reader:
        if not cells:
            continue
        if len(cells) != len(header):
            raise ValueError(f"incomplete CSV record at line {reader.line_num}")
        yield {k: cells[i] for k, i in columns if cells[i]}


def measured(value):
    n = float(value)
    if not math.isfinite(n) or n < 0:
        raise ValueError("invalid measurement")
    return n


def analyze(stream):
    frames, extremes, stalls, totals = [], {}, [], {}
    lost = previous = gaps = 0
    last_memory = {}
    for row in projected(stream):
        index = int(row.get("host_row", "0"))
        if index <= previous:
            raise ValueError("host_row must increase within one session")
        gaps += index - previous - 1
        previous = index
        lost += int(row.get("rows_lost", "0"))
        if index == 1:  # time since recorder creation, not a present interval
            continue
        ms = float(row.get("frame_ms", "0"))
        if not math.isfinite(ms) or ms <= 0:
            raise ValueError(f"invalid interval in row {index}")
        frames.append(ms)
        for k in COUNTS:
            if k in row:
                totals[k] = totals.get(k, 0) + int(row[k])
        memory = {k: measured(row[k]) for k in PEAKS + MINIMA if row.get(k)}
        for k, v in memory.items():
            last_memory[k] = (index, v)
            extremes[k] = (max if k in PEAKS else min)(v, extremes.get(k, v))
        if ms > 100:
            timers = {k: measured(row[k]) for k in TIMERS if k in row}
            largest = max(timers, key=timers.get) if timers else None
            if largest and timers[largest] < ms / 2:
                largest = None
            stalls.append(dict(host_row=index, frame_ms=ms, elapsed_ms=row.get("elapsed_ms"),
                               timers_ms=timers, dominant_timer_candidate=largest, memory=memory,
                               prior_samples={k: dict(age_rows=index-i, mb=v) for k, (i, v) in
                                              last_memory.items() if i != index and index-i <= 120}))
    if not frames:
        raise ValueError("no complete frame intervals")
    frames.sort()
    n = len(frames)
    result = dict(counters=totals, intervals=n, rows_lost=lost, row_gaps=gaps, complete_sequence=not (lost or gaps),
                  mean_fps=1000 / statistics.fmean(frames), median_ms=statistics.median(frames),
                  max_ms=frames[-1], peaks={k: extremes.get(k) for k in PEAKS},
                  minima={k: extremes.get(k) for k in MINIMA}, over_100ms=stalls)
    for q in (95, 99, 99.9):
        result[f"p{q}_ms"] = frames[math.ceil(n * q / 100) - 1]
    for divisor in (100, 1000):
        tail = frames[-math.ceil(n / divisor):]
        result[f"low_{100/divisor:g}pct_fps"] = 1000 / statistics.fmean(tail) if n >= divisor else None
    result["frames_above_ms"] = {str(limit): n - bisect_right(frames, limit) for limit in LIMITS}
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
