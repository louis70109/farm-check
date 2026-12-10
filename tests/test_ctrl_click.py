"""Tests for the Ctrl+Click mode: Ctrl stays down while the left button clicks."""
import sys
import threading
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


@pytest.fixture
def log(monkeypatch):
    events = []
    monkeypatch.setattr(timer, 'keyboard', FakeKeyboard(events))
    monkeypatch.setattr(timer, 'WINDOW_AUTOMATION_AVAILABLE', True)
    monkeypatch.setattr(timer, 'ctrl_click_stop', None)
    monkeypatch.setattr(
        timer, 'config',
        {'ctrl_click': True, 'ctrl_click_interval': 0.01, 'stop_key': 'page down'},
    )
    return events


def fake_pyautogui(monkeypatch, click):
    monkeypatch.setattr(timer, 'pyautogui', types.SimpleNamespace(click=click), raising=False)


def test_ctrl_stays_down_for_all_clicks(log, monkeypatch):
    def click(**kwargs):
        log.append(('click', kwargs['button']))
        if sum(1 for e in log if e[0] == 'click') == 3:
            timer.stop_ctrl_click()  # the stop key

    fake_pyautogui(monkeypatch, click)
    timer.hold_ctrl_and_click()

    clicks = [i for i, e in enumerate(log) if e[0] == 'click']
    assert [log[i][1] for i in clicks] == ['left'] * 3
    assert log[0] == ('press', 'ctrl')
    assert log.count(('press', 'ctrl')) == 1  # one press, not one per click
    assert ('release', 'ctrl') not in log[:clicks[-1]]  # no release between clicks
    assert log[-1] == ('release', 'ctrl')


def test_ctrl_released_when_a_click_fails(log, monkeypatch):
    def click(**kwargs):
        raise RuntimeError('boom')

    fake_pyautogui(monkeypatch, click)
    timer.hold_ctrl_and_click()  # must not raise

    assert log == [('press', 'ctrl'), ('release', 'ctrl')]


def test_stop_timer_ends_the_loop_and_releases_ctrl(log, monkeypatch):
    clicking = threading.Event()

    def click(**kwargs):
        clicking.set()

    fake_pyautogui(monkeypatch, click)
    worker = threading.Thread(target=timer.hold_ctrl_and_click)
    worker.start()
    assert clicking.wait(timeout=2)

    timer.stop_timer()  # the handler of the stop key
    worker.join(timeout=2)

    assert not worker.is_alive()
    assert log[-1] == ('release', 'ctrl')


def test_timeout_in_ctrl_click_mode_does_not_restart_timer(log, monkeypatch):
    calls = []
    monkeypatch.setattr(timer, 'play_sound', lambda: None)
    monkeypatch.setattr(timer, 'hold_ctrl_and_click', lambda: calls.append('hold'))
    monkeypatch.setattr(timer, 'start_timer', lambda: calls.append('restart'))

    timer.on_timeout()

    assert calls == ['hold']


def hotkeys(log, action):
    return [name for kind, name in log if kind == action]


def test_hotkeys_also_work_while_ctrl_is_held(log, monkeypatch):
    # The keyboard package matches the exact set of pressed keys, so a plain
    # stop key is ignored while this program holds Ctrl.
    monkeypatch.setitem(timer.config, 'trigger_key', 'page up')

    timer.register_hotkeys()
    timer.unregister_hotkeys()

    expected = ['page up', 'page down', 'ctrl+page up', 'ctrl+page down']
    assert hotkeys(log, 'add_hotkey') == expected
    assert hotkeys(log, 'remove_hotkey') == expected


def test_no_ctrl_hotkeys_outside_ctrl_click_mode(log, monkeypatch):
    monkeypatch.setitem(timer.config, 'trigger_key', 'page up')
    monkeypatch.setitem(timer.config, 'ctrl_click', False)

    timer.register_hotkeys()

    assert hotkeys(log, 'add_hotkey') == ['page up', 'page down']
