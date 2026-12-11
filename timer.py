import keyboard
import threading
import time
import os
import sys
import json
import random
import socket
import window_utils
import i18n
import ota
from i18n import t  # Translation function

# System Tray modules
try:
    import pystray
    from pystray import MenuItem as item
    from PIL import Image, ImageDraw
    TRAY_AVAILABLE = True
except ImportError:
    TRAY_AVAILABLE = False

# Windows-specific module (only available on Windows)
try:
    import winsound
    WINSOUND_AVAILABLE = True
except ImportError:
    WINSOUND_AVAILABLE = False
    print(t('warning_winsound'))

try:
    import pygetwindow as gw
    import pyautogui
    WINDOW_AUTOMATION_AVAILABLE = True
except ImportError:
    WINDOW_AUTOMATION_AVAILABLE = False
    print(t('warning_automation'))

import ctypes

def hide_console():
    """Hide the console window."""
    whnd = ctypes.windll.kernel32.GetConsoleWindow()
    if whnd != 0:
        ctypes.windll.user32.ShowWindow(whnd, 0)

def show_console():
    """Show the console window."""
    whnd = ctypes.windll.kernel32.GetConsoleWindow()
    if whnd != 0:
        ctypes.windll.user32.ShowWindow(whnd, 5)

def create_tray_icon(on_exit_callback, restart_callback, stop_callback):
    """Create a system tray icon."""
    if not TRAY_AVAILABLE:
        return None

    # Generate a simple icon (green circle or similar)
    image = Image.new('RGB', (64, 64), color='black')
    dc = ImageDraw.Draw(image)
    dc.ellipse([8, 8, 56, 56], fill='green', outline='white')

    def toggle_console(icon, item):
        global console_visible
        if console_visible:
            hide_console()
            console_visible = False
        else:
            show_console()
            console_visible = True

    menu = pystray.Menu(
        item(lambda text: t('tray_show') if not console_visible else t('tray_hide'), toggle_console),
        item(t('tray_start'), lambda icon, item: restart_callback()),
        item(t('tray_stop'), lambda icon, item: stop_callback()),
        item(t('tray_exit'), lambda icon, item: on_exit_callback())
    )

    icon = pystray.Icon("ringer", image, "ringer", menu)
    return icon

def tray_thread_func(icon):
    icon.run()

# --- Default settings ---
DEFAULT_TRIGGER_KEY = 'page up'
DEFAULT_STOP_KEY = 'page down'
DEFAULT_COUNTDOWN_SECONDS = 130
DEFAULT_RANDOM_OFFSET_SECONDS = 0
DEFAULT_AUTO_CLICK_WINDOWS = False
DEFAULT_WAIT_FOR_TRIGGER = False
MIN_CTRL_CLICK_INTERVAL = 0.01
MIN_CTRL_CLICK_HOLD = 0.01
MIN_CTRL_REPEAT = 0.01
# Ctrl+Click settings, asked in this order:
# (config key, prompt key, default, minimum, type)
CTRL_CLICK_SETTINGS = (
    ('ctrl_click_interval', 'ctrl_click_interval_prompt', 0.1, MIN_CTRL_CLICK_INTERVAL, float),
    ('ctrl_click_interval_offset', 'ctrl_click_interval_offset_prompt', 0.0, 0.0, float),
    ('ctrl_click_hold', 'ctrl_click_hold_prompt', 0.03, MIN_CTRL_CLICK_HOLD, float),
    ('ctrl_click_hold_offset', 'ctrl_click_hold_offset_prompt', 0.0, 0.0, float),
    ('ctrl_click_lead', 'ctrl_click_lead_prompt', 0.05, 0.0, float),
    ('ctrl_click_lead_offset', 'ctrl_click_lead_offset_prompt', 0.0, 0.0, float),
    ('ctrl_click_repeat', 'ctrl_click_repeat_prompt', 0.03, 0.0, float),
    ('ctrl_click_burst', 'ctrl_click_burst_prompt', 0, 0, int),
    ('ctrl_click_rest', 'ctrl_click_rest_prompt', 1.0, 0.0, float),
    ('ctrl_click_rest_offset', 'ctrl_click_rest_offset_prompt', 0.0, 0.0, float),
)
REST_SETTINGS = ('ctrl_click_rest', 'ctrl_click_rest_offset')
CTRL_CLICK_DEFAULTS = {key: default for key, _, default, _, _ in CTRL_CLICK_SETTINGS}
DEFAULT_MOUSE_SPEED_LEVEL = 2
CONFIG_FILE = 'timer_config.json'
# -----------------------

current_timer = None
actual_countdown = 0  # Stores the actual countdown time with random offset applied
timer_start_time = None  # Timestamp when timer started
progress_thread = None  # Thread for displaying progress bar
stop_progress = False  # Flag to stop progress thread
config = {}
cycle_count = 0
dynamic_base_offset = 0
tray_icon = None
console_visible = True
ctrl_click_stop = None  # threading.Event: set to stop the running Ctrl+Click loop
ctrl_click_done = None  # threading.Event: set when that loop has released the keys

def get_local_ip():
    """Find the local IP address for LAN access display."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except:
        return "127.0.0.1"

class HumanStateFactory:
    """Factory for human state simulation (Fatigue removed)."""
    
    STATES = {
        'normal':  {'factor': 1.0, 'jitter': 0.0, 'weight': 100}
    }

    @classmethod
    def get_random_state(cls):
        return 'normal', cls.STATES['normal']

    @classmethod
    def apply_fatigue(cls, base_delay, state_info):
        """No fatigue applied."""
        return base_delay

    @classmethod
    def should_take_long_break(cls):
        """Disabled."""
        return False

def release_all_keys():
    """Safety function to release managed keys."""
    # List of keys that might get stuck
    managed_keys = ['alt', 'shift', 'ctrl', 'win']

    # Add config-specific keys
    if config:
        if config.get('trigger_key'): managed_keys.append(config['trigger_key'])
        if config.get('stop_key'): managed_keys.append(config['stop_key'])

    for k in set(managed_keys):
        try:
            if keyboard.is_pressed(k):
                keyboard.release(k)
        except:
            pass

def get_config_path():
    """Get the config file path in user's home directory or current directory."""
    if getattr(sys, 'frozen', False):
        # If running as exe, store config in same directory as exe
        return os.path.join(os.path.dirname(sys.executable), CONFIG_FILE)
    else:
        # If running as script, store in current directory
        return CONFIG_FILE

def load_config():
    """Load configuration from file, or return defaults if not found."""
    config_path = get_config_path()

    if os.path.exists(config_path):
        try:
            with open(config_path, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception as e:
            print(t('load_config_error', e))
            return None
    return None

def save_config(config):
    """Save configuration to file."""
    config_path = get_config_path()

    try:
        with open(config_path, 'w', encoding='utf-8') as f:
            json.dump(config, f, indent=2, ensure_ascii=False)
        print(f"\n{t('settings_saved', config_path)}")
        return True
    except Exception as e:
        print(t('save_error', e))
        return False

def select_windows():
    """
    Let user select which MapleRoyals windows to auto-click with preview.
    Returns list of HWNDs (integers) or None for all windows.
    """
    if not WINDOW_AUTOMATION_AVAILABLE:
        return None

    try:
        # Get all MapleRoyals windows with HWNDs
        windows = window_utils.get_maple_windows()

        if not windows:
            print(t('no_windows_running'))
            print(t('will_click_all'))
            return None

        print(f"\n{t('found_windows', len(windows))}")
        for i, (hwnd, title, pos) in enumerate(windows, 1):
            position_str = t('window_position', pos['left'], pos['top'])
            print(t('window_info', i, title, position_str, hwnd))

        print(f"\n{t('commands_title')}")
        print(t('command_preview'))
        print(t('command_all'))
        print(t('command_select'))
        print(t('command_cancel'))

        selected_hwnds = []

        while True:
            print(f"\n{t('enter_command')}: ", end='', flush=True)
            selection = input().strip().lower()

            if not selection:
                print(t('selection_cancelled'))
                return False

            if selection == '/all':
                all_hwnds = [hwnd for hwnd, _, _ in windows]
                print(t('selected_all', len(all_hwnds)))
                return all_hwnds

            # Check if it's a single number (preview mode)
            if selection.isdigit():
                idx = int(selection)
                if 1 <= idx <= len(windows):
                    hwnd, title, pos = windows[idx - 1]
                    print(t('flashing_window', idx, title))
                    if window_utils.flash_window(hwnd, count=5):
                        print(t('window_flashed'))
                    else:
                        print(t('window_flash_failed'))
                    continue
                else:
                    print(t('invalid_index', idx))
                    continue

            # Check if it's a comma-separated selection
            if ',' in selection or selection.isdigit():
                try:
                    indices = [int(x.strip()) for x in selection.split(',')]
                    selected_hwnds = []

                    for idx in indices:
                        if 1 <= idx <= len(windows):
                            hwnd, title, _ = windows[idx - 1]
                            selected_hwnds.append(hwnd)
                        else:
                            print(t('invalid_warning', idx))

                    if not selected_hwnds:
                        print(t('no_valid_selection'))
                        continue

                    print(t('selected_count', len(selected_hwnds)))
                    for hwnd in selected_hwnds:
                        # Find matching window for display
                        for h, title, pos in windows:
                            if h == hwnd:
                                print(t('window_hwnd', title, hwnd))
                                break

                    return selected_hwnds

                except ValueError:
                    print(t('invalid_input'))
                    continue

            print(t('unknown_command'))

    except Exception as e:
        print(t('selection_error', e))
        print(t('will_click_all'))
        return None

def ask_number(prompt, default, minimum, cast=float):
    """Ask for a number. Enter keeps the default. Return None if the input is not valid."""
    print(f"\n{prompt}: ", end='', flush=True)
    raw = input().strip()
    if not raw:
        return default
    try:
        value = cast(raw)
    except ValueError:
        value = None
    if value is None or value < minimum:
        print(t('whole_number_min_error' if cast is int else 'number_min_error', minimum))
        return None
    return value

def setup_config():
    """Interactive setup for configuration."""
    print(f"\n{t('key_configuration')}")
    print(f"{t('press_key_instruction')}\n")

    print(f"{t('press_start_key')}")
    trigger_key = keyboard.read_event(suppress=True)
    while trigger_key.event_type != 'down':
        trigger_key = keyboard.read_event(suppress=True)

    if trigger_key.name == 'esc':
        print(t('setup_cancelled'))
        return None

    trigger_key_name = trigger_key.name
    print(t('selected', trigger_key_name) + "\n")

    print(f"{t('press_stop_key')}")
    stop_key = keyboard.read_event(suppress=True)
    while stop_key.event_type != 'down':
        stop_key = keyboard.read_event(suppress=True)

    if stop_key.name == 'esc':
        print(t('setup_cancelled'))
        return None

    stop_key_name = stop_key.name
    print(t('selected', stop_key_name) + "\n")

    if trigger_key_name == stop_key_name:
        print(t('same_key_error'))
        return None

    print(f"{t('countdown_prompt', DEFAULT_COUNTDOWN_SECONDS)}: ", end='', flush=True)
    countdown_input = input().strip()

    if countdown_input:
        try:
            countdown_seconds = float(countdown_input)
            if countdown_seconds <= 0:
                print(t('countdown_error_positive'))
                return None
        except ValueError:
            print(t('countdown_error_invalid'))
            return None
    else:
        countdown_seconds = DEFAULT_COUNTDOWN_SECONDS

    print(f"\n{t('random_offset_title')}")
    print(t('random_offset_example', countdown_seconds-0.5, countdown_seconds+0.5))
    print(f"{t('random_offset_prompt', DEFAULT_RANDOM_OFFSET_SECONDS)}: ", end='', flush=True)
    offset_input = input().strip()

    if offset_input:
        try:
            random_offset = float(offset_input)
            if random_offset < 0:
                print(t('offset_error_negative'))
                return None
            if random_offset >= countdown_seconds:
                print(t('offset_error_range', f"{countdown_seconds}s"))
                return None
        except ValueError:
            print(t('countdown_error_invalid'))
            return None
    else:
        random_offset = DEFAULT_RANDOM_OFFSET_SECONDS

    # --- Mode Selection (Separated Paths) ---
    print(f"\n{'='*20} {t('mode_selection_title')} {'='*20}")
    print(t('mode_option_timer'))
    print(t('mode_option_ctrl_click'))
    print(t('mode_option_auto_click'))
    print(f"{t('mode_select_prompt')}: ", end='', flush=True)

    mode_selection = input().strip()
    auto_click = False
    ctrl_click = False
    selected_windows = None
    ctrl_settings = dict(CTRL_CLICK_DEFAULTS)

    if mode_selection == '2':
        if WINDOW_AUTOMATION_AVAILABLE:
            ctrl_click = True
            for key, prompt_key, default, minimum, cast in CTRL_CLICK_SETTINGS:
                if key in REST_SETTINGS and ctrl_settings['ctrl_click_burst'] == 0:
                    continue  # No rest time is needed when the program never rests
                value = ask_number(t(prompt_key, default), default, minimum, cast)
                if value is None:
                    return None
                ctrl_settings[key] = value
        else:
            print(f"\n{t('ctrl_click_unavailable')}")

    elif mode_selection == '3':
        auto_click = True
        if WINDOW_AUTOMATION_AVAILABLE:
            selected_windows = select_windows()
            if selected_windows is False:
                auto_click = False
                selected_windows = None
        else:
            print(f"\n{t('auto_click_unavailable')}")

    # Ask about manual trigger after cycle (Ctrl+Click never restarts by itself)
    wait_for_trigger = False
    if not ctrl_click:
        print(f"\n{t('wait_for_trigger_prompt')}")
        print(f"{t('wait_for_trigger_enable')}: ", end='', flush=True)
        wait_for_trigger_input = input().strip().lower()
        wait_for_trigger = (wait_for_trigger_input == '/enable')

    return {
        'trigger_key': trigger_key_name,
        'stop_key': stop_key_name,
        'countdown_seconds': countdown_seconds,
        'random_offset_seconds': random_offset,
        'auto_click_windows': auto_click,
        'ctrl_click': ctrl_click,
        **ctrl_settings,
        'selected_window_hwnds': selected_windows,
        'wait_for_trigger': wait_for_trigger,
        'language': i18n.get_current_language()
    }

def click_maple_windows():
    """
    Find and click MapleRoyals windows using stored HWNDs.
    Validates HWNDs before clicking.
    """
    if not WINDOW_AUTOMATION_AVAILABLE:
        print(t('window_automation_unavailable'))
        return

    # Mouse speed level mapping (duration in seconds)
    speed_map = {
        1: 1.0,    # Slow
        2: 0.5,    # Normal
        3: 0.2,    # Fast
        4: 0.05    # Instant
    }
    
    speed_level = config.get('mouse_speed_level', DEFAULT_MOUSE_SPEED_LEVEL)
    base_duration = speed_map.get(speed_level, 0.5)

    # Get a single state for this cycle to ensure consistency across windows
    state_key, state_info = HumanStateFactory.get_random_state()
    print(f"\n{t('log_human_state', t('state_' + state_key), state_info['factor'])}")

    try:
        # Get all current MapleRoyals windows
        all_windows = window_utils.get_maple_windows()

        if not all_windows:
            print(t('no_windows_found'))
            return

        # Get selected HWNDs from config
        selected_hwnds = config.get('selected_window_hwnds')

        # Build hwnd -> window mapping
        hwnd_map = {hwnd: (title, pos) for hwnd, title, pos in all_windows}

        if selected_hwnds is not None:
            # Validate selected HWNDs are still valid
            valid_hwnds = [h for h in selected_hwnds if h in hwnd_map]

            if not valid_hwnds:
                print(t('none_selected_running'))
                print(t('selected_hwnds', selected_hwnds))
                print(t('available_hwnds', list(hwnd_map.keys())))
                print(f"\n{t('please_reselect')}")
                return

            # Check if some windows are missing
            missing_count = len(selected_hwnds) - len(valid_hwnds)
            if missing_count > 0:
                print(f"\n{t('warning_missing', missing_count)}")

            windows_to_click = valid_hwnds
            print(f"\n{t('found_selected', len(windows_to_click), len(selected_hwnds))}")
        else:
            # Click all windows
            windows_to_click = list(hwnd_map.keys())
            print(f"\n{t('found_windows', len(windows_to_click))}")

        print(t('starting_sequence'))

        # Shuffle for human-like behavior
        random.shuffle(windows_to_click)

        # Calculate random delays
        total_time = 5.0
        num_windows = len(windows_to_click)
        delays = []
        remaining_time = total_time

        for i in range(num_windows - 1):
            max_delay = min(2.5, remaining_time - (num_windows - i - 1) * 0.3)
            delay = random.uniform(0.5, max_delay)
            delays.append(delay)
            remaining_time -= delay

        delays.append(max(0.3, remaining_time))

        # Click each window by HWND
        import pygetwindow as gw

        for i, hwnd in enumerate(windows_to_click):
            try:
                # Get window by HWND
                matching_windows = [w for w in gw.getAllWindows() if w._hWnd == hwnd]

                if not matching_windows:
                    print(t('window_unavailable', i+1, num_windows, hwnd))
                    continue

                window = matching_windows[0]
                title, pos = hwnd_map[hwnd]

                # Activate and click window
                try:
                    window_left, window_top = window.left, window.top
                    window_width, window_height = window.width, window.height

                    # Offset affected by fatigue (larger variance when tired)
                    offset_factor = 0.3 * state_info['factor']
                    offset_x = int(random.uniform(-offset_factor, offset_factor) * window_width)
                    offset_y = int(random.uniform(-offset_factor, offset_factor) * window_height)

                    click_x = window_left + window_width // 2 + offset_x
                    click_y = window_top + window_height // 2 + offset_y

                    # Move duration affected by fatigue factory
                    move_duration = HumanStateFactory.apply_fatigue(base_duration, state_info)

                    import pyautogui
                    pyautogui.moveTo(click_x, click_y, duration=move_duration)
                    
                    # Click delay affected by fatigue
                    click_delay = HumanStateFactory.apply_fatigue(random.uniform(0.05, 0.15), state_info)
                    time.sleep(click_delay)
                    pyautogui.click()
                    time.sleep(0.2)

                except Exception:
                    try:
                        window.activate()
                        time.sleep(0.15)
                    except:
                        print(t('warning_activate', i+1, num_windows, hwnd))

                keyboard.press_and_release(config['trigger_key'])
                print(t('clicked', i+1, num_windows, title, hwnd))

                if i < len(delays):
                    time.sleep(delays[i])

            except Exception as e:
                print(t('error_with_hwnd', i+1, num_windows, hwnd, str(e)[:50]))
                continue

        print(t('sequence_completed'))

    except Exception as e:
        print(t('error_in_click', e))

def show_progress():
    """Display progress bar while timer is running."""
    global stop_progress, timer_start_time, actual_countdown

    while not stop_progress:
        if timer_start_time is None:
            time.sleep(0.1)
            continue

        elapsed = time.time() - timer_start_time
        remaining = max(0, actual_countdown - elapsed)
        progress = min(1.0, elapsed / actual_countdown) if actual_countdown > 0 else 1.0

        # Progress bar configuration
        bar_length = 30
        filled_length = int(bar_length * progress)
        bar = '█' * filled_length + '░' * (bar_length - filled_length)

        # Format time
        mins, secs = divmod(int(remaining), 60)
        time_str = f"{mins:02d}:{secs:02d}"

        # Display progress bar
        print(f"\r[{bar}] {progress*100:5.1f}% | {time_str} remaining", end='', flush=True)

        time.sleep(0.5)  # Update twice per second

def play_sound():
    """Play system default sound."""
    print(f"\n\n{t('times_up')}")
    if WINSOUND_AVAILABLE:
        # MB_ICONEXCLAMATION produces a standard system alert sound
        winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
    else:
        # Fallback for non-Windows systems (just print, tests will mock this)
        print("\a")  # Terminal bell

def stop_ctrl_click():
    """
    Stop the Ctrl+Click loop, if it runs.

    The loop releases the left button first and Ctrl second, so the last click
    is still a Ctrl+click. Never call this from the loop thread.
    """
    if ctrl_click_stop is None or ctrl_click_stop.is_set():
        return
    ctrl_click_stop.set()
    if not ctrl_click_done.wait(timeout=1):
        keyboard.release('ctrl')  # The loop did not answer. Do not leave Ctrl held.

def ctrl_click_options():
    """Return the Ctrl+Click settings. A missing key gets its default."""
    return {key: config.get(key, default) for key, default in CTRL_CLICK_DEFAULTS.items()}

def jitter(base, offset, minimum):
    """Return base plus a random value from -offset to +offset. Never below minimum."""
    return max(minimum, base + random.uniform(-offset, offset))

def release_left_button():
    """Release the left mouse button. The release must go out, so skip the fail-safe check."""
    failsafe = pyautogui.FAILSAFE
    pyautogui.FAILSAFE = False
    try:
        pyautogui.mouseUp(button='left', _pause=False)
    finally:
        pyautogui.FAILSAFE = failsafe

def ctrl_wait(stop, seconds, repeat):
    """
    Wait `seconds`, or until `stop` is set.

    A held key on a real keyboard sends its key-down again and again. A single
    key-down does not do that, and a game window that gets focus later then
    never sees Ctrl. So send Ctrl-down again every `repeat` seconds. Ctrl is never
    released here. `repeat` of 0 sends nothing; a small value is raised to MIN_CTRL_REPEAT.
    """
    if repeat <= 0:
        stop.wait(seconds)
        return
    repeat = max(repeat, MIN_CTRL_REPEAT)
    end = time.monotonic() + seconds
    while True:
        left = end - time.monotonic()
        if left <= 0 or stop.wait(min(left, repeat)):
            return
        if left > repeat:  # a full period passed and time is left
            keyboard.press('ctrl')

def hold_ctrl_and_click():
    """
    Hold Ctrl and click the left mouse button until stop_ctrl_click() runs.

    Ctrl stays down for the whole run. Each click is its own mouse event at
    the current cursor position. Ctrl is not pressed again for each click.
    The first click waits `ctrl_click_lead` seconds (plus or minus a random offset)
    after Ctrl goes down, so a slow computer has time to see Ctrl first.
    After every `ctrl_click_burst` clicks, the loop rests for `ctrl_click_rest` seconds,
    plus or minus a random `ctrl_click_rest_offset`.
    Every wait sends Ctrl-down again each `ctrl_click_repeat` seconds, like a held key (see ctrl_wait).
    """
    global ctrl_click_stop, ctrl_click_done
    if not WINDOW_AUTOMATION_AVAILABLE:
        print(t('ctrl_click_unavailable'))
        return

    opts = ctrl_click_options()
    stop = threading.Event()
    done = threading.Event()
    ctrl_click_stop, ctrl_click_done = stop, done

    print(f"\n{t('ctrl_click_started', config['stop_key'])}")
    keyboard.press('ctrl')
    clicks = 0
    repeat = opts['ctrl_click_repeat']
    try:
        ctrl_wait(stop, jitter(opts['ctrl_click_lead'], opts['ctrl_click_lead_offset'], 0.0), repeat)
        while not stop.is_set():
            pyautogui.mouseDown(button='left', _pause=False)
            try:
                ctrl_wait(stop, jitter(opts['ctrl_click_hold'], opts['ctrl_click_hold_offset'], MIN_CTRL_CLICK_HOLD), repeat)
            finally:
                release_left_button()
            clicks += 1
            if opts['ctrl_click_burst'] and clicks % opts['ctrl_click_burst'] == 0:
                ctrl_wait(stop, jitter(opts['ctrl_click_rest'], opts['ctrl_click_rest_offset'], 0.0), repeat)
            else:
                ctrl_wait(stop, jitter(opts['ctrl_click_interval'], opts['ctrl_click_interval_offset'], MIN_CTRL_CLICK_INTERVAL), repeat)
    except Exception as e:
        print(f"\n{t('ctrl_click_error', e)}")
    finally:
        keyboard.release('ctrl')
        done.set()
        print(f"\n{t('ctrl_click_stopped')}")

def on_timeout():
    global config, stop_progress, timer_start_time
    play_sound()

    # Ctrl+Click runs until the user stops it. It never restarts the timer.
    if config.get('ctrl_click', False):
        stop_progress = True
        timer_start_time = None
        hold_ctrl_and_click()
        return

    # Execute auto-click if enabled
    if config.get('auto_click_windows', False):
        print(f"\n{t('auto_click_enabled')}")
        click_maple_windows()

    # Check if we should wait for manual trigger instead of auto-restarting
    if config.get('wait_for_trigger', False):
        print(f"\n{t('waiting_for_next_trigger')}")
        # Stop everything and stay in IDLE until user hits trigger_key manually
        stop_timer()
        return

    # Auto-restart countdown with ESC to cancel
    # For very short timers, skip or shorten the restart wait to avoid timeout issues
    wait_duration = 2.0 if config['countdown_seconds'] < 5 else 5.0
    
    print("\n" + "="*50)
    print(t('will_auto_restart'))
    print(t('press_esc_configure'))
    print("="*50)

    # Check for ESC key
    esc_pressed = False
    start_wait = time.time()

    while time.time() - start_wait < wait_duration:
        remaining = wait_duration - (time.time() - start_wait)
        print(f"\r{t('auto_restarting_in', remaining)}", end='', flush=True)

        # Check if ESC is pressed
        if keyboard.is_pressed('esc'):
            esc_pressed = True
            print(f"\n\n{t('esc_pressed')}")
            break

        time.sleep(0.1)

    if esc_pressed:
        # User wants to configure
        print(f"\n{t('config_menu_1')}")
        print(t('config_menu_2'))
        print(t('config_menu_3'))
        print(f"\n{t('your_choice')}: ", end='', flush=True)

        choice = input().strip()

        if choice == '/setup':
            # Unregister hotkeys before setup
            unregister_hotkeys()
            new_config = setup_config()
            if new_config:
                config = new_config
                save_config(config)
                print(f"\n{t('config_updated')}")
            else:
                print(f"\n{t('setup_cancelled_keeping')}")
            # Re-register hotkeys
            register_hotkeys()
            print(f"\n{t('press_to_start', config['trigger_key'])}")

        elif choice.isdigit():
            new_countdown = int(choice)
            if new_countdown > 0:
                config['countdown_seconds'] = new_countdown
                save_config(config)
                print(t('countdown_updated', new_countdown))
                start_timer()
            else:
                print(t('invalid_time'))
        else:
            # Just restart with current settings
            start_timer()
    else:
        # Auto-restart
        print(f"\n\n{t('auto_restarting_now')}")
        start_timer()

def start_timer():
    global current_timer, actual_countdown, timer_start_time, progress_thread, stop_progress, cycle_count, dynamic_base_offset
    if current_timer is not None:
        current_timer.cancel()
    stop_ctrl_click()

    # Increment cycle count
    cycle_count += 1
    
    # Long Break Simulation (Anti-detection)
    if cycle_count > 1 and HumanStateFactory.should_take_long_break():
        break_mins = random.uniform(5.5, 12.5)
        print(f"\n\n{t('log_long_break', break_mins)}")
        time.sleep(break_mins * 60)
        print(f"\n{t('program_resumed')}")

    # Dynamic Base Offset (shifting the macro rhythm every 5 cycles)
    if cycle_count % 5 == 0:
        dynamic_base_offset = random.randint(-12, 12)
        print(f"\n{t('log_dynamic_shift', dynamic_base_offset)}")

    # Stop existing progress thread if any
    if progress_thread is not None:
        stop_progress = True
        progress_thread.join(timeout=1.0)

    # Calculate actual countdown with random offset AND dynamic base offset
    base_time = config['countdown_seconds'] + dynamic_base_offset
    offset = float(config.get('random_offset_seconds', 0))

    if offset > 0:
        # Random offset between -offset and +offset (supports float/ms)
        random_offset = random.uniform(-offset, offset)
        actual_countdown = max(0.1, base_time + random_offset)
        print(f"\n{t('timer_started', actual_countdown, base_time, random_offset)}")
    else:
        actual_countdown = max(0.1, base_time)
        print(f"\n{t('timer_started_simple', actual_countdown)}")

    # Start timer and progress bar
    timer_start_time = time.time()
    stop_progress = False
    progress_thread = threading.Thread(target=show_progress, daemon=True)
    progress_thread.start()

    current_timer = threading.Timer(actual_countdown, on_timeout)
    current_timer.start()

def stop_timer():
    global current_timer, stop_progress, timer_start_time
    if current_timer is not None:
        current_timer.cancel()
        current_timer = None
    stop_ctrl_click()

    # Safety: release all managed keys
    release_all_keys()

    # Stop progress bar
    stop_progress = True
    timer_start_time = None

    print(f"\n{t('timer_cancelled')}")

def register_hotkeys():
    """Register all hotkeys."""
    keyboard.add_hotkey(config['trigger_key'], start_timer)
    keyboard.add_hotkey(config['stop_key'], stop_timer)
    if config.get('ctrl_click', False):
        # The keyboard package matches the exact set of pressed keys, and it sees
        # the Ctrl that this program holds. So the keys arrive as Ctrl+key.
        keyboard.add_hotkey('ctrl+' + config['trigger_key'], start_timer)
        keyboard.add_hotkey('ctrl+' + config['stop_key'], stop_timer)

def unregister_hotkeys():
    """Unregister all hotkeys."""
    try:
        keyboard.remove_hotkey(config['trigger_key'])
        keyboard.remove_hotkey(config['stop_key'])
        if config.get('ctrl_click', False):
            keyboard.remove_hotkey('ctrl+' + config['trigger_key'])
            keyboard.remove_hotkey('ctrl+' + config['stop_key'])
    except:
        pass

def command_listener():
    """Listen for user commands in a separate thread."""
    global config

    while True:
        try:
            cmd = input().strip()

            if cmd == '/setup':
                print("\n" + "="*50)
                print(t('entering_setup'))
                print("="*50)

                # Temporarily unregister hotkeys
                unregister_hotkeys()

                # Stop current timer if running
                stop_timer()

                # Run setup
                new_config = setup_config()

                if new_config:
                    config = new_config
                    save_config(config)
                    print(f"\n{t('config_updated')}")
                else:
                    print(f"\n{t('setup_cancelled_keeping')}")

                # Re-register hotkeys with new or existing config
                register_hotkeys()

                print(f"\n{t('program_resumed')}")
                print(t('press_to_start', config['trigger_key']))
                print(t('press_to_stop', config['stop_key']))
                print(t('countdown_display', config['countdown_seconds']))
                print(f"{t('type_setup')}\n")

            elif cmd == '/coffee':
                print(f"\n{t('easter_egg_coffee')}")
                # Secretly boost energized/focused weight
                HumanStateFactory.STATES['energized']['weight'] = 40
                HumanStateFactory.STATES['focused']['weight'] = 40
                HumanStateFactory.STATES['normal']['weight'] = 10
                HumanStateFactory.STATES['tired']['weight'] = 5
                HumanStateFactory.STATES['drowsy']['weight'] = 5
                print("✨ [Maru Mode] Current system status is now highly alert!")

            elif cmd in ['/language', '/lang']:
                print("\n" + "="*50)
                i18n.select_language()
                config['language'] = i18n.get_current_language()
                save_config(config)
                print(t('language_changed'))
                print("="*50 + "\n")

        except EOFError:
            # Handle Ctrl+D or EOF
            break
        except Exception as e:
            # Silently ignore errors to keep the listener running
            pass

def main():
    global config, tray_icon, console_visible

    # OTA check
    ota.run_ota_flow()

    # Start system tray icon if available
    if TRAY_AVAILABLE:
        def on_tray_exit():
            global tray_icon
            if tray_icon:
                tray_icon.stop()
            stop_ctrl_click()  # Do not leave Ctrl held after exit
            os._exit(0)

        tray_icon = create_tray_icon(
            on_exit_callback=on_tray_exit,
            restart_callback=start_timer,
            stop_callback=stop_timer
        )
        
        t_thread = threading.Thread(target=tray_thread_func, args=(tray_icon,), daemon=True)
        t_thread.start()

    # Language selection (only on first run or if not in config)
    saved_config = load_config()
    if saved_config and 'language' in saved_config:
        i18n.set_language(saved_config['language'])
    else:
        i18n.select_language()

    print(f"\n{t('program_title')}\n")

    # Load existing config
    existing_config = load_config()

    if existing_config:
        print(t('found_config'))
        print(t('config_start_reset', existing_config['trigger_key']))
        print(t('config_stop', existing_config['stop_key']))
        print(t('config_countdown', existing_config['countdown_seconds']))
        
        auto_click_status = t('enabled') if existing_config.get('auto_click_windows', False) else t('disabled')
        print(t('config_auto_click', auto_click_status))

        ctrl_click_status = t('enabled') if existing_config.get('ctrl_click', False) else t('disabled')
        print(t('config_ctrl_click', ctrl_click_status))

        wait_for_trigger_status = t('enabled') if existing_config.get('wait_for_trigger', False) else t('disabled')
        print(t('config_wait_for_trigger', wait_for_trigger_status))

        # Validate HWNDs if auto-click is enabled
        need_reselect = False
        if existing_config.get('auto_click_windows', False):
            selected_hwnds = existing_config.get('selected_window_hwnds')

            # Migration: convert old format to new format
            if selected_hwnds is None and 'selected_window_titles' in existing_config:
                print(f"\n{t('old_config_detected')}")
                print(t('reselect_prompt'))
                need_reselect = True
            elif selected_hwnds:
                # Validate HWNDs
                valid_hwnds = [h for h in selected_hwnds if window_utils.is_window_valid(h)]

                if len(valid_hwnds) == 0:
                    print(f"\n{t('all_windows_closed')}")
                    print(t('reselect_prompt'))
                    need_reselect = True
                elif len(valid_hwnds) < len(selected_hwnds):
                    missing = len(selected_hwnds) - len(valid_hwnds)
                    print(f"\n{t('some_windows_closed', missing, len(selected_hwnds))}")
                    print(t('may_want_reselect'))
                else:
                    print(t('selected_windows', len(selected_hwnds)))

        if need_reselect:
            print(f"\n{t('needs_reconfiguration')}: ", end='', flush=True)
        else:
            print(f"\n{t('want_reconfigure')}: ", end='', flush=True)

        choice = input().strip().lower()

        if choice == '/setup':
            new_config = setup_config()
            if new_config:
                config = new_config
                save_config(config)
            else:
                print(f"{t('using_existing')}")
                config = existing_config
        else:
            config = existing_config
    else:
        print(f"{t('no_config_found')}\n")
        new_config = setup_config()

        if new_config:
            config = new_config
            save_config(config)
        else:
            print(t('setup_failed'))
            config = {
                'trigger_key': DEFAULT_TRIGGER_KEY,
                'stop_key': DEFAULT_STOP_KEY,
                'countdown_seconds': DEFAULT_COUNTDOWN_SECONDS,
                'auto_click_windows': DEFAULT_AUTO_CLICK_WINDOWS,
                'selected_window_hwnds': None
            }

    # Ensure focus on auto_click and selected_window_hwnds
    if 'auto_click_windows' not in config:
        config['auto_click_windows'] = DEFAULT_AUTO_CLICK_WINDOWS
    if 'selected_window_hwnds' not in config:
        if 'selected_window_titles' in config:
            del config['selected_window_titles']
        config['selected_window_hwnds'] = None
    
    # Ensure wait_for_trigger exists in config
    if 'wait_for_trigger' not in config:
        config['wait_for_trigger'] = DEFAULT_WAIT_FOR_TRIGGER

    print(f"\n{t('program_started')}")
    print(t('press_to_start', config['trigger_key']))
    print(t('press_to_stop', config['stop_key']))
    print(t('countdown_display', config['countdown_seconds']))
    
    if config.get('auto_click_windows', False):
        print(t('auto_click_status', t('enabled')))
        selected_hwnds = config.get('selected_window_hwnds')
        if selected_hwnds:
            print(t('selected_specific', len(selected_hwnds)))
        else:
            print(t('mode_all_windows'))
    else:
        print(t('auto_click_status', t('disabled')))

    if config.get('ctrl_click', False):
        print(t('ctrl_click_status', t('enabled')))
        opts = ctrl_click_options()
        print(t('ctrl_click_summary', opts['ctrl_click_interval'], opts['ctrl_click_interval_offset'],
                opts['ctrl_click_hold'], opts['ctrl_click_hold_offset']))
        print(t('ctrl_click_lead_display', opts['ctrl_click_lead'], opts['ctrl_click_lead_offset']))
        print(t('ctrl_click_repeat_display', opts['ctrl_click_repeat']))
        if opts['ctrl_click_burst']:
            print(t('ctrl_click_rest_display', opts['ctrl_click_rest'], opts['ctrl_click_burst'], opts['ctrl_click_rest_offset']))
    else:
        print(t('ctrl_click_status', t('disabled')))

    print(f"{t('type_setup')}\n")

    register_hotkeys()

    # Start command listener in a daemon thread
    listener_thread = threading.Thread(target=command_listener, daemon=True)
    listener_thread.start()

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        stop_timer()  # Also releases Ctrl if Ctrl+Click runs
        print(f"\n{t('program_terminated')}")

if __name__ == "__main__":
    main()
