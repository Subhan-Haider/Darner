# Frame delivery investigation

Branch `sh/frame-diagnostics` started at `5c49c30c9c9efb297220fe59f58930043e849373`. The installed executable identified itself as a local build based on `04007a3d6060`. These are different baselines. The new executable was built separately and the installed one stayed in place. No shader cache changes, device policy changes, new dependencies or new environment variables.

## Findings

This machine has an i5-14400F, RTX 4060 with 8 GB, 16 GB system RAM and NVMe storage. The requested archive was unavailable. The combined offline report covers 11 distinct local sessions from two snapshots of rotating logs. It keeps the latest snapshot for each starting timestamp. A session without an error record may have been in progress.

| Dec 21 UTC | Recorded evidence | Interpretation |
|---|---|---|
| 19:22:42, 19:25:33, 19:27:33, 19:29:45, 20:41:28 | Five GPU removals with 512 MiB heap, 0x887A0005, no DRED breadcrumbs | No faulting command can be identified. |
| 20:40:22 | Window with a 10,258.6 ms interval, 42 draws/frame and 5% GPU activity | A long transition. The logs do not identify the blocking thread. |
| 20:44 session | 1024 MiB heap, 146 busy windows, median window rate 26.45 FPS. 22 windows above 100 ms, worst 921.5 ms. | Zero reported missing-pipeline drops in these windows cannot rule out waits. |
| 21:42 session through capture | 1024 MiB heap, 173 busy windows, median window rate 27.4 FPS. 13 windows above 100 ms, worst 1,375.5 ms at 21:43:20. | That window reported 52% GPU activity and 4,420 MB of a 7,188 MB local budget. Sustained GPU saturation alone cannot explain all stalls. |

Busy here means over 2,500 draws per frame, a heuristic. These are overlapping real-world conditions with different workloads, settings and diagnostics. Neither the heap change nor the code on this branch has a measured causal FPS result. A window maximum counts one affected window even if multiple frames stalled. Window percentiles cannot recover whole-run lows.

### Measured memory pressure

| Same running process | Samples | Median available MiB | Median system commit | Median private MiB | Median resident MiB | Median total CPU |
|---|---:|---:|---:|---:|---:|---:|
| During workspace checks, 21:55:55–21:56:47 | 18 | 1,943 | 92.62% | 16,901 | 3,130 | 87.67% |
| After checks, 22:00:11–22:00:24 | 14 | 3,058 | 85.47% | 16,906 | 3,973 | 42.61% |

During the first sample available RAM briefly reached 85 MiB. The check itself competed with the workload, so keep builds separate from captures. Private bytes and residency are distinct. The short samples cannot diagnose a leak. Pages Input/sec measures pages read to satisfy hard faults across the system, not a count attributed to this process. No CPU temperature sensor was available. No simultaneous event trace linked the earlier pauses to storage or paging.

## What changed

- `f676805` preserves a single interval even when no adjacent difference exists. Five-second reports reuse a scratch vector and count intervals strictly above 33.3, 50, 100, 250, 500 and 1,000 ms. The old isolated-interval harness failed before the change. No extra allocation per presented frame.
- `950a470` samples system-wide commit with K32GetPerformanceInfo and converts pages to bytes. A simulated process cap reproduced the previous underreporting. Process safety guards remain unchanged.
- `34bd11d` avoids selecting and sorting the small panel's slowest samples when its detail row is hidden. At 1,800 samples this skips one 7,200-byte vector per refresh. The rolling history stays available.
- `ba7b0a8` logs one observed successful NGX evaluation in a diagnostics build. Library loading alone is insufficient. No claim about image quality, every frame or Reflex latency.
- `af1c5e6` adds rolling average FPS and the number of intervals above 100 ms to expanded panels. The window is the existing trailing minute, shorter on startup. This is a count of long intervals, not distinct incidents.
- `14bbc4d`, `d37251b` and `854eecc` add log and CSV analysis, a bounded worker experiment, host sampling and the offline dashboard. `110a982` corrects a test-only shell lookup after a zero-byte executable shadowed PowerShell.

## Collect and analyze measurements

Use Python 3.11+ with the standard library and Windows PowerShell. Use new output filenames for each run. The sampler and reports refuse to overwrite existing files.

```powershell
New-Item -Type Directory -Path .\capture
& "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -File .\tools\darner_sample.ps1 -Samples 60 -OutputFile .\capture\host.csv
python -B tools/darner_report.py "$env:LOCALAPPDATA\darner\logs" --json capture/sessions.json
python -B tools/darner_dashboard.py capture/sessions.json capture/report.html --samples capture/host.csv
```

A single log or a ZIP can replace the log folder. ZIP entries are read in memory without extraction, capped at 256 MiB combined log bytes. Use local, trusted inputs. The dashboard embeds no remote code. It shows charts in sample order, with UTC timestamps in the tables. GPU device-wide memory and per-process DXGI budget data have different scopes.

For an authorized benchmark, set `$env:DARNER_BENCH_CSV = "$PWD\capture\before.csv"` in the launching shell before the baseline run. Repeat with a new filename for the candidate. Remove the override with `Remove-Item Env:DARNER_BENCH_CSV` afterward. For diagnostics use a build made with `cargo build --locked --release -p darner --features diagnostics`. Confirm which executable wrote each log. The launcher may override environment values.

```powershell
python -B tools/frame_metrics.py capture/before.csv --json capture/before.json
python -B tools/frame_metrics.py capture/after.csv --json capture/after.json
python -B tools/darner_dashboard.py capture/sessions.json capture/comparison.html --before capture/before.json --after capture/after.json
```

Exclude the first recorder interval, flag skipped rows, report nearest-rank upper percentiles and reciprocal mean frame duration of the slowest rounded-up 1% and 0.1%. Require at least 100 and 1,000 observations respectively. Treat queued handoff times separately from physical scanout. A timer covering at least half of a slow interval is a candidate only. Timers can overlap across threads. Prior memory samples carry an age in rows. A missing counter is unknown. Check CSV results against PresentMon and ETW with the same UTC interval.

Use three alternating pairs per condition with matching scene, route, duration, resolution, driver, profile and background load. Separate cold and warm caches in independent directories without deleting user caches. Compare tails, memory, row loss, crashes and image correctness before accepting a change. Reserve 30–60 minutes for stability testing. Do not infer input-to-photon delay from FPS.

## Synthetic benchmarks and decisions

| Experiment | Baseline | Alternative | Outcome |
|---|---:|---:|---|
| 10,000 synthetic rows, 139 columns, seven alternating trials after warm-up | 125.42 ms full dictionary reader | 65.04 ms projected reader | 48% less median analysis time. Common reported metrics matched. |
| 64 MiB warm sequential read plus checksum, seven trials under contention | 35.508 ms serial | 45.865 ms two buffers | Prefetch lost. |
| Same probe after builds | 16.823 ms serial | 12.995 ms two buffers | Prefetch won. No shipping policy change. |
| 4,096 synchronous 4 KiB synthetic reads, three trials each | 161.017 ms unbuffered median | 22.379 ms buffered median | Buffered p99 was 109 µs versus 103.2 µs. Total time and tail time differ. |
| Rust interval summary, 150 samples, 20,000 windows per trial, five trials | 3.714 µs | 3.119 µs | Noise and concurrent builds preclude a speed claim. |

These measure analysis or controlled file access, never gameplay. The synthetic probe uses 512 KiB of reusable payload buffers, a bounded queue, one scoped reader and ordered checksums. It removes only its own newly created temporary file.

```powershell
python -B tools/bench_frame_metrics.py --frames 10000
rustc --edition=2024 -O tools/storage_probe.rs -o target/storage_probe.exe
& .\target\storage_probe.exe
rustc --edition=2024 --test tools/storage_probe.rs -o target/storage_tests.exe
& .\target\storage_tests.exe
python -B -m unittest discover -s tools -p 'test_darner*.py'
python -B -m unittest discover -s tools -p test_frame_metrics.py
& "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -File .\tools\test_darner_sample.ps1
```

## Build and rollback

The release output is isolated at `target\audit-release\release\darner.exe` using `CARGO_TARGET_DIR=target\audit-release`. Its help command ran successfully. The build tree contained 176 nonempty DXIL files. Windows selected its own runtime because the isolated directory lacks the optional local D3D12 runtime. This does not verify rendered output. Follow the [source build runtime guide](../README.md#running-a-source-build-in-place) in a separate directory. Keep the original installation and saves intact. To roll back, stop the separate build and return to the original executable. The sampler exits after the requested sample count or when the target exits. No persistent service is installed.

The locked release and diagnostics check passed. The GPU suite passed 809 tests with 41 ignored, including native PSO scoping. The CLI suite passed 248 with 3 ignored after fixing the watchdog test. The workspace run reported a pre-existing Czech catalogue mismatch (1,505 of 1,577 keys). Formatting checks found widespread pre-existing differences. No unrelated locale or blanket formatting changes were made.

## Decisions and sources

- [Microsoft DRED](https://learn.microsoft.com/en-us/windows/win32/direct3d12/use-dred), [residency](https://learn.microsoft.com/en-us/windows/win32/direct3d12/residency), [descriptor heaps](https://learn.microsoft.com/en-us/windows/win32/direct3d12/shader-visible-descriptor-heaps) and [GPU uploads](https://learn.microsoft.com/en-us/windows/win32/direct3d12/uploading-resources). DRED is read once before device creation. It has overhead. Collect the removal reason, fence history and page-fault data before attributing a failure. Changing fences or residency without that evidence risks premature reuse.
- [System performance counters](https://learn.microsoft.com/en-us/windows/win32/api/psapi/ns-psapi-performance_information), [process-limited values](https://learn.microsoft.com/en-us/windows/win32/api/sysinfoapi/ns-sysinfoapi-memorystatusex) and [file buffering](https://learn.microsoft.com/en-us/windows/win32/fileio/file-buffering). DARNER_FILE_BUFFERED defaults on for synchronous read-only opens. Writes and overlapped opens retain their flags. DARNER_NV_HEAP_OFFER=0 disables the startup offer only. The profile must be queried separately.
- [PIX](https://devblogs.microsoft.com/pix/timing-captures/), [GPUView](https://learn.microsoft.com/en-us/windows-hardware/drivers/display/using-gpuview), [WPA](https://learn.microsoft.com/en-us/windows-hardware/test/wpt/windows-performance-analyzer), [PresentMon](https://github.com/GameTechDev/PresentMon), [Tracy](https://github.com/wolfpld/tracy) and [Nsight](https://developer.nvidia.com/nsight-graphics). WPR was present but no trace was active. No external profiler was installed. A matched trace is needed to separate CPU starvation, paging and GPU fence waits.
- [Streamline DLSS](https://github.com/NVIDIA-RTX/Streamline/blob/main/docs/ProgrammingGuideDLSS.md), [Reflex](https://github.com/NVIDIA-RTX/Streamline/blob/main/docs/ProgrammingGuideReflex.md) and [async overlap](https://developer.nvidia.com/blog/advanced-api-performance-async-compute-and-overlap/). No evidence supported changing queue depths, enabling generated frames or changing Reflex scheduling.
- [DXVK](https://github.com/doitsujin/dxvk), [vkd3d-proton](https://github.com/HansKristian-Work/vkd3d-proton), [Proton](https://github.com/ValveSoftware/Proton), [Mesa](https://docs.mesa3d.org/envvars.html), [D3D12 samples](https://github.com/microsoft/DirectX-Graphics-Samples), [D3D12MA](https://github.com/GPUOpen-LibrariesAndSDKs/D3D12MemoryAllocator) and [gpu-allocator](https://github.com/Traverse-Research/gpu-allocator) are design references. Vulkan paths and third-party allocators are not drop-in changes to this native host. The existing shader pipeline already uses once-only results, atomic cache writes and adapter-specific blobs.
- [Rayon](https://github.com/rayon-rs/rayon), [Crossbeam](https://github.com/crossbeam-rs/crossbeam), [parking_lot](https://github.com/Amanieu/parking_lot), [Tokio](https://github.com/tokio-rs/tokio/issues/2926), [oneTBB](https://github.com/uxlfoundation/oneTBB) and [DirectStorage](https://github.com/microsoft/DirectStorage) would add scheduling or integration work. Existing measurements did not establish contention or storage queue starvation. [Zstandard](https://github.com/facebook/zstd) and [LZ4](https://github.com/lz4/lz4) cannot replace unrelated archive codecs.
- [Rust allocation guidance](https://nnethercote.github.io/perf-book/heap-allocations.html), [mimalloc](https://github.com/microsoft/mimalloc), [windows-rs](https://github.com/microsoft/windows-rs), [Criterion](https://github.com/bheisler/criterion.rs), [MicroProfile](https://github.com/zeux/microprofile) and [hashbrown](https://github.com/rust-lang/hashbrown). The lockfile already includes mimalloc, Windows bindings and Tracy. No new third-party code was integrated. Other candidates have not been approved for inclusion.
- [Upstream stutter report](https://git.gtahub.st/TrustNo1/Darner/issues/1034), [thread priority discussion](https://git.gtahub.st/TrustNo1/Darner/issues/1075), [preload proposal](https://git.gtahub.st/TrustNo1/Darner/pulls/1144) and [release notes](https://git.gtahub.st/TrustNo1/Darner/releases/tag/v2026.12.20.01). These reports do not establish the same cause locally. No unofficial patches were copied.
