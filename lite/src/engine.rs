//! The countdown and the click rhythm. It makes no Windows calls, so tests run anywhere.
//!
//! Ctrl goes down once and stays down. Each click is its own left-button down and up.
//! On stop, the left button goes up first and Ctrl second, so the last click is still a Ctrl+click.

pub const MIN_COUNTDOWN: f64 = 0.1;
pub const MIN_INTERVAL: f64 = 0.01;
pub const MIN_HOLD: f64 = 0.01;
/// The shortest time between two repeated Ctrl key-downs.
pub const MIN_REPEAT: f64 = 0.01;
/// The default wait between pressing Ctrl and the first click. The game then sees Ctrl first.
pub const CTRL_LEAD: f64 = 0.05;

#[derive(Clone, Debug, PartialEq)]
pub struct Timing {
    pub countdown: f64,
    pub countdown_offset: f64,
    /// Seconds between two clicks.
    pub interval: f64,
    pub interval_offset: f64,
    /// Seconds the left button stays down in each click.
    pub hold: f64,
    pub hold_offset: f64,
    /// Seconds to wait after Ctrl goes down, before the first click. A slow computer needs more.
    pub lead: f64,
    pub lead_offset: f64,
    /// Seconds between repeated Ctrl key-downs while Ctrl is held. A held key on a real keyboard
    /// repeats its key-down. One key-down alone does not, and a game window that gets focus later
    /// then never sees Ctrl. 0 sends only one.
    pub repeat: f64,
    /// Clicks in a row before a rest. 0 means never rest.
    pub burst: u64,
    /// Seconds to rest after a group of clicks.
    pub rest: f64,
    pub rest_offset: f64,
}

impl Default for Timing {
    fn default() -> Self {
        Timing {
            countdown: 130.0,
            countdown_offset: 0.0,
            interval: 0.1,
            interval_offset: 0.0,
            hold: 0.03,
            hold_offset: 0.0,
            lead: CTRL_LEAD,
            lead_offset: 0.0,
            repeat: 0.03,
            burst: 0,
            rest: 1.0,
            rest_offset: 0.0,
        }
    }
}

/// What the engine sends to the keyboard, the mouse and the speaker.
pub trait Input {
    fn ctrl_down(&mut self);
    fn ctrl_up(&mut self);
    fn left_down(&mut self);
    fn left_up(&mut self);
    fn beep(&mut self);
}

/// A source of numbers from 0 up to (not including) 1.
pub trait Rng {
    fn unit(&mut self) -> f64;
}

pub struct XorShift(u64);

impl XorShift {
    pub fn new(seed: u64) -> Self {
        XorShift(seed | 1)
    }
}

impl Rng for XorShift {
    fn unit(&mut self) -> f64 {
        let mut x = self.0;
        x ^= x << 13;
        x ^= x >> 7;
        x ^= x << 17;
        self.0 = x;
        (x >> 11) as f64 / (1u64 << 53) as f64
    }
}

/// `base` plus a random value from -`offset` to +`offset`. Never below `min`.
pub fn jitter(base: f64, offset: f64, min: f64, rng: &mut impl Rng) -> f64 {
    (base + (rng.unit() * 2.0 - 1.0) * offset).max(min)
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Phase {
    Idle,
    Countdown { start: f64, end: f64 },
    /// Ctrl is down. The left button is up.
    Wait { next_at: f64, clicks: u64 },
    /// Ctrl is down. The left button is down.
    Held { release_at: f64, clicks: u64 },
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Event {
    /// `total` is the real countdown. `offset` is the random part inside it.
    Started { total: f64, offset: f64 },
    TimeUp,
}

pub struct Engine {
    timing: Timing,
    phase: Phase,
    /// When to send the next repeated Ctrl key-down.
    next_repeat: f64,
}

impl Engine {
    pub fn new(timing: Timing) -> Self {
        Engine { timing, phase: Phase::Idle, next_repeat: 0.0 }
    }

    #[cfg(test)]
    pub fn phase(&self) -> Phase {
        self.phase
    }

    /// Start the countdown. A run that is already going is released and restarted.
    pub fn start(&mut self, now: f64, io: &mut impl Input, rng: &mut impl Rng) -> Event {
        self.stop(io);
        let offset = (rng.unit() * 2.0 - 1.0) * self.timing.countdown_offset;
        let total = (self.timing.countdown + offset).max(MIN_COUNTDOWN);
        self.phase = Phase::Countdown { start: now, end: now + total };
        Event::Started { total, offset }
    }

    /// Stop everything. Returns true if something was running.
    pub fn stop(&mut self, io: &mut impl Input) -> bool {
        let was_running = self.phase != Phase::Idle;
        if let Phase::Held { .. } = self.phase {
            io.left_up();
        }
        if let Phase::Wait { .. } | Phase::Held { .. } = self.phase {
            io.ctrl_up();
        }
        self.phase = Phase::Idle;
        was_running
    }

    /// Run the next step if its time has come. Call this often.
    pub fn tick(&mut self, now: f64, io: &mut impl Input, rng: &mut impl Rng) -> Option<Event> {
        // Ctrl is down in Wait and in Held. Send its key-down again, as a held key does.
        if let Phase::Wait { .. } | Phase::Held { .. } = self.phase {
            if self.timing.repeat > 0.0 && now >= self.next_repeat {
                io.ctrl_down();
                self.next_repeat = now + self.timing.repeat.max(MIN_REPEAT);
            }
        }
        let t = &self.timing;
        match self.phase {
            Phase::Countdown { end, .. } if now >= end => {
                io.beep();
                io.ctrl_down();
                self.next_repeat = now + t.repeat.max(MIN_REPEAT);
                let lead = jitter(t.lead, t.lead_offset, 0.0, rng);
                self.phase = Phase::Wait { next_at: now + lead, clicks: 0 };
                Some(Event::TimeUp)
            }
            Phase::Wait { next_at, clicks } if now >= next_at => {
                io.left_down();
                let hold = jitter(t.hold, t.hold_offset, MIN_HOLD, rng);
                self.phase = Phase::Held { release_at: now + hold, clicks };
                None
            }
            Phase::Held { release_at, clicks } if now >= release_at => {
                io.left_up();
                let clicks = clicks + 1;
                let delay = if t.burst > 0 && clicks % t.burst == 0 {
                    jitter(t.rest, t.rest_offset, 0.0, rng)
                } else {
                    jitter(t.interval, t.interval_offset, MIN_INTERVAL, rng)
                };
                self.phase = Phase::Wait { next_at: now + delay, clicks };
                None
            }
            _ => None,
        }
    }

    /// While counting down: (seconds left, seconds in total).
    pub fn remaining(&self, now: f64) -> Option<(f64, f64)> {
        match self.phase {
            Phase::Countdown { start, end } => Some(((end - now).max(0.0), end - start)),
            _ => None,
        }
    }
}

/// `[█████░░░░░] 53.2% | 01:01`
pub fn progress_line(remaining: f64, total: f64) -> String {
    const WIDTH: usize = 30;
    let progress = if total > 0.0 { (1.0 - remaining / total).clamp(0.0, 1.0) } else { 1.0 };
    let filled = (WIDTH as f64 * progress) as usize;
    let secs = remaining.max(0.0) as u64;
    format!(
        "[{}{}] {:5.1}% | {:02}:{:02}",
        "█".repeat(filled),
        "░".repeat(WIDTH - filled),
        progress * 100.0,
        secs / 60,
        secs % 60
    )
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Records what the engine sends, with the time of each call.
    #[derive(Default)]
    struct Fake {
        now: f64,
        log: Vec<(f64, &'static str)>,
    }

    impl Fake {
        fn names(&self) -> Vec<&'static str> {
            self.log.iter().map(|e| e.1).collect()
        }
        fn times(&self, name: &str) -> Vec<f64> {
            self.log.iter().filter(|e| e.1 == name).map(|e| e.0).collect()
        }
    }

    impl Input for Fake {
        fn ctrl_down(&mut self) {
            self.log.push((self.now, "ctrl_down"));
        }
        fn ctrl_up(&mut self) {
            self.log.push((self.now, "ctrl_up"));
        }
        fn left_down(&mut self) {
            self.log.push((self.now, "left_down"));
        }
        fn left_up(&mut self) {
            self.log.push((self.now, "left_up"));
        }
        fn beep(&mut self) {
            self.log.push((self.now, "beep"));
        }
    }

    /// Always the middle of the range, so the random offset is zero.
    struct Mid;
    impl Rng for Mid {
        fn unit(&mut self) -> f64 {
            0.5
        }
    }

    fn timing(f: impl FnOnce(&mut Timing)) -> Timing {
        let mut t = Timing { countdown: 1.0, interval: 0.1, hold: 0.05, repeat: 0.0, ..Timing::default() };
        f(&mut t);
        t
    }

    /// Tick every millisecond up to `until`.
    fn run(e: &mut Engine, io: &mut Fake, rng: &mut impl Rng, until: f64) {
        while io.now < until {
            io.now += 0.001;
            e.tick(io.now, io, rng);
        }
    }

    #[test]
    fn nothing_happens_before_the_countdown_ends() {
        let mut io = Fake::default();
        let mut e = Engine::new(timing(|_| {}));
        e.start(0.0, &mut io, &mut Mid);
        run(&mut e, &mut io, &mut Mid, 0.99);
        assert!(io.log.is_empty());
    }

    #[test]
    fn ctrl_goes_down_once_and_clicks_pair_up() {
        let mut io = Fake::default();
        let mut e = Engine::new(timing(|_| {}));
        e.start(0.0, &mut io, &mut Mid);
        run(&mut e, &mut io, &mut Mid, 2.0);

        let names = io.names();
        assert_eq!(&names[..2], ["beep", "ctrl_down"]);
        assert_eq!(names.iter().filter(|n| **n == "ctrl_down").count(), 1);
        assert_eq!(names.iter().filter(|n| **n == "ctrl_up").count(), 0);
        // After the two first events: left_down, left_up, left_down, left_up ...
        let mouse: Vec<_> = names[2..].to_vec();
        assert!(mouse.len() >= 6);
        for pair in mouse.chunks(2).filter(|p| p.len() == 2) {
            assert_eq!(pair, ["left_down", "left_up"]);
        }
        // The first click comes after the Ctrl lead.
        let ctrl_at = io.times("ctrl_down")[0];
        assert!(io.times("left_down")[0] >= ctrl_at + CTRL_LEAD);
    }

    /// The times of the repeated Ctrl key-downs after the first one.
    fn ctrl_repeats(io: &Fake) -> Vec<f64> {
        io.times("ctrl_down").into_iter().skip(1).collect()
    }

    #[test]
    fn ctrl_down_repeats_while_clicking_and_waiting() {
        let mut io = Fake::default();
        let mut e = Engine::new(timing(|t| {
            t.repeat = 0.1;
            t.interval = 0.5; // long waits, so the repeats are the only Ctrl signals in them
        }));
        e.start(0.0, &mut io, &mut Mid);
        run(&mut e, &mut io, &mut Mid, 3.0); // Ctrl is down from 1.0 s on

        let times = io.times("ctrl_down");
        assert!(times.len() >= 18, "only {} Ctrl downs", times.len());
        let gaps: Vec<f64> = times.windows(2).map(|w| w[1] - w[0]).collect();
        assert!(gaps.iter().all(|g| *g <= 0.1 + 0.003), "gaps {gaps:?}");
        assert_eq!(io.times("ctrl_up").len(), 0); // repeating never releases Ctrl
    }

    #[test]
    fn no_repeat_means_one_ctrl_down() {
        let mut io = Fake::default();
        let mut e = Engine::new(timing(|t| t.repeat = 0.0));
        e.start(0.0, &mut io, &mut Mid);
        run(&mut e, &mut io, &mut Mid, 3.0);
        assert_eq!(io.times("ctrl_down").len(), 1);
    }

    #[test]
    fn nothing_repeats_before_the_countdown_ends_or_after_stop() {
        let mut io = Fake::default();
        let mut e = Engine::new(timing(|t| t.repeat = 0.05));
        e.start(0.0, &mut io, &mut Mid);
        run(&mut e, &mut io, &mut Mid, 0.99);
        assert!(io.log.is_empty()); // still counting down

        run(&mut e, &mut io, &mut Mid, 1.5);
        assert!(!ctrl_repeats(&io).is_empty());
        e.stop(&mut io);
        let before = io.log.len();
        run(&mut e, &mut io, &mut Mid, 2.5);
        assert_eq!(io.log.len(), before); // idle: no key-down after the stop
        assert_eq!(io.names().last(), Some(&"ctrl_up"));
    }

    #[test]
    fn a_tiny_repeat_is_raised_to_the_minimum() {
        let mut io = Fake::default();
        let mut e = Engine::new(timing(|t| t.repeat = 0.001));
        e.start(0.0, &mut io, &mut Mid);
        run(&mut e, &mut io, &mut Mid, 2.0); // one second with Ctrl down
        // At most one key-down every 10 ms: about 100. Without the minimum, about 1000.
        assert!(io.times("ctrl_down").len() <= 110, "{} key-downs", io.times("ctrl_down").len());
    }

    #[test]
    fn the_first_click_waits_for_the_set_lead() {
        let mut io = Fake::default();
        let mut e = Engine::new(timing(|t| t.lead = 0.4));
        e.start(0.0, &mut io, &mut Mid);
        run(&mut e, &mut io, &mut Mid, 2.0);

        let ctrl_at = io.times("ctrl_down")[0];
        let first = io.times("left_down")[0];
        assert!((0.4..=0.403).contains(&(first - ctrl_at)), "waited {}", first - ctrl_at);
    }

    #[test]
    fn a_lead_of_zero_clicks_at_once() {
        let mut io = Fake::default();
        let mut e = Engine::new(timing(|t| t.lead = 0.0));
        e.start(0.0, &mut io, &mut Mid);
        run(&mut e, &mut io, &mut Mid, 1.1);

        let ctrl_at = io.times("ctrl_down")[0];
        assert!(io.times("left_down")[0] - ctrl_at <= 0.003);
    }

    #[test]
    fn the_lead_offset_stays_inside_its_range() {
        let mut rng = XorShift::new(3);
        let mut waits = Vec::new();
        for _ in 0..60 {
            let mut io = Fake::default();
            let mut e = Engine::new(timing(|t| {
                t.countdown = 0.1;
                t.lead = 0.3;
                t.lead_offset = 0.2;
            }));
            e.start(0.0, &mut io, &mut rng);
            run(&mut e, &mut io, &mut rng, 1.0);
            waits.push(io.times("left_down")[0] - io.times("ctrl_down")[0]);
        }
        // The tick is 1 ms, so a wait can be a little longer than the random lead.
        assert!(waits.iter().all(|w| (0.1..=0.5 + 0.003).contains(w)), "waits {waits:?}");
        assert!(waits.iter().cloned().fold(f64::MAX, f64::min) < 0.2);
        assert!(waits.iter().cloned().fold(f64::MIN, f64::max) > 0.4);
    }

    #[test]
    fn stop_while_waiting_for_the_first_click_releases_ctrl_only() {
        let mut io = Fake::default();
        let mut e = Engine::new(timing(|t| t.lead = 5.0));
        e.start(0.0, &mut io, &mut Mid);
        run(&mut e, &mut io, &mut Mid, 1.5); // Ctrl is down. The first click is far away.
        assert!(matches!(e.phase(), Phase::Wait { clicks: 0, .. }));
        let before = io.log.len();

        e.stop(&mut io);
        assert_eq!(io.names()[before..], ["ctrl_up"]);
        assert!(io.times("left_down").is_empty());
    }

    #[test]
    fn the_left_button_is_held_for_the_hold_time() {
        let mut io = Fake::default();
        let mut e = Engine::new(timing(|t| t.hold = 0.2));
        e.start(0.0, &mut io, &mut Mid);
        run(&mut e, &mut io, &mut Mid, 3.0);

        for (down, up) in io.times("left_down").iter().zip(io.times("left_up")) {
            assert!(up - down >= 0.2, "held {}", up - down);
        }
    }

    #[test]
    fn the_time_between_clicks_follows_the_interval() {
        let mut io = Fake::default();
        let mut e = Engine::new(timing(|t| t.interval = 0.3));
        e.start(0.0, &mut io, &mut Mid);
        run(&mut e, &mut io, &mut Mid, 3.0);

        for (up, next_down) in io.times("left_up").iter().zip(io.times("left_down").iter().skip(1)) {
            assert!(next_down - up >= 0.3, "gap {}", next_down - up);
        }
    }

    #[test]
    fn rest_comes_after_every_burst() {
        let mut io = Fake::default();
        let mut e = Engine::new(timing(|t| {
            t.burst = 2;
            t.rest = 1.0;
            t.interval = 0.1;
        }));
        e.start(0.0, &mut io, &mut Mid);
        run(&mut e, &mut io, &mut Mid, 6.0);

        let ups = io.times("left_up");
        let downs = io.times("left_down");
        let gaps: Vec<f64> = ups.iter().zip(downs.iter().skip(1)).map(|(u, d)| d - u).collect();
        assert!(gaps.len() >= 5);
        // Clicks 1-2 | rest | 3-4 | rest | 5-6 ...
        for (i, gap) in gaps.iter().enumerate() {
            if (i + 1) % 2 == 0 {
                assert!(*gap >= 1.0, "gap {i} was {gap}");
            } else {
                assert!(*gap < 0.5, "gap {i} was {gap}");
            }
        }
    }

    #[test]
    fn the_rest_offset_stays_inside_its_range() {
        let mut io = Fake::default();
        let mut rng = XorShift::new(11);
        let mut e = Engine::new(timing(|t| {
            t.burst = 1; // a rest after every click
            t.rest = 1.0;
            t.rest_offset = 0.5;
            t.hold = 0.01;
        }));
        e.start(0.0, &mut io, &mut rng);
        run(&mut e, &mut io, &mut rng, 90.0);

        let ups = io.times("left_up");
        let downs = io.times("left_down");
        let gaps: Vec<f64> = ups.iter().zip(downs.iter().skip(1)).map(|(u, d)| d - u).collect();
        assert!(gaps.len() >= 40, "only {} gaps", gaps.len());
        // The tick is 1 ms, so a gap can be a little longer than the random rest.
        assert!(gaps.iter().all(|g| (0.5..=1.5 + 0.003).contains(g)), "gaps {gaps:?}");
        assert!(gaps.iter().cloned().fold(f64::MAX, f64::min) < 0.8);
        assert!(gaps.iter().cloned().fold(f64::MIN, f64::max) > 1.2);
    }

    #[test]
    fn rest_without_an_offset_is_exact() {
        let mut io = Fake::default();
        let mut e = Engine::new(timing(|t| {
            t.burst = 1;
            t.rest = 0.7;
        }));
        e.start(0.0, &mut io, &mut XorShift::new(5));
        run(&mut e, &mut io, &mut XorShift::new(5), 10.0);

        let ups = io.times("left_up");
        let downs = io.times("left_down");
        for (u, d) in ups.iter().zip(downs.iter().skip(1)) {
            assert!((0.7..=0.703).contains(&(d - u)), "gap {}", d - u);
        }
    }

    #[test]
    fn burst_zero_never_rests() {
        let mut io = Fake::default();
        let mut e = Engine::new(timing(|t| {
            t.burst = 0;
            t.rest = 5.0;
        }));
        e.start(0.0, &mut io, &mut Mid);
        run(&mut e, &mut io, &mut Mid, 3.0);
        assert!(io.times("left_down").len() > 10);
    }

    #[test]
    fn stop_during_a_hold_releases_the_button_before_ctrl() {
        let mut io = Fake::default();
        let mut e = Engine::new(timing(|t| t.hold = 0.5));
        e.start(0.0, &mut io, &mut Mid);
        run(&mut e, &mut io, &mut Mid, 1.2); // inside the first hold
        assert!(matches!(e.phase(), Phase::Held { .. }));

        assert!(e.stop(&mut io));
        let names = io.names();
        assert_eq!(&names[names.len() - 2..], ["left_up", "ctrl_up"]);
        assert_eq!(e.phase(), Phase::Idle);
    }

    #[test]
    fn stop_between_clicks_releases_only_ctrl() {
        let mut io = Fake::default();
        let mut e = Engine::new(timing(|t| t.interval = 1.0));
        e.start(0.0, &mut io, &mut Mid);
        run(&mut e, &mut io, &mut Mid, 1.3); // after the first click, in the wait
        assert!(matches!(e.phase(), Phase::Wait { .. }));
        let before = io.log.len();

        e.stop(&mut io);
        assert_eq!(io.names()[before..], ["ctrl_up"]);
    }

    #[test]
    fn stop_during_the_countdown_sends_nothing() {
        let mut io = Fake::default();
        let mut e = Engine::new(timing(|_| {}));
        e.start(0.0, &mut io, &mut Mid);
        assert!(e.stop(&mut io));
        assert!(io.log.is_empty());
        assert!(!e.stop(&mut io)); // nothing was running now
    }

    #[test]
    fn start_while_clicking_releases_in_order_and_counts_down_again() {
        let mut io = Fake::default();
        let mut e = Engine::new(timing(|t| t.hold = 0.5));
        e.start(0.0, &mut io, &mut Mid);
        run(&mut e, &mut io, &mut Mid, 1.2);
        let before = io.log.len();

        e.start(io.now, &mut io, &mut Mid);
        assert_eq!(io.names()[before..], ["left_up", "ctrl_up"]);
        assert!(matches!(e.phase(), Phase::Countdown { .. }));
    }

    #[test]
    fn the_countdown_offset_stays_inside_its_range() {
        let mut io = Fake::default();
        let mut rng = XorShift::new(42);
        let mut e = Engine::new(timing(|t| {
            t.countdown = 10.0;
            t.countdown_offset = 2.0;
        }));
        let mut seen = Vec::new();
        for _ in 0..300 {
            let Event::Started { total, offset } = e.start(0.0, &mut io, &mut rng) else { panic!() };
            assert!((8.0..=12.0).contains(&total), "total {total}");
            assert!((total - 10.0 - offset).abs() < 1e-9);
            seen.push(total);
        }
        assert!(seen.iter().cloned().fold(f64::MAX, f64::min) < 9.0);
        assert!(seen.iter().cloned().fold(f64::MIN, f64::max) > 11.0);
    }

    #[test]
    fn jitter_stays_inside_the_offset_and_above_the_minimum() {
        let mut rng = XorShift::new(7);
        let values: Vec<f64> = (0..500).map(|_| jitter(1.0, 0.2, 0.01, &mut rng)).collect();
        assert!(values.iter().all(|v| (0.8..=1.2).contains(v)));
        assert!(values.iter().cloned().fold(f64::MAX, f64::min) < 0.9);
        assert!(values.iter().cloned().fold(f64::MIN, f64::max) > 1.1);
        assert!(jitter(0.02, 0.5, 0.01, &mut rng) >= 0.01);
        assert_eq!(jitter(0.5, 0.0, 0.01, &mut rng), 0.5);
    }

    #[test]
    fn progress_line_shows_percent_and_time() {
        assert_eq!(progress_line(60.0, 120.0), format!("[{}{}]  50.0% | 01:00", "█".repeat(15), "░".repeat(15)));
        assert!(progress_line(0.0, 10.0).contains("100.0% | 00:00"));
        assert!(progress_line(5.0, 0.0).contains("100.0%")); // no divide by zero
    }
}
