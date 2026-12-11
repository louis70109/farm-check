//! English and Traditional Chinese text.

#[derive(Clone, Copy, Debug, PartialEq, Default)]
pub enum Lang {
    En,
    #[default]
    ZhTw,
}

impl Lang {
    pub fn code(self) -> &'static str {
        match self {
            Lang::En => "en",
            Lang::ZhTw => "zh_TW",
        }
    }

    pub fn from_code(code: &str) -> Option<Lang> {
        match code {
            "en" => Some(Lang::En),
            "zh_TW" => Some(Lang::ZhTw),
            _ => None,
        }
    }
}

/// A setting that setup asks for.
#[derive(Clone, Copy)]
pub enum Field {
    Countdown,
    CountdownOffset,
    Interval,
    IntervalOffset,
    Hold,
    HoldOffset,
    Lead,
    LeadOffset,
    Repeat,
    Burst,
    Rest,
    RestOffset,
}

pub enum Msg<'a> {
    ChooseLanguage,
    Title,
    SavedSettings,
    /// start key, stop key, then the numbers as text
    Summary { start: &'a str, stop: &'a str, countdown: &'a str, interval: &'a str, hold: &'a str, lead: &'a str, repeat: &'a str, rest: &'a str },
    UseOrSetup,
    SetupTitle,
    PressStartKey,
    PressStopKey,
    KeySelected(&'a str),
    SameKeyError,
    SetupCancelled,
    Ask(Field, &'a str),
    NumberError(f64),
    WholeNumberError(u64),
    SavedTo(&'a str),
    SaveFailed(&'a str),
    Ready { start: &'a str, stop: &'a str },
    TimerStarted { total: f64, offset: f64 },
    Remaining,
    TimeUp { stop: &'a str },
    Stopped,
    LanguageChanged,
    Bye,
}

pub fn text(lang: Lang, msg: Msg) -> String {
    let zh = lang == Lang::ZhTw;
    match msg {
        Msg::ChooseLanguage => "Select language / 選擇語言\n  [1] English\n  [2] 繁體中文\nChoice (1-2): ".into(),
        Msg::Title => if zh { "=== ringer lite：倒數後按住 Ctrl 連點左鍵 ===" } else { "=== ringer lite: count down, then hold Ctrl and left-click ===" }.into(),
        Msg::SavedSettings => if zh { "已儲存的設定：" } else { "Saved settings:" }.into(),
        Msg::Summary { start, stop, countdown, interval, hold, lead, repeat, rest } => {
            if zh {
                format!("  開始/重置鍵：[{start}]\n  停止鍵：[{stop}]\n  倒數：{countdown}\n  點擊間隔：{interval}\n  左鍵按住：{hold}\n  Ctrl 按下後等待：{lead}\n  Ctrl 重複按下：{repeat}\n  休息：{rest}")
            } else {
                format!("  Start/reset key: [{start}]\n  Stop key: [{stop}]\n  Countdown: {countdown}\n  Time between clicks: {interval}\n  Left button held: {hold}\n  Wait after Ctrl goes down: {lead}\n  Ctrl key-down repeat: {repeat}\n  Rest: {rest}")
            }
        }
        Msg::UseOrSetup => if zh { "按 Enter 直接開始，或輸入 /setup 重新設定：" } else { "Press Enter to start, or type /setup to change the settings: " }.into(),
        Msg::SetupTitle => if zh { "=== 設定 ===" } else { "=== Setup ===" }.into(),
        Msg::PressStartKey => if zh { "請按下要用來「開始/重置」倒數的按鍵（Esc 取消，不能用 Ctrl）：" } else { "Press the key for START/RESET (Esc cancels, Ctrl is not allowed):" }.into(),
        Msg::PressStopKey => if zh { "請按下要用來「停止」的按鍵：" } else { "Press the key for STOP:" }.into(),
        Msg::KeySelected(name) => if zh { format!("  -> 已選擇：[{name}]") } else { format!("  -> Selected: [{name}]") },
        Msg::SameKeyError => if zh { "錯誤：開始鍵和停止鍵不能是同一個按鍵。請重新設定。" } else { "Error: the start key and the stop key must be different. Run the setup again." }.into(),
        Msg::SetupCancelled => if zh { "設定已取消。" } else { "Setup cancelled." }.into(),
        Msg::Ask(field, default) => {
            let name = match (field, zh) {
                (Field::Countdown, true) => "倒數秒數",
                (Field::Countdown, false) => "Seconds to count down",
                (Field::CountdownOffset, true) => "倒數的隨機偏移（±秒）",
                (Field::CountdownOffset, false) => "Random offset of the countdown (±seconds)",
                (Field::Interval, true) => "每次點擊之間的間隔秒數",
                (Field::Interval, false) => "Seconds between clicks",
                (Field::IntervalOffset, true) => "點擊間隔的隨機偏移（±秒）",
                (Field::IntervalOffset, false) => "Random offset of the time between clicks (±seconds)",
                (Field::Hold, true) => "每次點擊時，左鍵按住的秒數",
                (Field::Hold, false) => "Seconds to hold the left button down for each click",
                (Field::HoldOffset, true) => "左鍵按住時間的隨機偏移（±秒）",
                (Field::HoldOffset, false) => "Random offset of the hold time (±seconds)",
                (Field::Lead, true) => "按下 Ctrl 後，等幾秒才開始第一次點擊（電腦反應慢可調大）",
                (Field::Lead, false) => "Seconds to wait after Ctrl goes down, before the first click (raise it on a slow computer)",
                (Field::LeadOffset, true) => "Ctrl 等待時間的隨機偏移（±秒）",
                (Field::LeadOffset, false) => "Random offset of that wait (±seconds)",
                (Field::Repeat, true) => "Ctrl 按住期間，每隔幾秒重複送一次「按下」，像鍵盤長按（0 = 只送一次）",
                (Field::Repeat, false) => "Seconds between repeated Ctrl key-down signals while Ctrl is held, like a held keyboard key (0 = send only one)",
                (Field::Burst, true) => "連續點擊幾次後休息（0 = 不休息）",
                (Field::Burst, false) => "Rest after this many clicks in a row (0 = never rest)",
                (Field::Rest, true) => "每連點一輪後，休息的秒數",
                (Field::Rest, false) => "Seconds to rest after each group of clicks",
                (Field::RestOffset, true) => "休息時間的隨機偏移（±秒）",
                (Field::RestOffset, false) => "Random offset of the rest time (±seconds)",
            };
            if zh { format!("{name} [預設: {default}]") } else { format!("{name} [Default: {default}]") }
        }
        Msg::NumberError(min) => if zh { format!("錯誤：請輸入 {min} 以上的數字。") } else { format!("Error: Enter a number that is {min} or more.") },
        Msg::WholeNumberError(min) => if zh { format!("錯誤：請輸入 {min} 以上的整數。") } else { format!("Error: Enter a whole number that is {min} or more.") },
        Msg::SavedTo(path) => if zh { format!("設定已儲存到：{path}") } else { format!("Settings saved to: {path}") },
        Msg::SaveFailed(err) => if zh { format!("無法儲存設定：{err}。程式仍可使用，但下次啟動要重新設定。") } else { format!("Could not save the settings: {err}. The program still works, but you must set it up again next time.") },
        Msg::Ready { start, stop } => {
            if zh {
                format!("準備完成。按 [{start}] 開始倒數，按 [{stop}] 停止。\n指令：/setup 重新設定　/lang 切換語言　/quit 結束\n（連點期間 Ctrl 一直按著，請先按停止鍵再輸入指令。）")
            } else {
                format!("Ready. Press [{start}] to start the countdown and [{stop}] to stop.\nCommands: /setup change settings   /lang change language   /quit exit\n(Ctrl is held while it clicks. Press the stop key before you type a command.)")
            }
        }
        Msg::TimerStarted { total, offset } => if zh { format!("倒數開始：{total:.1} 秒（隨機偏移 {offset:+.1} 秒）") } else { format!("Timer started: {total:.1}s (random offset {offset:+.1}s)") },
        Msg::Remaining => if zh { "剩餘" } else { "remaining" }.into(),
        Msg::TimeUp { stop } => if zh { format!("時間到！正在按住 Ctrl 並在滑鼠目前位置連點左鍵。按 [{stop}] 停止。") } else { format!("Time's up! Holding Ctrl and left-clicking at the cursor. Press [{stop}] to stop.") },
        Msg::Stopped => if zh { "已停止。沒有任何按鍵被按住。" } else { "Stopped. Nothing is held down." }.into(),
        Msg::LanguageChanged => if zh { "語言已切換為繁體中文。" } else { "Language changed to English." }.into(),
        Msg::Bye => if zh { "已結束。" } else { "Bye." }.into(),
    }
}
