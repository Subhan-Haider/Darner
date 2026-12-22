# Darner

Darner is a compatibility layer that runs an Xbox Series title’s x86-64 code on Windows. It provides the system services, graphics translation and input handling that the title expects.

**You need your own copy of the title.** This repository contains no game files, game assets or proprietary SDK binaries. Darner is independent of the title’s developer and publisher.

[Dashboard](#performance-dashboard) · [Setup](#getting-started) · [Controls](#controls-and-display) · [Troubleshooting](#troubleshooting) · [Build](#building-from-source) · [Contribute](#contributing)

## Performance dashboard

![Sample Darner overview with 120 timing windows and four windows above 100 ms](docs/images/frame-overview.svg)

![Frame interval spikes and GPU activity across the same sample session](docs/images/frame-charts.svg)

*Illustrative data from a synthetic session.* Each bar represents one reporting window. Four windows contain a frame longer than 100 ms. Each of those windows could contain several slow frames.

### Generate your own report

From the repository root, run these commands in PowerShell with Python 3.11 or newer. Both tools use the Python standard library and write new files. Choose fresh filenames if you already have a report.

```powershell
python -B tools/darner_report.py "$env:LOCALAPPDATA\darner\logs" --json sessions.json
python -B tools/darner_dashboard.py sessions.json dashboard.html
Invoke-Item .\dashboard.html
```

The report opens locally in your browser. For memory and CPU readings, see the [Windows sampler](docs/darner-sampler.md). For comparisons between runs, see [frame capture and analysis](docs/frame-delivery.md).

## Getting started

For a packaged build, start with the [release guide](docs/releases.md). For a local build, see [Building from source](#building-from-source). Linux users can consult the [Proton guide](docs/linux-proton.md).

### Windows requirements

- Windows 10 or 11 on x64 and the [Visual C++ x64 Redistributable](https://aka.ms/vs/17/release/vc_redist.x64.exe).
- A GPU and driver supporting DirectX Raytracing Tier 1.1.
- Your unpacked title files, including the executable, its archives and graphics data. The [setup guide](docs/setup-and-quickstart.md) lists the required files and covers save migration.

### First launch

1. Place the release `darner.exe` beside `game_scarlett_master.exe`. Keep the existing archives and data folders in place.
2. Start `darner.exe`. Review any runtime download or driver profile prompts. An NVIDIA profile change can trigger a Windows administrator prompt.
3. Open **F1** to check the display, input and console profile settings. Let shader preparation finish before judging performance.

To keep the two executables in separate folders, use the explicit path example in the [setup guide](docs/setup-and-quickstart.md). Run `darner.exe --help` for the commands supported by your build.

## Controls and display

| Action | How it works |
|---|---|
| Open settings | Press **F1**. |
| Toggle borderless fullscreen | Press **Alt+Enter**. Press it again to restore the previous window placement. |
| Move between displays | In borderless mode, Darner adjusts the window to the destination monitor after a move, DPI change or display change. This controls window size independently of render resolution. |
| Enable keyboard and mouse | In **F1 → Controls**, enable **Mouse & keyboard**. Click inside the window to capture the mouse. **F6** toggles capture. |
| Switch between devices | With keyboard and mouse enabled in automatic mode, an active controller takes priority. Keyboard and mouse mapping resumes after 300 ms of controller inactivity or on disconnect. |
| Choose button icons | Automatic prompts follow the active input. Controller-only prompts retain the last controller’s icons even when keyboard or mouse input is active. |
| Use a racing wheel | On supported builds, the first wheel recognized by Windows Gaming Input supplies steering, throttle and brake while in the driver’s seat. Center the wheel and release the pedals to return to normal controls. |

The wheel mapping does not provide force feedback, clutch or gear shifting. Physical wheel operation and transitions between two physical displays still need hardware verification.

See the [input guide](docs/controls-and-input.md) for layouts, rebinding, DualSense support and mouse sensitivity. The [example controls file](docs/controls.example.ini) illustrates the available settings.

### On-screen indicators

The compact frame counter shows the current FPS. During pipeline preparation, a separate panel shows the current stage, percentage and a teal progress bar. The expanded performance panel provides frame timing and diagnostic details. The shader preparation window uses a light theme with the [Darner icon](apps/darner/darner.ico).

## Settings, saves and logs

These are the default Windows locations. Launchers can override them. Check `darner.exe config` before moving files or collecting logs.

| Location | Contents |
|---|---|
| `%LOCALAPPDATA%\darner\data` | Per-title saves and settings, including `settings.ini` and `menu_style.ini` |
| `%LOCALAPPDATA%\darner\cache-next` | Generated caches for the newer base. Older builds use a different cache format. |
| `%LOCALAPPDATA%\darner\logs` | Session logs with startup configuration, timing and errors |
| `controls.ini` | Input layout and bindings. Its location depends on the launch directory and configuration. |

Back up the data directory before migrating saves. Keep saves separate from generated caches. See the [environment reference](docs/environment-variables.md) for path overrides and command-line options.

See the [frame delivery investigation](docs/frame-delivery.md) for measured results, CSV analysis and offline dashboards. The [Windows sampler](docs/darner-sampler.md) records memory pressure and device activity.

## Troubleshooting

| Symptom | First check |
|---|---|
| Executable or data missing | Check the path reported by `config` against the [required folder layout](docs/setup-and-quickstart.md). |
| Startup exits with code 78 | Check DirectX Raytracing support and which GPU Windows selected. |
| Keyboard or mouse does nothing | Check that mouse and keyboard input is enabled, the window has focus and the launcher has not forced controller-only input. |
| Uneven motion or input delay | Compare frame times, especially the 99th percentile, in the same scene after shader preparation. Record memory use and change one setting at a time. |
| GPU device removed or hung | Save the log before changing settings. For `0x887A0005` or `0x887A0006`, follow the [GPU diagnostic steps](docs/troubleshooting-and-crashes.md) to collect DRED data. The exit code alone does not identify the cause. |

For a reproducible problem, record the build commit, OS, GPU and driver, console profile, cache state, overrides and steps to reproduce. Run `darner.exe zip-logs` and review the archive before sharing it. Search existing [Forgejo issues](https://git.gtahub.st/TrustNo1/Darner/issues) first.

More help is available in the [FAQ](docs/faq.md), [troubleshooting guide](docs/troubleshooting-and-crashes.md) and Darner Fluxer server.

## Building from source

Install Rust through rustup, Visual Studio 2022 C++ Build Tools and the Windows SDK with `dxc.exe`. The [toolchain file](rust-toolchain.toml) pins Rust 1.98.1 and the x64 Windows MSVC target. Run these commands from the repository root in PowerShell.

```powershell
cargo build --locked --release -p darner
& .\target\release\darner.exe --help
```

### Running a source build in place

`cargo build --release -p darner` makes `target\release\darner.exe` and compiles the replacement shaders into `target\shader-replace\`, which `target\release\darner.exe` finds on its own. The other runtime files are redistributable SDK files that are not in this repository. Releases are a single `darner.exe` (there is no package with a `bin\` folder): the release exe carries the D3D12 runtime and writes it to `D3D12\` beside itself on its first start, and offers NVIDIA's and AMD's files (`darner get-dlss`, `darner get-fsr`) when they are missing. The easiest way to give a source build all of them is to run a release `darner.exe` once in a folder, then put the source build's `darner.exe` in that folder. To run `target\release\darner.exe` where it was built, give it each piece:

| Runtime piece | Where `darner.exe` looks | For `target\release\darner.exe` |
|---|---|---|
| Replacement shaders | `DARNER_SHADER_REPLACE`, else `shader-replace\` beside `darner.exe`, else the build tree's `target\shader-replace` | Nothing to do: `target\release\darner.exe` finds `target\shader-replace` on its own (#1897). With a custom `CARGO_TARGET_DIR`, set `DARNER_SHADER_REPLACE` to that folder's `shader-replace`. Do not point it at `shaders\replace\`: those are the HLSL sources, and every file there is refused. |
| Agility SDK (D3D12 runtime) | `D3D12\D3D12Core.dll` beside `darner.exe` | Copy the `D3D12\` folder a release `darner.exe` wrote beside itself to `target\release\D3D12\`, or take `D3D12Core.dll` and `d3d12SDKLayers.dll` from `build\native\bin\x64\` of the NuGet package [`Microsoft.Direct3D.D3D12` 1.620.2](https://www.nuget.org/packages/Microsoft.Direct3D.D3D12/1.620.2) (the version `apps/darner/src/agility.rs` asks for). Without it, darner runs on Windows' own D3D12 runtime, logs `D3D12 runtime: asking Windows for SDK version ... (no D3D12\D3D12Core.dll beside darner.exe)`, and byte-offset buffer views are off. |
| DLSS | `DARNER_DLSS_PATH`, else `dlss\` beside `darner.exe` | Run `darner get-dlss` (it fetches NVIDIA's files), or copy a `dlss\` folder you already have to `target\release\dlss\`, or set `DARNER_DLSS_PATH` to it. For `DARNER_RR=1` (Ray Reconstruction), keep `nvngx_dlssd.dll` in the same folder (`darner get-dlss` fetches it); note that `DARNER_RR=1` disables the title's reflection and shadow denoisers at startup, so any frame that falls back to DLSS Super Resolution runs undenoised. |
| FSR | `DARNER_FSR_PATH`, else `fsr\` beside `darner.exe` | Run `darner get-fsr` (it fetches AMD's files), or copy an `fsr\` folder you already have to `target\release\fsr\`, or set `DARNER_FSR_PATH` to it. With neither, FSR is unavailable. |
| SDL3 (pads, optional) | `DARNER_SDL_PATH`'s folder, else `SDL3.dll` beside `darner.exe` | Not in the release exe. If you want it (Switch Pro, 8BitDo and generic pads), take `SDL3.dll` from an official SDL 3.4.x or newer Windows x64 release, as in [controls-and-input.md §3](docs/controls-and-input.md#3-other-controllers-via-sdl3-switch-pro-8bitdo-generic-bluetoothusb-pads). Put it in `target\release\`, or set `DARNER_SDL_PATH` to its folder. A DualSense read through SDL gets no adaptive triggers or light bar effects. Without it, darner's own backend reads XInput pads and DualSense / DualShock 4 pads over HID. By default it reads the PlayStation pads only while no XInput pad is connected. `DARNER_DUALSENSE=1` reads both kinds, and `DARNER_DUALSENSE=0` reads no PlayStation pad. |

`darner.exe` links the Visual C++ runtime dynamically (it imports `MSVCP140.dll` and `VCRUNTIME140.dll`). Copied to a PC without the [Visual C++ 2015-2022 x64 Redistributable](https://aka.ms/vs/17/release/vc_redist.x64.exe), it will not start, so install that there first.

With no DLSS or FSR folder, nothing answers the title's upscaler and its own path runs; on NVIDIA with `series-s` that path can leave the 3D scene black (#81). Give darner the `dlss\` folder (or `DARNER_UPSCALER=dlss` with `DARNER_DLSS_PATH`) before reporting a black picture from a source build.

A launch from the repository root, in PowerShell:

```powershell
$env:DARNER_DLSS_PATH = 'C:\path\to\dlss'      # folder with nvngx_dlss.dll
$env:DARNER_UPSCALER  = 'dlss'
& .\target\release\darner.exe run "C:\path\to\game_scarlett_master.exe" --execute --console series-s
```

## Automatic Gradle cleanup in the local Windows launcher

The local `Play Darner.cmd` launcher starts `IdleGradle.ps1` to free memory while Darner runs. Both files live outside this repository. Running `darner.exe` directly skips cleanup.

The helper checks once a minute and exits when Darner closes. It requests a shutdown only when Gradle reports a single running daemon for that version, its process ID matches Android Studio's Gradle daemon, and its status is `IDLE`. It skips busy or ambiguous results. It does not directly stop Kotlin or close Android Studio.

**To disable cleanup**, close the launcher and change `call :guard` to `call :launch` in `Play Darner.cmd`. Restore `call :guard` to enable it again. If you run Android builds alongside Darner, consider disabling cleanup because a build can start between the status check and Gradle's version-wide `--stop` command.

## Repository map

| Path | Purpose |
|---|---|
| [apps/darner](apps/darner) | Command-line entry point, startup and runtime setup |
| [crates/darner-hle](crates/darner-hle) | System services, settings and input devices |
| [crates/darner-gpu](crates/darner-gpu) | Graphics execution, presentation and overlays |
| [crates/darner-shader](crates/darner-shader) | Shader translation |
| [shaders](shaders) | Shader sources, including replacements |
| [locales](locales) | Translated interface strings |
| [docs](docs) | Setup, configuration, diagnostics and platform guides |

For background on the base transition, see [CARRY.md](CARRY.md) and [PARITY.md](PARITY.md). Local changes can differ from the [upstream Forgejo repository](https://git.gtahub.st/TrustNo1/Darner).

## Contributing

Read [CONTRIBUTING.md](CONTRIBUTING.md) and [AGENTS.md](AGENTS.md) before opening an issue or pull request. Keep each change focused, include a regression test for bug fixes and explain any shader cache impact. Run the project checks locally before submitting a pull request.

```powershell
cargo test --workspace
cargo check --workspace --features diagnostics
cargo build --release -p darner
```

Report the commit tested and distinguish automated checks from hardware tests. Keep binaries, game content, keys and proprietary SDKs out of Git.

## Licence and credits

Darner is licensed under **GPL-3.0-or-later** (see [LICENSE](LICENSE)). Its sources and upstream projects are credited in [NOTICE.md](NOTICE.md), and everyone who has helped in [CREDITS.md](CREDITS.md).
