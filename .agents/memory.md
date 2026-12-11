# Memory

## Facts
- Windows only (the Python app uses `winsound`). The exe builds with `pyinstaller --onefile --console --exclude-module tkinter timer.py`. Evidence: timer.py, .github/workflows/build.yml.
- Python tests: `python3 -m pytest -q`. They use fake `keyboard` and `pyautogui`, so they run on Linux. Evidence: tests/test_ctrl_click.py.
- Rust lite: `cd lite && cargo test` runs on any OS. Windows-only code: `cargo check --target x86_64-pc-windows-msvc`. Evidence: lite/src/main.rs, .github/workflows/build-lite.yml.
- Tags: `v*` builds the Python exe (build.yml). `lite-v*` builds lite (build-lite.yml). Both also run by hand. Evidence: .github/workflows/.
- The settings files are not shared: Python uses `timer_config.json`, lite uses `ringer-lite.cfg`. Evidence: lite/README.md.
- Auto-update reads `version.json` from the `main` branch on raw.githubusercontent.com, not from GitHub releases. Evidence: ota.py.
- Size, measured in CI: Python exe 17.09 MB, lite exe 330,240 bytes. Evidence: https://github.com/louis70109/farm-check/pull/9.
- `.specify/` and `.claude/commands/speckit.*` are spec-kit files. `docs/plans/` holds plan notes. Evidence: .specify/, docs/plans/.

## Decisions
- Ctrl+Click holds Ctrl once. Each click is a separate mouse event. It is not a macro. Evidence: ec7cd7b.
- On stop, release the left button first, then Ctrl. Why: the last click must stay a Ctrl+click. Evidence: tests/test_ctrl_click.py.
- Python: in Ctrl+Click mode the start and stop keys also register as `ctrl+<key>`. Why: `keyboard` matches the exact set of pressed keys, and the held Ctrl is in that set. Evidence: ec7cd7b.
- Lite reads keys with `GetAsyncKeyState`, with no hook. Why: a held Ctrl does not block the stop key. Evidence: lite/src/win.rs.
- Lite release uses `--latest=false`. Why: the Latest release of the repo is the Python `timer.exe`. Evidence: 56dbb81.
- Wait between Ctrl down and the first click is a setting (default 0.05 s). Why: a slow computer can see the click before Ctrl. Evidence: 0680ff5.
- Ctrl key-down is sent again every 0.03 s while Ctrl is held (`ctrl_click_repeat`, 0 = off). Why: v3.0.0 sent one key-down; switching taskbar windows then fired no skill. A real keyboard repeats the key-down. Evidence: timer.py (`ctrl_wait`), lite/src/engine.rs.

## Pitfalls
- An agent released Ctrl before the left button on stop. A test found it. Evidence: tests/test_ctrl_click.py.
- An agent parsed `burst=2.5` through a float, and it became 2. A test found it. Integer settings now parse as integers. Evidence: lite/src/config.rs.
- A cloud session cannot push a tag: git gets HTTP 403, and creating a tag with the REST API is denied. A person must create release tags. Evidence: https://github.com/louis70109/farm-check/pull/9.

## Gaps
- Not known if the Ctrl key-down repeat fixes the skill problem in the game. Admin rights are the other likely cause. Evidence: timer.py (`ctrl_wait`).
- Nobody has run the lite exe, or the Python exe without tkinter, on a real Windows PC or in the game. Evidence: https://github.com/louis70109/farm-check/pull/9.
- An admin game blocks input from a normal program, with no error. Not tested. Evidence: lite/README.md.
- `requirements.txt` has no pins and no lockfile, so `cve-check` cannot scan it. Evidence: requirements.txt.
- No base skill for Rust or for Windows input automation. Evidence: lite/Cargo.toml.
