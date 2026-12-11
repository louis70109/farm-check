# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- **Ctrl key-down repeat** in Ctrl+Click mode and in ringer-lite: while `Ctrl` is held, the program sends the `Ctrl` key-down again every 0.03 s (a setting; 0 sends only one, the smallest value is 0.01 s)
  - Before, the program sent one key-down only. A real keyboard repeats it while a key is held, so a game window that got focus later (for example when you switch windows on the taskbar) saw no `Ctrl`. This is a likely cause, not a proven one. It is not tested on Windows yet
  - `Ctrl` is still never released until you stop. The repeat stops at once with the stop key
  - An old settings file without this setting uses 0.03 s
- **ringer-lite** in `lite/`: a small Rust version of the countdown and Ctrl+Click mode
  - One static exe. It needs no Python and no VC++ runtime
  - Same settings as Ctrl+Click mode: countdown, time between clicks, hold time, wait before the first click, each with a random ± offset, and a rest after every N clicks (the rest time also has a random ± offset)
  - Hotkeys use key polling, not a hook, so the stop key works while `Ctrl` is held
  - Left button is released before `Ctrl` on stop, on `Ctrl+C`, on closing the window and on a crash
  - English and Traditional Chinese text; settings in `ringer-lite.cfg` next to the exe
  - Not included: timer-only mode, auto-click windows, tray icon, auto-update
  - Workflow `build-lite.yml` tests it, starts the exe once, and builds it on Windows. A tag like `lite-v0.1.0` publishes it as a release
- **Ctrl+Click mode** (setup mode 2): after the countdown ends, hold `Ctrl` and left-click at the cursor position until the stop key is pressed
  - `Ctrl` is pressed once and held. Each click is a separate mouse event (not a per-click macro)
  - Configurable time between clicks and left-button hold time, each with a random ± offset
  - Configurable wait between `Ctrl` going down and the first click (default 0.05 s), with a random ± offset. A slow computer needs more time to see `Ctrl` first
  - Optional rest after every N clicks in a row (N = 0 means never rest). The rest time has a random ± offset too
  - On stop, the left button is released first and `Ctrl` second, so the last click is still a Ctrl+click
  - `Ctrl` is released on stop, on restart, on error, on Ctrl+C and on tray exit
  - Start and stop keys also work as `Ctrl`+key, because the `keyboard` package ignores a plain hotkey while `Ctrl` is held
  - Tests in `tests/test_ctrl_click.py`
- **Desktop app (GPUI)** in `desktop/`: a native Rust GUI port of the countdown timer
  - Countdown, random ±offset, dynamic base shift, progress bar and time-up beep
  - Adjustable countdown and offset, in-window START/RESET and STOP hotkeys
  - Traditional Chinese / English UI, switchable at runtime
  - Shares `timer_config.json` with the Python version
- **Human-like mouse movement animation** for auto-click feature
  - Mouse now smoothly glides to each window instead of instant teleportation
  - Random movement duration (0.3-0.8 seconds) simulates natural mouse speed
  - Added reaction time pause (0.05-0.15 seconds) after movement before clicking
  - Improved anti-detection capabilities
- **CI/CD Pipeline**
  - GitHub Actions workflow for automated building on tag push
  - Automatic GitHub Release creation with executable

### Removed
- **Auto Switch (Alt+Esc) mode**, with its attack key, extra scheduled keys and switch interval settings. Old `auto_switch_windows`, `attack_key`, `extra_keys` and `switch_interval_base` values in `timer_config.json` are now ignored

### Changed
- Updated auto-click sequence to use `pyautogui.moveTo()` with duration parameter
- Extended total auto-click time to ~5-8 seconds to accommodate mouse animations
- Made `winsound` import conditional for cross-platform compatibility
- Simplified GitHub Actions workflow (removed test gates for faster builds)

### Technical Details
- `click_maple_windows()`: Added `pyautogui.moveTo(x, y, duration=...)` before click
- Random movement duration generated using `random.uniform(0.3, 0.8)`
- Small pause after movement using `random.uniform(0.05, 0.15)`

## [1.0.0] - 2026-01-03

### Added
- Initial release
- Customizable countdown timer with configurable hotkeys
- Configuration persistence via JSON file
- Random time offset for anti-detection (±N seconds)
- Real-time progress bar with percentage and time remaining
- Auto-restart with ESC cancellation option
- Auto-click MapleRoyals windows feature
- Window selection (all windows or specific selection)
- Randomized click positions (±30% offset from center)
- Shuffled window order for unpredictability
- Variable inter-click delays (0.5-2.5 seconds)
- Runtime reconfiguration via `/setup` command
- System sound alert on timer expiration
- PyInstaller packaging for standalone executable
- Comprehensive test suite (51 test cases, ~82% coverage)
- Complete documentation (spec, plan, quickstart, research, data model, API contracts)

### Features
- Global hotkey registration for start/stop controls
- Background command listener thread
- Multi-threaded architecture (main, timer, progress, command listener)
- Graceful handling of missing optional dependencies (pygetwindow, pyautogui)
- Configuration validation with sensible defaults
- Cross-session configuration persistence
- Interactive first-time setup wizard

### Non-Functional
- Response time < 100ms for hotkeys
- Memory footprint < 50MB
- Single-file executable deployment
- Windows 10/11 compatible
- No external runtime dependencies (when packaged)

---

## Version History

- **v1.0.0** (2026-01-03): Initial release with full feature set
- **Unreleased**: Added mouse movement animation for enhanced anti-detection
