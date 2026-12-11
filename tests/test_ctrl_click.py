"""Tests for the Ctrl+Click mode: Ctrl stays down while the left button clicks."""
import builtins
import sys
import threading
import time
import types

import pytest

try:
    import keyboard  # noqa: F401
except ImportError:  # Linux CI without the package; timer.py only needs the name
    sys.modules['keyboard'] = types.ModuleType('keyboard')

import timer


class FakeKeyboard:
    def __init__(self, log):
        self.log = log

    def press(self, key):
        self.log.append(('press', key))

    def release(self, key):
        self.log.append(('release', key))

    def is_pressed(self, key):
        return False

    def add_hotkey(self, hotkey, callback):
        self.log.append(('add_hotkey', hotkey))

    def remove_hotkey(self, hotkey):
        self.log.append(('remove_hotkey', hotkey))


class FakeMouse:
    """Stands in for pyautogui. Logs each mouse event with its time."""

    def __init__(self, log, on_down=None, on_up=None):
        self.log = log
        self.FAILSAFE = True
        self.on_down = on_down
        self.on_up = on_up

    def mouseDown(self, button, _pause):
        self.log.append(('down', button, time.monotonic()))
        if self.on_down:
            self.on_down(self)

    def mouseUp(self, button, _pause):
        if self.on_up:
            self.on_up(self)
        self.log.append(('up', button, time.monotonic()))


# The Ctrl key-down repeat is off here, so a test can count the Ctrl presses.
FAST = {'ctrl_click_interval': 0.01, 'ctrl_click_hold': 0.01, 'ctrl_click_repeat': 0.0}


@pytest.fixture
def log(monkeypatch):
    events = []
    monkeypatch.setattr(timer, 'keyboard', FakeKeyboard(events))
    monkeypatch.setattr(timer, 'WINDOW_AUTOMATION_AVAILABLE', True)
    monkeypatch.setattr(timer, 'ctrl_click_stop', None)
    monkeypatch.setattr(timer, 'ctrl_click_done', None)
    monkeypatch.setattr(
        timer, 'config',
        {'ctrl_click': True, 'stop_key': 'page down', 'trigger_key': 'page up', **FAST},
    )
    return events


def use_mouse(monkeypatch, log, **kwargs):
    mouse = FakeMouse(log, **kwargs)
    monkeypatch.setattr(timer, 'pyautogui', mouse, raising=False)
    return mouse


def stop_after(log, clicks):
    """A mouse hook that presses the stop key after the given number of clicks.

    It runs on the loop thread, so it sets the stop event the way the stop key does,
    without waiting for the loop to answer.
    """
    def on_down(_mouse):
        if sum(1 for e in log if e[0] == 'down') == clicks:
            timer.ctrl_click_stop.set()
    return on_down


def of_kind(log, kind):
    return [e for e in log if e[0] == kind]


def test_ctrl_stays_down_for_all_clicks(log, monkeypatch):
    use_mouse(monkeypatch, log, on_down=stop_after(log, 3))
    timer.hold_ctrl_and_click()

    mouse = [e[0] for e in log if e[0] in ('down', 'up')]
    assert mouse == ['down', 'up'] * 3  # each press has its release
    assert all(e[1] == 'left' for e in log if e[0] in ('down', 'up'))
    assert log[0] == ('press', 'ctrl')
    assert log.count(('press', 'ctrl')) == 1  # one press, not one per click
    # The stop key came while the third click was held. That click must still
    # be a Ctrl+click: the left button goes up first, and Ctrl goes up after it.
    last_up = max(i for i, e in enumerate(log) if e[0] == 'up')
    assert log.index(('release', 'ctrl')) > last_up
    assert log[-1] == ('release', 'ctrl')


def test_ctrl_released_when_the_mouse_fails(log, monkeypatch):
    def boom(_mouse):
        raise RuntimeError('boom')

    use_mouse(monkeypatch, log, on_down=boom)
    timer.hold_ctrl_and_click()  # must not raise

    assert log[0] == ('press', 'ctrl')
    assert log.count(('press', 'ctrl')) == 1
    assert log[-1] == ('release', 'ctrl')


def test_left_button_is_released_even_when_the_fail_safe_trips(log, monkeypatch):
    # The user moves the cursor to the corner while the button is down.
    # pyautogui then refuses every call, unless the fail-safe is off.
    state = {'corner': False}
    press_stop_key = stop_after(log, 1)

    def on_down(mouse):
        state['corner'] = True
        press_stop_key(mouse)

    def on_up(mouse):
        if mouse.FAILSAFE and state['corner']:
            raise RuntimeError('fail-safe')

    mouse = use_mouse(monkeypatch, log, on_down=on_down, on_up=on_up)
    timer.hold_ctrl_and_click()

    assert len(of_kind(log, 'up')) == 1  # the release went out
    assert mouse.FAILSAFE is True  # and the fail-safe is back on
    assert log[-1] == ('release', 'ctrl')


def test_hold_time_is_held(log, monkeypatch):
    timer.config.update(ctrl_click_hold=0.05, ctrl_click_hold_offset=0.0)
    use_mouse(monkeypatch, log, on_down=stop_after(log, 3))
    timer.hold_ctrl_and_click()

    downs, ups = of_kind(log, 'down'), of_kind(log, 'up')
    # The stop key ends the last hold early, so check the first two.
    for down, up in list(zip(downs, ups))[:2]:
        assert up[2] - down[2] >= 0.04


def test_rest_after_each_group_of_clicks(log, monkeypatch):
    timer.config.update(ctrl_click_burst=2, ctrl_click_rest=0.3)
    use_mouse(monkeypatch, log, on_down=stop_after(log, 5))
    timer.hold_ctrl_and_click()

    times = [e[2] for e in of_kind(log, 'down')]
    gaps = [b - a for a, b in zip(times, times[1:])]
    # Clicks 1-2 | rest | 3-4 | rest | 5
    assert gaps[0] < 0.2 and gaps[2] < 0.2
    assert gaps[1] >= 0.3 and gaps[3] >= 0.3


def test_rest_offset_stays_inside_its_range(log, monkeypatch):
    # Every rest is 0.2 s plus or minus 0.1 s, so between 0.1 s and 0.3 s.
    timer.config.update(ctrl_click_burst=1, ctrl_click_rest=0.2, ctrl_click_rest_offset=0.1,
                        ctrl_click_hold=0.01)
    use_mouse(monkeypatch, log, on_down=stop_after(log, 25))
    timer.hold_ctrl_and_click()

    ups = [e[2] for e in of_kind(log, 'up')]
    downs = [e[2] for e in of_kind(log, 'down')]
    gaps = [d - u for u, d in zip(ups, downs[1:])]
    assert len(gaps) >= 20
    assert all(0.1 <= g <= 0.3 + 0.05 for g in gaps), gaps  # 0.05 s of room for a slow machine
    assert min(gaps) < 0.17 and max(gaps) > 0.23  # and it really varies


def press_times(monkeypatch):
    """Record the time of each Ctrl press."""
    pressed = []
    keyboard_fake = timer.keyboard
    original = keyboard_fake.press

    def press(key):
        pressed.append(time.monotonic())
        original(key)

    monkeypatch.setattr(keyboard_fake, 'press', press)
    return pressed


def test_the_first_click_waits_for_the_ctrl_lead(log, monkeypatch):
    timer.config.update(ctrl_click_lead=0.2, ctrl_click_lead_offset=0.0)
    pressed = press_times(monkeypatch)
    use_mouse(monkeypatch, log, on_down=stop_after(log, 1))
    timer.hold_ctrl_and_click()

    first_down = of_kind(log, 'down')[0][2]
    assert first_down - pressed[0] >= 0.19


def test_the_ctrl_lead_offset_stays_inside_its_range(log, monkeypatch):
    # The wait is 0.05 s plus or minus 0.04 s, so between 0.01 s and 0.09 s.
    timer.config.update(ctrl_click_lead=0.05, ctrl_click_lead_offset=0.04)
    pressed = press_times(monkeypatch)
    waits = []
    for _ in range(15):
        log.clear()
        pressed.clear()
        use_mouse(monkeypatch, log, on_down=stop_after(log, 1))
        timer.hold_ctrl_and_click()
        waits.append(of_kind(log, 'down')[0][2] - pressed[0])

    assert all(0.01 <= w <= 0.09 + 0.05 for w in waits), waits  # 0.05 s of room for a slow machine
    assert max(waits) - min(waits) > 0.02  # and it really varies


def test_stop_during_the_ctrl_lead_clicks_nothing_and_releases_ctrl(log, monkeypatch):
    timer.config.update(ctrl_click_lead=5.0, ctrl_click_lead_offset=0.0)
    use_mouse(monkeypatch, log)
    threading.Timer(0.1, timer.stop_ctrl_click).start()
    start = time.monotonic()
    timer.hold_ctrl_and_click()

    assert time.monotonic() - start < 2  # the stop key ended the wait
    assert of_kind(log, 'down') == []
    assert log[0] == ('press', 'ctrl')
    assert log[-1] == ('release', 'ctrl')


def test_ctrl_down_is_sent_again_while_waiting(log, monkeypatch):
    # A held key repeats its key-down. Here: every 0.05 s, in a wait of 0.3 s.
    timer.config.update(ctrl_click_repeat=0.05, ctrl_click_interval=0.3, ctrl_click_hold=0.01)
    pressed = press_times(monkeypatch)
    use_mouse(monkeypatch, log, on_down=stop_after(log, 3))
    timer.hold_ctrl_and_click()

    assert len(pressed) >= 7  # the first press and then the repeats
    gaps = [b - a for a, b in zip(pressed, pressed[1:])]
    assert max(gaps) < 0.2, gaps  # no long silence: without repeat, a wait is 0.3 s
    assert log[0] == ('press', 'ctrl')
    assert log.count(('release', 'ctrl')) == 1  # repeating never releases Ctrl
    assert log[-1] == ('release', 'ctrl')


def test_ctrl_repeat_stops_at_once_with_the_stop_key(log, monkeypatch):
    timer.config.update(ctrl_click_repeat=0.02, ctrl_click_interval=2.0, ctrl_click_lead=0.0)
    use_mouse(monkeypatch, log)
    threading.Timer(0.2, timer.stop_ctrl_click).start()
    start = time.monotonic()
    timer.hold_ctrl_and_click()

    assert time.monotonic() - start < 1.5  # it did not wait for the 2 s interval
    release_at = log.index(('release', 'ctrl'))
    assert ('press', 'ctrl') not in log[release_at:]  # nothing is pressed after the release
    assert release_at == len(log) - 1


def test_a_tiny_repeat_is_raised_to_the_minimum(log, monkeypatch):
    # 0.001 s would send 1000 key-downs a second. The minimum is 0.01 s.
    timer.config.update(ctrl_click_repeat=0.001, ctrl_click_interval=0.2, ctrl_click_hold=0.01)
    use_mouse(monkeypatch, log, on_down=stop_after(log, 2))
    timer.hold_ctrl_and_click()

    assert log.count(('press', 'ctrl')) < 60


def test_no_rest_when_burst_is_zero(log, monkeypatch):
    timer.config.update(ctrl_click_burst=0, ctrl_click_rest=5)
    use_mouse(monkeypatch, log, on_down=stop_after(log, 4))
    start = time.monotonic()
    timer.hold_ctrl_and_click()

    assert time.monotonic() - start < 1


def test_jitter_stays_inside_the_offset_and_above_the_minimum():
    values = [timer.jitter(1.0, 0.2, 0.01) for _ in range(500)]
    assert all(0.8 <= v <= 1.2 for v in values)
    assert min(values) < 0.9 and max(values) > 1.1  # it does vary
    assert timer.jitter(0.02, 0.5, 0.01) >= 0.01
    assert timer.jitter(0.5, 0, 0.01) == 0.5


def test_stop_key_releases_the_left_button_before_ctrl(log, monkeypatch):
    # The stop key comes while a click is held, and the button-up is slow.
    # Ctrl must stay down until that button-up is out, so the last click is a Ctrl+click.
    timer.config.update(ctrl_click_hold=0.5)
    clicking = threading.Event()
    use_mouse(monkeypatch, log, on_down=lambda _m: clicking.set(), on_up=lambda _m: time.sleep(0.05))
    worker = threading.Thread(target=timer.hold_ctrl_and_click)
    worker.start()
    assert clicking.wait(timeout=2)

    timer.stop_timer()  # the handler of the stop key
    worker.join(timeout=2)

    assert not worker.is_alive()
    assert len(of_kind(log, 'up')) == len(of_kind(log, 'down'))
    last_up = max(i for i, e in enumerate(log) if e[0] == 'up')
    assert log.index(('release', 'ctrl')) > last_up
    assert log[-1] == ('release', 'ctrl')


def test_timeout_in_ctrl_click_mode_does_not_restart_timer(log, monkeypatch):
    calls = []
    monkeypatch.setattr(timer, 'play_sound', lambda: None)
    monkeypatch.setattr(timer, 'hold_ctrl_and_click', lambda: calls.append('hold'))
    monkeypatch.setattr(timer, 'start_timer', lambda: calls.append('restart'))

    timer.on_timeout()

    assert calls == ['hold']


def hotkeys(log, action):
    return [e[1] for e in log if e[0] == action]


def test_hotkeys_also_work_while_ctrl_is_held(log):
    # The keyboard package matches the exact set of pressed keys, so a plain
    # stop key is ignored while this program holds Ctrl.
    timer.register_hotkeys()
    timer.unregister_hotkeys()

    expected = ['page up', 'page down', 'ctrl+page up', 'ctrl+page down']
    assert hotkeys(log, 'add_hotkey') == expected
    assert hotkeys(log, 'remove_hotkey') == expected


def test_no_ctrl_hotkeys_outside_ctrl_click_mode(log, monkeypatch):
    monkeypatch.setitem(timer.config, 'ctrl_click', False)

    timer.register_hotkeys()

    assert hotkeys(log, 'add_hotkey') == ['page up', 'page down']


def run_setup(monkeypatch, answers):
    """Run setup_config() with the keys page up / page down and the given typed answers."""
    typed = iter(answers)
    keys = iter(['page up', 'page down'])
    monkeypatch.setattr(builtins, 'input', lambda *a: next(typed))
    monkeypatch.setattr(
        timer.keyboard, 'read_event',
        lambda suppress=True: types.SimpleNamespace(event_type='down', name=next(keys)),
        raising=False,
    )
    monkeypatch.setattr(timer, 'WINDOW_AUTOMATION_AVAILABLE', True)
    return timer.setup_config()


# Typed answers: countdown, countdown offset, mode, then the Ctrl+Click questions.
def test_setup_asks_every_ctrl_click_question(monkeypatch):
    cfg = run_setup(monkeypatch, ['30', '', '2', '0.2', '0.05', '0.04', '0.01', '0.1', '0.02', '0.05', '5', '2', '0.5'])

    assert cfg['ctrl_click'] is True
    assert cfg['ctrl_click_interval'] == 0.2
    assert cfg['ctrl_click_interval_offset'] == 0.05
    assert cfg['ctrl_click_hold'] == 0.04
    assert cfg['ctrl_click_hold_offset'] == 0.01
    assert cfg['ctrl_click_lead'] == 0.1
    assert cfg['ctrl_click_lead_offset'] == 0.02
    assert cfg['ctrl_click_repeat'] == 0.05
    assert cfg['ctrl_click_burst'] == 5
    assert cfg['ctrl_click_rest'] == 2.0
    assert cfg['ctrl_click_rest_offset'] == 0.5
    assert cfg['wait_for_trigger'] is False  # not asked in this mode


def test_setup_skips_the_rest_question_when_burst_is_zero(monkeypatch):
    # One answer fewer: a question for the rest time would run out of answers.
    cfg = run_setup(monkeypatch, ['30', '', '2', '', '', '', '', '', '', '', '0'])

    assert cfg['ctrl_click_burst'] == 0
    assert cfg['ctrl_click_rest'] == timer.CTRL_CLICK_DEFAULTS['ctrl_click_rest']
    assert cfg['ctrl_click_rest_offset'] == timer.CTRL_CLICK_DEFAULTS['ctrl_click_rest_offset']


@pytest.mark.parametrize('bad_answers', [
    ['abc'],                   # interval is not a number
    ['0.001'],                 # interval below the minimum
    ['', '-1'],                # offset below zero
    ['', '', '0'],             # hold time below the minimum
    ['', '', '', '', '-1'],    # Ctrl wait below zero
    ['', '', '', '', '', '-1'],  # Ctrl wait offset below zero
    ['', '', '', '', '', '', '-1'],  # Ctrl repeat below zero
    ['', '', '', '', '', '', '', '2.5'],   # burst is not a whole number
    ['', '', '', '', '', '', '', '-1'],    # burst below zero
    ['', '', '', '', '', '', '', '3', '', '-1'],  # rest offset below zero
])
def test_setup_rejects_a_bad_ctrl_click_answer(monkeypatch, bad_answers):
    assert run_setup(monkeypatch, ['30', '', '2'] + bad_answers) is None
