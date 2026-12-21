"""Build an offline HTML dashboard from darner_report and optional frame_metrics JSON."""
import argparse
import csv
import json
import math
from html import escape
from pathlib import Path

HEAD = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Darner • Frame analysis</title>
<style>
*{box-sizing:border-box}body{margin:auto;padding:4vw;max-width:1250px;background:#f1f5f7;
font:16px/1.55 system-ui,sans-serif;color:#152d40;font-variant-numeric:tabular-nums}
header{background:#102739;color:white;padding:clamp(20px,4vw,50px);border-radius:20px}
h1{font-size:clamp(28px,5vw,54px);line-height:1.1;letter-spacing:-.045em;margin:12px 0}
header b{font-size:13px;letter-spacing:.16em;color:#7ae8cc}
h2{letter-spacing:-.03em;margin:32px 0 10px}p,small{color:#4c6273}
section,details{padding:20px;margin:14px 0;background:white;border:1px solid #dae5ec;border-radius:16px}
summary{cursor:pointer;font-weight:700;overflow-wrap:anywhere}.scroll{overflow:auto}
table{border-collapse:collapse;width:100%;white-space:nowrap}
td,th{padding:10px;text-align:right;border-bottom:1px solid #e1e9ed}
th{font-size:13px;color:#476075}td:first-child,th:first-child{text-align:left}
tr:hover{background:#eef8f7}.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px}
.cards section{margin-bottom:0}.cards strong{display:block;font-size:30px;letter-spacing:-.04em}
svg{width:100%;display:block;background:#f5f9fa;border-radius:8px}figure{margin:18px 0}
figcaption{display:flex;justify-content:space-between;gap:10px;margin-bottom:5px}
.alert{color:#97331e;background:#fff2e8;padding:10px;border-radius:8px}
@media print{details,section{break-inside:avoid}.scroll{overflow:visible}td,th{font-size:9px;padding:3px}}
</style><body>"""


def label(value):
    return escape(str(value)) if value is not None else "—"


def number(value):
    if value in (None, "", "—", "N/A"):
        return None
    n = float(value)
    if not math.isfinite(n):
        raise ValueError("Non-finite measurement")
    return n


def fmt(value):
    n = number(value)
    return "—" if n is None else f"{n:,.2f}".rstrip("0").rstrip(".")


def table(head, rows):
    def row(cells, tag):
        return "<tr>" + "".join(f"<{tag}>{label(v)}</{tag}>" for v in cells) + "</tr>"
    return ('<div class="scroll"><table><thead>' + row(head, "th") + "</thead><tbody>"
            + "".join(row(r, "td") for r in rows) + "</tbody></table></div>")


def chart(rows, key, title, color="#087e75"):
    vals = [number(r.get(key)) for r in rows]
    valid = [v for v in vals if v is not None]
    if not valid:
        return ""
    peak = max(valid)
    # One maximum per horizontal bucket keeps isolated spikes visible.
    bars = {}
    for i, v in enumerate(vals):
        if v is not None:
            x = i * 800 // len(vals)
            bars[x] = max(bars.get(x, 0), v)
    width = max(1, 800 / len(vals))
    path = "".join(f"M{x+width/2:.2f} 90V{90-86*v/max(peak,0.001):.2f}" for x, v in bars.items())
    return (f"<figure><figcaption><b>{label(title)}</b><small>Peak {fmt(peak)}</small></figcaption>"
            f'<svg viewBox="0 0 800 92" role="img" aria-label="{label(title)}">'
            f'<path stroke="{color}" stroke-width="{width:.2f}" d="{path}"/></svg></figure>')


def session(s, index, latest):
    rows = s["windows"]
    events = [e for e in s["timeline"] if e["event"] == "gpu_failure"]
    out = [f'<details{" open" if latest else ""}><summary>Session {index} · {label(s.get("first_utc"))}'
           f' · {len(rows)} windows · {len(events)} GPU failure records</summary>',
           f'<p>Shader heap {fmt(s.get("heap_mib"))} MiB · DRED '
           + ("confirmed" if s.get("dred_confirmed") else "unconfirmed") + "</p>"]
    for e in events:
        out.append(f'<p class="alert">GPU failure · {label(e.get("utc"))} · '
                   + label(", ".join(e.get("codes", [])) or "code unavailable") + "</p>")
    if rows:
        out += [table(["Scope", "Windows", "Median window FPS", "Peak ms", "Windows >100 ms"],
                      [(name, r["windows"], fmt(r["median_window_fps"]), fmt(r["max_ms"]),
                        r["windows_above_ms"]["100"])
                       for name, r in (("All", s["all_windows"]), (">2,500 draws/frame", s["over_2500_draws"]))]),
                chart(rows, "max_ms", "Longest interval per window · ms", "#c25432"),
                chart(rows, "gpu_busy_pct", "GPU activity · %"),
                "<h3>Five slowest windows</h3>",
                table(["Window end UTC", "FPS", "P99 ms", "Max ms", "GPU %", "VRAM MB", "Budget MB"],
                      [[r.get("utc")] + [fmt(r.get(k)) for k in
                       ("fps", "p99_ms", "max_ms", "gpu_busy_pct", "vram_mb", "budget_mb")]
                       for r in sorted(rows, key=lambda r: r["max_ms"], reverse=True)[:5]])]
    return "".join(out) + "</details>"


def signals(samples):
    """Flag measurements for investigation without inferring an unobserved cause."""
    from datetime import datetime
    readings = [s for s in samples if s.get("private_mb") and s.get("utc")]
    notes = []
    high = sum(s.get("pressure") == "high" for s in samples)
    if high:
        notes.append(f"High memory pressure in {high} of {len(samples)} system samples.")
    if len(readings) >= 10:
        seconds = (datetime.fromisoformat(readings[-1]["utc"].replace("Z", "+00:00")) -
                   datetime.fromisoformat(readings[0]["utc"].replace("Z", "+00:00"))).total_seconds()
        if seconds >= 300:
            from statistics import median
            thirds = [median(number(r["private_mb"]) for r in readings[i*len(readings)//3:(i+1)*len(readings)//3])
                      for i in range(3)]
            if thirds[0] < thirds[1] < thirds[2] and thirds[-1]-thirds[0] >= 512:
                notes.append("Private memory rose across three sample groups by at least 512 MiB. "
                             "Check repeat workloads for retained allocations. Growth alone cannot establish a leak.")
    for key, name in (("gpu_pct", "GPU"), ("cpu_pct", "System CPU")):
        values = [number(s[key]) for s in samples if s.get(key)]
        if len(values) >= 3 and sum(v >= 95 for v in values) >= 0.8 * len(values):
            notes.append(f"{name} utilization reached 95% in at least 80% of available samples.")
    return notes


def dashboard(sessions, before=None, after=None, samples=None):
    if not isinstance(sessions, list) or not sessions:
        raise ValueError("Expected a nonempty session array")
    stats = [s["all_windows"] for s in sessions]
    cards = [("Sessions", len(stats)), ("Timing windows", sum(r["windows"] for r in stats)),
             ("Windows >100 ms", sum(r["windows_above_ms"]["100"] for r in stats)),
             ("Longest interval · ms", max((r["max_ms"] for r in stats if r["max_ms"] is not None), default=None))]
    out = [HEAD, "<header><b>DARNER &nbsp; / &nbsp; DIAGNOSTICS</b><h1>Frame delivery</h1>"
           "Offline report · All timestamps in UTC</header>", '<div class="cards">']
    out.extend(f"<section><small>{label(k)}</small><strong>{fmt(v)}</strong></section>" for k, v in cards)
    out.append("</div><p>A slow window contains at least one long frame. Window counts cannot tell us "
               "how many frames stalled. Charts follow sample order with independent zero-based scales "
               "and show bucket peaks. A dash marks missing data.</p>")
    runs = {k: v for k, v in (("Before", before), ("After", after)) if v is not None}
    if runs:
        out.append("<h2>Per-frame captures</h2><section>")
        if any(not r["complete_sequence"] for r in runs.values()):
            out.append('<p class="alert">Incomplete capture. Missing rows can bias the comparison.</p>')
        metrics = [("Intervals", "intervals"), ("Mean FPS", "mean_fps"), ("1% low FPS", "low_1pct_fps"),
                   ("0.1% low FPS", "low_0.1pct_fps"), ("Median ms", "median_ms"), ("P95 ms", "p95_ms"),
                   ("P99 ms", "p99_ms"), ("P99.9 ms", "p99.9_ms"), ("Longest ms", "max_ms")]
        out.append(table(["Measure", *runs], [[name] + [fmt(r.get(key)) for r in runs.values()]
                                              for name, key in metrics]))
        out.append("<p>Compare only matched workloads, durations, graphics settings and cache states.</p></section>")
    if samples:
        out.append(f'<h2>System samples</h2><section>{label(samples[0]["utc"])} — {label(samples[-1]["utc"])}')
        out.extend('<p class="alert">' + label(note) + '</p>' for note in signals(samples))
        out.append("<p>Host samples can overlap other workloads. GPU memory here covers all processes. "
                   "CPU temperature is unavailable without a sensor provider.</p>")
        out.append(chart(samples, "available_mb", "Available RAM · MB"))
        out.append(chart(samples, "commit_pct", "System commit · %", "#545abb"))
        rows = []
        for k, title in (("available_mb", "Available RAM · MB"), ("commit_pct", "Commit · %"),
                         ("private_mb", "Private · MB"), ("working_set_mb", "Working set · MB"),
                         ("cpu_pct", "CPU · %"), ("process_cpu_pct", "Process CPU · %"),
                         ("pages_input_sec", "Pages read/s"), ("disk_read_mb_s", "Disk reads · MB/s"),
                         ("gpu_pct", "GPU · %"), ("vram_mb", "VRAM · MB"),
                         ("gpu_temp_c", "GPU · °C"), ("cpu_temp_c", "CPU · °C")):
            values = [v for sample in samples if (v := number(sample.get(k))) is not None]
            if values:
                rows.append((title, fmt(min(values)), fmt(max(values))))
        out.append(table(["Measure", "Minimum", "Maximum"], rows) + "</section>")
    out.append("<h2>Session evidence</h2><p>Most recent first. A missing failure record does not prove a clean exit.</p>")
    out.extend(session(s, i, i == len(sessions)) for i, s in reversed(list(enumerate(sessions, 1))))
    return "".join(out) + "</body></html>"


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("sessions", type=Path)
    cli.add_argument("output", type=Path)
    for arg in ("before", "after", "samples"):
        cli.add_argument("--" + arg, type=Path)
    args = cli.parse_args()
    try:
        def read(path):
            return json.loads(path.read_text(encoding="utf-8-sig")) if path else None
        samples = []
        if args.samples:
            with args.samples.open(encoding="utf-8-sig", newline="") as stream:
                samples = list(csv.DictReader(stream))
        html = dashboard(read(args.sessions), read(args.before), read(args.after), samples)
        with args.output.open("x", encoding="utf-8") as stream:
            stream.write(html)
    except (ValueError, KeyError, TypeError, OSError, csv.Error, OverflowError, AttributeError) as exc:
        cli.error(str(exc))
