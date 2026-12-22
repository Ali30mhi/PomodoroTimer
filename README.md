# PomodoroTimer

A clean, distraction-free Pomodoro timer for the desktop, built with Python and PySide6 (Qt).

## Features
- Focus / break rounds with a configurable number of rounds and durations
- Animated progress ring, tray icon with live progress, and alarm popup
- Optional background rain sounds during focus
- Daily summary, streaks, 7-day chart and history
- Phone-number sign-in (SMS code) to keep separate profiles on one computer
- Daily reminder if you haven't studied yet

## Install
```bash
pip install -r requirements.txt
python3 pomodoro.py
```

## Sign-in / SMS
Without any configuration the app runs in **demo mode**: no SMS is sent and the
code is shown inside the app.

For real SMS, create `~/.config/pomodoro/sms.json` (never commit it):

```json
{"provider": "kavenegar", "api_key": "YOUR_KEY", "template": "YOUR_TEMPLATE"}
```

or

```json
{"provider": "smsir", "api_key": "YOUR_KEY", "template_id": 123456, "param_name": "CODE"}
```

## Data
Your data is stored locally in your user folder (not in the project folder):
- Linux: `~/.local/share/pomodoro/`
- Windows: `%APPDATA%\Pomodoro\`
- macOS: `~/Library/Application Support/Pomodoro/`

Sign-in separates profiles; it does not encrypt data.

## Background sounds (optional)
Download rain sounds from [Mixkit](https://mixkit.co/free-sound-effects/rain/)
and place them next to `pomodoro.py` with these names:
`mixkit-long-rain-ambience-1247.wav`, `mixkit-light-rain-loop-1253.wav`,
`mixkit-light-rain-loop-2393.wav`, `mixkit-light-rain-looping-1249.wav`.

## Shortcuts
`Space` start/pause · `R` reset · `S` skip · `M` mute · `T` test alarm

## License

[MIT](LICENSE)
