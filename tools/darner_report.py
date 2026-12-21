"""Summarize Darner play logs without extracting archives or printing private paths."""
import argparse
import json
import re
import statistics
import zipfile
from pathlib import Path

LIMIT = 256 * 1024 * 1024  # total decompressed log bytes
MAX_LINE = 1024 * 1024
STAMP = re.compile(r"^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?Z)")
TIMING = re.compile(
    r"times between presents over (\d+) frames?: shortest [\d.]+ ms, median ([\d.]+), "
    r"95th percentile ([\d.]+), 99th ([\d.]+), longest ([\d.]+)"
)
WORK = re.compile(r"([\d.]+) fps, [\d.]+ ms/frame .*? (\d+) draws/frame; dropped per frame: (\d+) without")
MEMORY = re.compile(r"own in use (\d+) MB of a budget of (\d+) MB, .*?in use (\d+) MB")
THRESHOLDS = (33.3, 50, 100, 250, 500, 1000)


COUNTS = re.compile(r"present intervals above 33\.3/50/100/250/500/1000 ms: \[([0-9, ]+)\]")


def summarize(rows):
    """A window maximum exceeding a threshold proves at least one such frame."""
    fps = [r["fps"] for r in rows if "fps" in r]
    return {
        "windows": len(rows),
        "frames": sum(r["frames"] for r in rows),
        "median_window_fps": statistics.median(fps) if fps else None,
        "max_ms": max((r["max_ms"] for r in rows), default=None),
        "windows_above_ms": {str(n): sum(r["max_ms"] > n for r in rows) for n in THRESHOLDS},
    }


def parse(stream):
    rows = []
    events = []
    meta = {}
    current = stamp = None
    failed = False
    while raw := stream.readline(MAX_LINE + 1):
        if len(raw) > MAX_LINE:
            raise ValueError("oversized log line")
        line = raw.decode("utf-8", "replace")
        if m := STAMP.match(line):
            stamp = m[1]
            meta.setdefault("first_utc", stamp)
            meta["last_utc"] = stamp
        if m := re.search(r"shader heap: (\d+) MiB", line):
            meta["heap_mib"] = int(m[1])
        if line.startswith("launch "):
            meta["switches"] = dict(re.findall(r"\bDARNER_(D3D12_DRED|FILE_BUFFERED|NV_HEAP_OFFER)=([01])\b", line))
        if "device-removed data on (DARNER_D3D12_DRED)" in line:
            meta["dred_confirmed"] = True
        if "host GPU failure" in line or "host GPU device removed after" in line:
            if not failed:
                events.append({"utc": stamp, "event": "gpu_failure",
                               "codes": sorted(set(re.findall(r"0x[0-9a-fA-F]{8}\b", line))),
                               "no_breadcrumbs": "no breadcrumbs" in line})
                failed = True
        if m := TIMING.search(line):
            current = dict(zip(("median_ms", "p95_ms", "p99_ms", "max_ms"), map(float, m.groups()[1:])))
            current.update(utc=stamp, frames=int(m[1]))
            rows.append(current)
            if current["max_ms"] > 100:
                events.append({"utc": stamp, "event": "slow_window", "max_ms": current["max_ms"]})
        elif current is not None and (m := COUNTS.search(line)):
            counts = [int(x) for x in m[1].split(",")]
            if len(counts) != len(THRESHOLDS) or max(counts) > current["frames"] or counts != sorted(counts, reverse=True):
                raise ValueError("invalid interval counters")
            current["frames_above_ms"] = dict(zip(map(str, THRESHOLDS), counts))
        elif current is not None and (m := WORK.search(line)):
            current.update(fps=float(m[1]), draws=int(m[2]), missing_per_frame=int(m[3]))
            if busy := re.search(r"card about (\d+)% busy", line):
                current["gpu_busy_pct"] = int(busy[1])
        elif current is not None and (m := MEMORY.search(line)):
            current.update(vram_mb=int(m[1]), budget_mb=int(m[2]), shared_mb=int(m[3]))
            current = None
    if rows or events:
        return dict(meta, all_windows=summarize(rows),
                    over_2500_draws=summarize([r for r in rows if r.get("draws", 0) > 2500]),
                    timeline=events, windows=rows)


def report(path):
    sessions = []
    total = 0

    def add(size, opener):
        nonlocal total
        total += size
        if total > LIMIT:
            raise ValueError("combined log size exceeds 256 MiB")
        with opener() as stream:
            session = parse(stream)
            if session:
                sessions.append(session)

    if path.is_dir():
        for file in sorted(path.glob("*.log")):
            if file.is_file() and not file.is_symlink():
                add(file.stat().st_size, lambda: file.open("rb"))
    elif path.suffix.lower() == ".zip":
        with zipfile.ZipFile(path) as archive:
            for info in archive.infolist():
                if info.filename.lower().endswith(".log"):
                    add(info.file_size, lambda: archive.open(info))
    else:
        add(path.stat().st_size, lambda: path.open("rb"))
    if not sessions:
        raise ValueError("no recognized frame windows or GPU failures")
    return sorted(sessions, key=lambda s: s.get("first_utc", ""))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("input", type=Path, help="one .log, a folder of .log files, or a ZIP")
    cli.add_argument("--json", type=Path, help="create a new JSON report including each timing window")
    args = cli.parse_args()
    try:
        sessions = report(args.input)
        if args.json:
            with args.json.open("x", encoding="utf-8") as out:
                json.dump(sessions, out, indent=2, allow_nan=False)
        for session in sessions:
            print(session.get("first_utc", "?"), "heap MiB", session.get("heap_mib", "?"),
                  "max ms", session["all_windows"]["max_ms"], "windows >100 ms",
                  session["all_windows"]["windows_above_ms"]["100"],
                  "GPU failure", any(e["event"] == "gpu_failure" for e in session["timeline"]))
    except (OSError, RuntimeError, ValueError, zipfile.BadZipFile) as exc:
        cli.error(f"Cannot read logs or create new report ({type(exc).__name__})")
