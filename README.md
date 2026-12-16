<div align="center">
  <a href="https://github.com/Peaceful-World-X/RUAWeb">
    <img src="web/icon.svg" width="88" height="88" alt="RUAWeb">
  </a>
  <h1>RUAWeb</h1>
  <p><strong>English</strong> · <a href="setup/README.zh-CN.md">简体中文</a></p>
  <p>Unified interactive web console across <strong>6 live simulation environments</strong> and 862 tasks, featuring <strong>1D Keys / 2D Pad / 6D Vector</strong> and <strong>Single-step / Continuous</strong> multi-mode controls.</p>
  <p>
    <a href="https://ruaweb.github.io/">🌐 Live UI Preview</a>
    ·
    <a href="#quick-start">🚀 Quick Start</a>
    ·
    <a href="#task-preview">📋 Task Preview</a>
    ·
    <a href="setup/AI_INSTALL.md">🛠️ AI Install Guide</a>
    ·
    <a href="#wrist-controls">🎮 Wrist Controls</a>
    ·
    <a href="#verification">✅ Verification</a>
  </p>
  <p>
    <a href="https://github.com/Peaceful-World-X/RUAWeb/stargazers"><img src="https://img.shields.io/github/stars/Peaceful-World-X/RUAWeb?style=flat&amp;label=Stars&amp;labelColor=6b5b52&amp;color=875239" alt="GitHub stars"></a>
    <img src="https://visitor-badge.laobi.icu/badge?page_id=Peaceful-World-X.RUAWeb&amp;left_text=visits&amp;left_color=%236B5B52&amp;right_color=%23D97757" alt="Visits">
    <img src="setup/assets/badges/simulators.svg" alt="Simulators 6">
    <img src="setup/assets/badges/tasks.svg" alt="Tasks 862">
    <img src="setup/assets/badges/controls.svg" alt="Controls 1D 2D 6D">
    <img src="setup/assets/badges/python.svg" alt="Python 3.8+">
  </p>
</div>

![RUAWeb Dual-Arm Workspace](setup/assets/preview.png)

- **Multi-Simulator Workspace**: Switch seamlessly across RoboDojo, RoboTwin 2.0, LIBERO, LIBERO-Pro 2.0, RoboLab, and RoboColiseum with automatic dual-arm / single-arm adaptation and 862 preview tasks ([try the static UI preview](https://ruaweb.github.io/)).
- **Multi-Mode Controls**: Switch live between **1D Keys & Shortcuts**, **2D Coordinate Pad**, and **6D Action-Chunk Vector** (up to 256 steps) in **Single-step** or low-latency **WebRTC / WebSocket Continuous** execution alongside 3 camera feeds and a 100 mm ruler grid.

## Supported Backends

All task previews and media load directly from the pinned `RoboSim/` submodule with zero duplicate catalog files.

| Platform | Tasks | Embodiment | Status |
| --- | ---: | --- | --- |
| RoboDojo | 54 | ARX X5 Dual-Arm | Live simulation + preload |
| RoboTwin 2.0 | 50 | ALOHA AgileX Dual-Arm | Live simulation (SAPIEN) |
| LIBERO | 130 | Franka Panda | Live simulation (MuJoCo) |
| LIBERO-Pro 2.0 | 40 | Franka Panda | Live simulation (MuJoCo) |
| RoboLab | 120 | Franka Panda + Robotiq 2F-85 | Live simulation (Isaac Lab) |
| RoboColiseum | 77 (29 runnable) | Genie G2 OmniPicker Dual-Arm | Practice only |
| RoboCasa365 / EBench | 365 / 26 | Various | Catalog preview |

## Task Preview

Open **Select task** in the console to browse all **862 tasks** across **8 benchmarks**, inspect demo videos/initial frames, filter by capability (`Generalization`, `Precision`, `Memory`, `Long horizon`, `Open`), pick a layout seed, and launch runnable backends (`Practice` unlimited or `Benchmark` step limit). Click **RoboSim ↗** for the standalone dataset browser at `/catalog/robosim/index.html`.

![RUAWeb Task Picker and Preview](setup/assets/task-picker.png)

![RoboSim Standalone Dataset Browser](setup/assets/robosim-page.png)

## Project Layout

```text
RUAWeb/
├── README.md        # English documentation (root single markdown)
├── console.sh       # Unified launcher: start | stop | status | logs
├── app/             # HTTP/WebSocket server, frame encoding, worker orchestration
├── adapters/        # 6 simulator adapters + direct RoboSim loader (_catalog.py)
├── web/             # Zero-build frontend (HTML/CSS/JS)
├── scripts/         # Internal runtime launchers & container wrappers
├── setup/           # Environment setup playbook (AI_INSTALL.md), Dockerfiles, installers, localized README
├── tests/           # Asset validation, catalog checks, API & browser regressions
├── benchmarks/      # Pinned simulator submodules
├── RoboSim/         # Pinned preview dataset submodule (single source of truth)
└── assets/          # Read-only symlinks to external large assets (gitignored)
```

## Quick Start

Follow the [AI Install Guide](setup/AI_INSTALL.md) to initialize submodules, link assets, and prepare containers or Python environments. Then start the console from the repository root:

```bash
bash console.sh start          # Starts in background on 0.0.0.0:8621 (add -f to tail logs)
bash console.sh logs           # Follow live server logs (Ctrl+C detaches without stopping)
curl -fsS http://127.0.0.1:8621/health
```

By default, the server binds to `0.0.0.0:8621` so you can open `http://<server-ip>:8621/` directly from any computer. Opening a newer tab automatically takes over WebSocket control (`RUA_TAKEOVER=1`). To restrict access to localhost only, set `HOST=127.0.0.1 RUA_LOCAL_ONLY=1`.

Stop the service and release GPU memory:

```bash
bash console.sh stop
```

Optional host-specific overrides can be placed in `.env` or `.env.<hostname>` (both gitignored): `HOST`, `PORT`, `BOX`, `ROBOTWIN_IMAGE`, `ROBOTWIN_GPU`, `RUA_BENCHMARKS`, `RD_STANDBY`.

## Wrist Controls

1. **Task Picker**: Filter by platform, category, variant, or search; select a layout seed and rule (`Practice` unlimited vs `Benchmark` official step limit). Green entries indicate live backends.
2. **World Frame & Telemetry**: Three live 640 × 480 RGB camera feeds with zoom and 100 mm measurement grid; bottom bar streams joint angles, wrist link6 world poses (`+X` Right, `+Y` Forward, `+Z` Up, mm/°), and gripper openings.
3. **Three Input Modes**:
   - **1D Keys (default)**: Presets (`2`, `5`, `10`, `20`, `50` mm/°) or sliders, directional/rotational buttons, and customizable keybindings (`WASDQE`/`ZXC` left, `IKJLUO`/`BNM` right; hold `Shift` on click to command gripper simultaneously).
   - **2D Pad**: Side-by-side 10×10 XY/RP board + Z/Yaw vertical rail with `±5`, `±50`, `±100` gain scales, axis snap, optional release-to-execute, and `0/1` gripper triggers.
   - **6D Vector**: Line-based `L` / `R` commands (`X Y Z R P W [G]` with spaces or `-`) and JSON action chunks up to 256 steps.
4. **Run Modes**: `Single step` tracks each command until convergence (≤ 3 mm and ≤ 1.15°); `Continuous` advances physics continuously with low-latency preview streaming.

| 1D Keys | 2D Pad | 6D Vector |
| :---: | :---: | :---: |
| <img src="setup/assets/ctrl-1d.png" alt="1D Keys Control Panel" width="100%"> | <img src="setup/assets/ctrl-2d.png" alt="2D Pad Control Panel" width="100%"> | <img src="setup/assets/ctrl-6d.png" alt="6D Vector Control Panel" width="100%"> |

## Verification

```bash
# 1. Frontend & RoboSim 862-task asset integrity (no GPU required)
python3 tests/web_assets.py

# 2. Python lint & formatting
ruff check . && ruff format --check .

# 3. 6D command parser unit test (Node.js)
node tests/browser/commands.cjs

# 4. RoboDojo config & layout manifest verification
python3 tests/catalog.py

# 5. End-to-end browser regression against an isolated test port (e.g. 8624)
cd tests/browser && node qa.cjs 8624 23 26 29
```

## Star History

[![Star History Chart](https://api.star-history.com/svg?repos=Peaceful-World-X/RUAWeb&type=date)](https://star-history.com/#Peaceful-World-X/RUAWeb&Date)
