//! The Windows calls: keys, mouse, beep, and safety for the held keys.

use crate::engine::Input;
use std::io::BufRead;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::mpsc::{channel, Receiver};
use std::time::Duration;
use std::{mem, thread};
use windows_sys::Win32::Media::timeBeginPeriod;
use windows_sys::Win32::System::Console::{
    GetConsoleMode, GetStdHandle, SetConsoleCtrlHandler, SetConsoleMode, ENABLE_EXTENDED_FLAGS, ENABLE_QUICK_EDIT_MODE,
    STD_INPUT_HANDLE,
};
use windows_sys::Win32::System::Diagnostics::Debug::MessageBeep;
use windows_sys::Win32::UI::Input::KeyboardAndMouse::{
    GetAsyncKeyState, GetKeyNameTextW, MapVirtualKeyW, SendInput, INPUT, INPUT_0, INPUT_KEYBOARD, INPUT_MOUSE,
    KEYBDINPUT, KEYEVENTF_KEYUP, KEYEVENTF_SCANCODE, MAPVK_VK_TO_VSC, MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP,
    MOUSEINPUT, VK_LCONTROL,
};
use windows_sys::Win32::UI::WindowsAndMessaging::MB_ICONEXCLAMATION;

/// What this program holds down right now. The safety code reads these.
static CTRL_HELD: AtomicBool = AtomicBool::new(false);
static LEFT_HELD: AtomicBool = AtomicBool::new(false);

/// The scan code of the left Ctrl key. A real keyboard sends this code.
const SCAN_LCTRL: u16 = 0x1D;

fn send(input: INPUT) {
    // SAFETY: `input` is one valid INPUT, and the size is the size of INPUT.
    unsafe {
        SendInput(1, &input, mem::size_of::<INPUT>() as i32);
    }
}

fn ctrl_input(up: bool) -> INPUT {
    let flags = KEYEVENTF_SCANCODE | if up { KEYEVENTF_KEYUP } else { 0 };
    INPUT {
        r#type: INPUT_KEYBOARD,
        Anonymous: INPUT_0 { ki: KEYBDINPUT { wVk: 0, wScan: SCAN_LCTRL, dwFlags: flags, time: 0, dwExtraInfo: 0 } },
    }
}

/// A click at the cursor. No move flag, so the cursor stays where it is.
fn left_input(up: bool) -> INPUT {
    let flags = if up { MOUSEEVENTF_LEFTUP } else { MOUSEEVENTF_LEFTDOWN };
    INPUT {
        r#type: INPUT_MOUSE,
        Anonymous: INPUT_0 { mi: MOUSEINPUT { dx: 0, dy: 0, mouseData: 0, dwFlags: flags, time: 0, dwExtraInfo: 0 } },
    }
}

pub struct WinInput;

impl Input for WinInput {
    fn ctrl_down(&mut self) {
        CTRL_HELD.store(true, Ordering::SeqCst);
        send(ctrl_input(false));
    }
    fn ctrl_up(&mut self) {
        send(ctrl_input(true));
        CTRL_HELD.store(false, Ordering::SeqCst);
    }
    fn left_down(&mut self) {
        LEFT_HELD.store(true, Ordering::SeqCst);
        send(left_input(false));
    }
    fn left_up(&mut self) {
        send(left_input(true));
        LEFT_HELD.store(false, Ordering::SeqCst);
    }
    fn beep(&mut self) {
        // SAFETY: MessageBeep takes only a sound style.
        unsafe {
            MessageBeep(MB_ICONEXCLAMATION);
        }
    }
}

/// Release whatever is held: the left button first, then Ctrl.
pub fn release_all() {
    if LEFT_HELD.swap(false, Ordering::SeqCst) {
        send(left_input(true));
    }
    if CTRL_HELD.swap(false, Ordering::SeqCst) {
        send(ctrl_input(true));
    }
}

unsafe extern "system" fn on_console_event(_event: u32) -> i32 {
    release_all();
    0 // Not handled here: Windows then ends the program as usual.
}

/// Call once at the start.
pub fn init() {
    // SAFETY: plain calls with valid arguments. The handler is a function in this program.
    unsafe {
        timeBeginPeriod(1); // Sleep(1) then takes about 1 ms, not 15 ms.
        SetConsoleCtrlHandler(Some(on_console_event), 1);

        // Quick Edit mode pauses all output after one click in the window. The loop would then
        // freeze while it prints the progress bar, and the stop key would not work.
        let input = GetStdHandle(STD_INPUT_HANDLE);
        let mut mode = 0;
        if GetConsoleMode(input, &mut mode) != 0 {
            SetConsoleMode(input, (mode & !ENABLE_QUICK_EDIT_MODE) | ENABLE_EXTENDED_FLAGS);
        }
    }
    // Ctrl+C, closing the window, and a crash must not leave Ctrl or the mouse button down.
    let default_hook = std::panic::take_hook();
    std::panic::set_hook(Box::new(move |info| {
        release_all();
        default_hook(info);
    }));
}

pub fn key_down(vk: u32) -> bool {
    // SAFETY: GetAsyncKeyState takes any key code.
    unsafe { GetAsyncKeyState(vk as i32) as u16 & 0x8000 != 0 }
}

/// Keys the user may pick: no mouse buttons, and no Ctrl, because this program holds Ctrl itself.
fn pickable(vk: u32) -> bool {
    const CTRL: [u32; 3] = [0x11, VK_LCONTROL as u32, 0xA3];
    (0x08..=0xFE).contains(&vk) && !CTRL.contains(&vk) && !matches!(vk, 0x10 | 0x12) // Shift and Alt: pick the left or right one
}

/// Wait for the user to press one key. None means Esc.
pub fn wait_for_key() -> Option<u32> {
    while (0x08..=0xFE).any(key_down) {
        thread::sleep(Duration::from_millis(10)); // First let go of keys pressed before, like Enter.
    }
    loop {
        if key_down(0x1B) {
            return None;
        }
        if let Some(vk) = (0x08..=0xFE).find(|vk| pickable(*vk) && key_down(*vk)) {
            return Some(vk);
        }
        thread::sleep(Duration::from_millis(5));
    }
}

pub fn key_name(vk: u32) -> String {
    // The extended keys: Page Up/Down, End, Home, arrows, Insert, Delete, Num Lock, numpad /, right Ctrl, right Alt.
    let extended = matches!(vk, 0x21..=0x28 | 0x2D | 0x2E | 0x6F | 0x90 | 0xA3 | 0xA5) as i32;
    // SAFETY: the buffer is valid for the length that we pass.
    let name = unsafe {
        let scan = MapVirtualKeyW(vk, MAPVK_VK_TO_VSC) as i32;
        let mut buf = [0u16; 64];
        let n = GetKeyNameTextW((scan << 16) | (extended << 24), buf.as_mut_ptr(), buf.len() as i32);
        String::from_utf16_lossy(&buf[..n.max(0) as usize])
    };
    if name.is_empty() {
        format!("VK 0x{vk:02X}")
    } else {
        name
    }
}

/// All typed lines arrive here, so the main loop and the setup never fight over the input.
pub fn spawn_line_reader() -> Receiver<String> {
    let (tx, rx) = channel();
    thread::spawn(move || {
        for line in std::io::stdin().lock().lines() {
            match line {
                Ok(line) if tx.send(line.trim().to_string()).is_ok() => {}
                _ => break,
            }
        }
    });
    rx
}
