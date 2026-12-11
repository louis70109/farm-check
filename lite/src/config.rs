//! The saved settings: a plain text file with one `name=value` per line.

use crate::engine::Timing;
use crate::i18n::Lang;

#[derive(Clone, Debug, PartialEq)]
pub struct Config {
    pub lang: Lang,
    /// Windows virtual-key codes.
    pub trigger_vk: u32,
    pub stop_vk: u32,
    pub timing: Timing,
}

impl Config {
    pub fn to_text(&self) -> String {
        let t = &self.timing;
        format!(
            "language={}\ntrigger_vk={}\nstop_vk={}\ncountdown={}\ncountdown_offset={}\ninterval={}\ninterval_offset={}\nhold={}\nhold_offset={}\nlead={}\nlead_offset={}\nrepeat={}\nburst={}\nrest={}\nrest_offset={}\n",
            self.lang.code(), self.trigger_vk, self.stop_vk, t.countdown, t.countdown_offset,
            t.interval, t.interval_offset, t.hold, t.hold_offset, t.lead, t.lead_offset, t.repeat, t.burst, t.rest, t.rest_offset
        )
    }

    /// None when the keys are missing or the same: the user must run the setup.
    /// A bad or missing number keeps its default.
    pub fn parse(text: &str) -> Option<Config> {
        let mut c = Config { lang: Lang::default(), trigger_vk: 0, stop_vk: 0, timing: Timing::default() };
        for line in text.lines() {
            let Some((key, value)) = line.trim().split_once('=') else { continue };
            let value = value.trim();
            let number = value.parse::<f64>().ok().filter(|n| n.is_finite() && *n >= 0.0);
            let whole = value.parse::<u64>().ok();
            let t = &mut c.timing;
            match (key.trim(), number, whole) {
                ("language", _, _) => c.lang = Lang::from_code(value).unwrap_or_default(),
                ("trigger_vk", _, Some(n)) => c.trigger_vk = n as u32,
                ("stop_vk", _, Some(n)) => c.stop_vk = n as u32,
                ("burst", _, Some(n)) => t.burst = n,
                ("countdown", Some(n), _) => t.countdown = n,
                ("countdown_offset", Some(n), _) => t.countdown_offset = n,
                ("interval", Some(n), _) => t.interval = n,
                ("interval_offset", Some(n), _) => t.interval_offset = n,
                ("hold", Some(n), _) => t.hold = n,
                ("hold_offset", Some(n), _) => t.hold_offset = n,
                ("lead", Some(n), _) => t.lead = n,
                ("lead_offset", Some(n), _) => t.lead_offset = n,
                ("repeat", Some(n), _) => t.repeat = n,
                ("rest", Some(n), _) => t.rest = n,
                ("rest_offset", Some(n), _) => t.rest_offset = n,
                _ => {}
            }
        }
        (c.trigger_vk != 0 && c.stop_vk != 0 && c.trigger_vk != c.stop_vk).then_some(c)
    }
}

/// Blank gives `default`. None when the text is not a number of at least `min`.
pub fn parse_number(raw: &str, default: f64, min: f64) -> Option<f64> {
    let raw = raw.trim();
    if raw.is_empty() {
        return Some(default);
    }
    raw.parse::<f64>().ok().filter(|n| n.is_finite() && *n >= min)
}

/// Blank gives `default`. None when the text is not a whole number of at least `min`.
pub fn parse_count(raw: &str, default: u64, min: u64) -> Option<u64> {
    let raw = raw.trim();
    if raw.is_empty() {
        return Some(default);
    }
    raw.parse::<u64>().ok().filter(|n| *n >= min)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn sample() -> Config {
        Config {
            lang: Lang::En,
            trigger_vk: 0x21,
            stop_vk: 0x22,
            timing: Timing {
                countdown: 45.5,
                countdown_offset: 2.0,
                interval: 0.12,
                interval_offset: 0.03,
                hold: 0.04,
                hold_offset: 0.01,
                lead: 0.2,
                lead_offset: 0.05,
                repeat: 0.04,
                burst: 20,
                rest: 2.5,
                rest_offset: 0.4,
            },
        }
    }

    #[test]
    fn a_saved_config_loads_back_the_same() {
        let c = sample();
        assert_eq!(Config::parse(&c.to_text()), Some(c));
    }

    #[test]
    fn missing_keys_need_a_setup() {
        assert_eq!(Config::parse(""), None);
        assert_eq!(Config::parse("language=en\ntrigger_vk=33\n"), None);
        assert_eq!(Config::parse("trigger_vk=33\nstop_vk=33\n"), None); // the same key twice
    }

    #[test]
    fn a_bad_number_keeps_its_default() {
        let c = Config::parse("trigger_vk=33\nstop_vk=34\ncountdown=abc\ninterval=-1\nhold=NaN\nburst=2.5\n").unwrap();
        assert_eq!(c.timing, Timing::default());
    }

    #[test]
    fn unknown_lines_and_spaces_are_fine() {
        let c = Config::parse("# note\n\nfuture_option = 1\n trigger_vk = 33 \nstop_vk=34\nlanguage=fr\n").unwrap();
        assert_eq!((c.trigger_vk, c.stop_vk), (33, 34));
        assert_eq!(c.lang, Lang::default()); // unknown language
    }

    #[test]
    fn numbers_from_the_keyboard() {
        assert_eq!(parse_number("", 0.1, 0.01), Some(0.1));
        assert_eq!(parse_number(" 0.5 ", 0.1, 0.01), Some(0.5));
        assert_eq!(parse_number("0.001", 0.1, 0.01), None); // below the minimum
        assert_eq!(parse_number("-1", 0.0, 0.0), None);
        assert_eq!(parse_number("abc", 0.1, 0.01), None);
        assert_eq!(parse_number("inf", 0.1, 0.01), None);
        assert_eq!(parse_number("NaN", 0.1, 0.01), None);
    }

    #[test]
    fn whole_numbers_from_the_keyboard() {
        assert_eq!(parse_count("", 0, 0), Some(0));
        assert_eq!(parse_count("20", 0, 0), Some(20));
        assert_eq!(parse_count("2.5", 0, 0), None);
        assert_eq!(parse_count("-1", 0, 0), None);
    }
}
