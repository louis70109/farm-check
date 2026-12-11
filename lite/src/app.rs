//! The console program: first-run setup, the saved settings, and the main loop.

use crate::config::{parse_count, parse_number, Config};
use crate::engine::{self, Engine, Event, Timing, XorShift};
use crate::i18n::{text, Field, Lang, Msg};
use crate::win::{self, WinInput};
use std::io::Write;
use std::path::PathBuf;
use std::sync::mpsc::{Receiver, TryRecvError};
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};
use std::{fs, thread};

type Lines = Receiver<String>;

const CONFIG_FILE: &str = "ringer-lite.cfg";

/// The settings file lives next to the exe.
fn config_path() -> PathBuf {
    std::env::current_exe()
        .ok()
        .and_then(|exe| exe.parent().map(|dir| dir.join(CONFIG_FILE)))
        .unwrap_or_else(|| PathBuf::from(CONFIG_FILE))
}

fn show(lang: Lang, msg: Msg) {
    println!("{}", text(lang, msg));
}

fn prompt(s: &str) {
    print!("{s}");
    let _ = std::io::stdout().flush();
}

fn choose_language(lines: &Lines) -> Option<Lang> {
    prompt(&text(Lang::En, Msg::ChooseLanguage));
    Some(if lines.recv().ok()?.as_str() == "1" { Lang::En } else { Lang::ZhTw })
}

fn ask_number(lang: Lang, lines: &Lines, field: Field, default: f64, min: f64) -> Option<f64> {
    loop {
        prompt(&format!("\n{}: ", text(lang, Msg::Ask(field, &default.to_string()))));
        match parse_number(&lines.recv().ok()?, default, min) {
            Some(n) => return Some(n),
            None => show(lang, Msg::NumberError(min)),
        }
    }
}

fn ask_count(lang: Lang, lines: &Lines, field: Field, default: u64, min: u64) -> Option<u64> {
    loop {
        prompt(&format!("\n{}: ", text(lang, Msg::Ask(field, &default.to_string()))));
        match parse_count(&lines.recv().ok()?, default, min) {
            Some(n) => return Some(n),
            None => show(lang, Msg::WholeNumberError(min)),
        }
    }
}

/// Wait for a key. Prints a note and returns None on Esc.
fn pick_key(lang: Lang, ask: Msg) -> Option<u32> {
    show(lang, ask);
    let vk = win::wait_for_key();
    match vk {
        Some(vk) => show(lang, Msg::KeySelected(&win::key_name(vk))),
        None => show(lang, Msg::SetupCancelled),
    }
    vk
}

fn setup(lang: Lang, lines: &Lines) -> Option<Config> {
    show(lang, Msg::SetupTitle);
    let trigger_vk = pick_key(lang, Msg::PressStartKey)?;
    println!();
    let stop_vk = pick_key(lang, Msg::PressStopKey)?;
    if stop_vk == trigger_vk {
        show(lang, Msg::SameKeyError);
        return None;
    }

    // Enter keeps the default of each question. An empty line is the same as the default.
    let d = Timing::default();
    let a = |field, default, min| ask_number(lang, lines, field, default, min);
    let timing = Timing {
        countdown: a(Field::Countdown, d.countdown, engine::MIN_COUNTDOWN)?,
        countdown_offset: a(Field::CountdownOffset, d.countdown_offset, 0.0)?,
        interval: a(Field::Interval, d.interval, engine::MIN_INTERVAL)?,
        interval_offset: a(Field::IntervalOffset, d.interval_offset, 0.0)?,
        hold: a(Field::Hold, d.hold, engine::MIN_HOLD)?,
        hold_offset: a(Field::HoldOffset, d.hold_offset, 0.0)?,
        lead: a(Field::Lead, d.lead, 0.0)?,
        lead_offset: a(Field::LeadOffset, d.lead_offset, 0.0)?,
        repeat: a(Field::Repeat, d.repeat, 0.0)?,
        burst: ask_count(lang, lines, Field::Burst, d.burst, 0)?,
        rest: d.rest,
        rest_offset: d.rest_offset,
    };
    // The rest time only matters when it rests.
    let (rest, rest_offset) = if timing.burst > 0 {
        (ask_number(lang, lines, Field::Rest, d.rest, 0.0)?, ask_number(lang, lines, Field::RestOffset, d.rest_offset, 0.0)?)
    } else {
        (d.rest, d.rest_offset)
    };
    Some(Config { lang, trigger_vk, stop_vk, timing: Timing { rest, rest_offset, ..timing } })
}

fn save(cfg: &Config, path: &PathBuf) {
    match fs::write(path, cfg.to_text()) {
        Ok(()) => show(cfg.lang, Msg::SavedTo(&path.display().to_string())),
        Err(e) => show(cfg.lang, Msg::SaveFailed(&e.to_string())),
    }
}

fn print_summary(cfg: &Config) {
    let t = &cfg.timing;
    let secs = |s: f64, offset: f64| if offset > 0.0 { format!("{s}s (±{offset}s)") } else { format!("{s}s") };
    let repeat = match (cfg.lang, t.repeat > 0.0) {
        (Lang::ZhTw, true) => format!("每 {}s", t.repeat),
        (Lang::En, true) => format!("every {}s", t.repeat),
        (Lang::ZhTw, false) => "關閉".to_string(),
        (Lang::En, false) => "off".to_string(),
    };
    let rest = match (cfg.lang, t.burst) {
        (Lang::ZhTw, 0) => "不休息".to_string(),
        (Lang::En, 0) => "never".to_string(),
        (Lang::ZhTw, n) => format!("每 {n} 次休息 {}", secs(t.rest, t.rest_offset)),
        (Lang::En, n) => format!("{} after every {n} clicks", secs(t.rest, t.rest_offset)),
    };
    show(
        cfg.lang,
        Msg::Summary {
            start: &win::key_name(cfg.trigger_vk),
            stop: &win::key_name(cfg.stop_vk),
            countdown: &secs(t.countdown, t.countdown_offset),
            interval: &secs(t.interval, t.interval_offset),
            hold: &secs(t.hold, t.hold_offset),
            lead: &secs(t.lead, t.lead_offset),
            repeat: &repeat,
            rest: &rest,
        },
    );
}

/// Load the saved settings, or run the first-time setup. None when the input is closed.
fn load_or_setup(lines: &Lines, path: &PathBuf) -> Option<Config> {
    if let Some(cfg) = fs::read_to_string(path).ok().and_then(|t| Config::parse(&t)) {
        println!();
        show(cfg.lang, Msg::Title);
        show(cfg.lang, Msg::SavedSettings);
        print_summary(&cfg);
        prompt(&text(cfg.lang, Msg::UseOrSetup));
        if lines.recv().ok()?.eq_ignore_ascii_case("/setup") {
            if let Some(new) = setup(cfg.lang, lines) {
                save(&new, path);
                return Some(new);
            }
        }
        return Some(cfg);
    }
    let lang = choose_language(lines)?;
    println!();
    show(lang, Msg::Title);
    loop {
        if let Some(cfg) = setup(lang, lines) {
            save(&cfg, path);
            return Some(cfg);
        }
        show(lang, Msg::SetupCancelled);
    }
}

fn seed() -> u64 {
    let nanos = SystemTime::now().duration_since(UNIX_EPOCH).map(|d| d.as_nanos() as u64).unwrap_or(1);
    nanos ^ ((std::process::id() as u64) << 32)
}

fn show_ready(cfg: &Config) {
    println!();
    show(cfg.lang, Msg::Ready { start: &win::key_name(cfg.trigger_vk), stop: &win::key_name(cfg.stop_vk) });
}

pub fn run() {
    win::init();
    let lines = win::spawn_line_reader();
    let path = config_path();
    let Some(mut cfg) = load_or_setup(&lines, &path) else { return };

    let mut io = WinInput;
    let mut rng = XorShift::new(seed());
    let mut engine = Engine::new(cfg.timing.clone());
    let clock = Instant::now();
    let (mut was_start, mut was_stop) = (win::key_down(cfg.trigger_vk), win::key_down(cfg.stop_vk));
    let mut last_bar = f64::MIN;
    show_ready(&cfg);

    loop {
        let now = clock.elapsed().as_secs_f64();

        // Keys. Only the moment a key goes down counts, not holding it.
        let (is_start, is_stop) = (win::key_down(cfg.trigger_vk), win::key_down(cfg.stop_vk));
        if is_start && !was_start {
            if let Event::Started { total, offset } = engine.start(now, &mut io, &mut rng) {
                println!();
                show(cfg.lang, Msg::TimerStarted { total, offset });
                last_bar = f64::MIN;
            }
        }
        if is_stop && !was_stop && engine.stop(&mut io) {
            println!();
            show(cfg.lang, Msg::Stopped);
        }
        (was_start, was_stop) = (is_start, is_stop);

        // Typed commands.
        match lines.try_recv().as_deref() {
            Ok("/quit") | Err(TryRecvError::Disconnected) => break,
            Ok("/setup") => {
                engine.stop(&mut io);
                println!();
                if let Some(new) = setup(cfg.lang, &lines) {
                    save(&new, &path);
                    cfg = new;
                    engine = Engine::new(cfg.timing.clone());
                } else {
                    show(cfg.lang, Msg::SetupCancelled);
                }
                (was_start, was_stop) = (win::key_down(cfg.trigger_vk), win::key_down(cfg.stop_vk));
                show_ready(&cfg);
            }
            Ok("/lang") | Ok("/language") => {
                if let Some(lang) = choose_language(&lines) {
                    cfg.lang = lang;
                    save(&cfg, &path);
                    show(cfg.lang, Msg::LanguageChanged);
                    show_ready(&cfg);
                }
            }
            _ => {}
        }

        // The countdown and the clicks.
        if let Some(Event::TimeUp) = engine.tick(now, &mut io, &mut rng) {
            println!("\n");
            show(cfg.lang, Msg::TimeUp { stop: &win::key_name(cfg.stop_vk) });
        }
        if let Some((left, total)) = engine.remaining(now) {
            if now - last_bar >= 0.5 {
                last_bar = now;
                prompt(&format!("\r{} {}", engine::progress_line(left, total), text(cfg.lang, Msg::Remaining)));
            }
        }

        thread::sleep(Duration::from_millis(1));
    }

    engine.stop(&mut io);
    win::release_all();
    println!();
    show(cfg.lang, Msg::Bye);
}
