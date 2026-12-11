//! ringer-lite: count down, then hold Ctrl and left-click until you stop it.
#![cfg_attr(not(windows), allow(dead_code))]

mod config;
mod engine;
mod i18n;

#[cfg(windows)]
mod app;
#[cfg(windows)]
mod win;

#[cfg(windows)]
fn main() {
    app::run();
}

#[cfg(not(windows))]
fn main() {
    eprintln!("ringer-lite runs on Windows only.");
    std::process::exit(1);
}
