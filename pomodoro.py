#!/usr/bin/env python3
import datetime
import hashlib
import hmac
import json
import math
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import wave
from array import array

from PySide6.QtCore import (QObject, QPointF, QPropertyAnimation, QRectF,
                            QRegularExpression, Qt, QTimer, QUrl, Signal)
from PySide6.QtGui import (QBrush, QColor, QConicalGradient, QFont, QIcon, QKeySequence,
                           QLinearGradient, QPainter, QPalette, QPen, QPixmap,
                           QRadialGradient, QRegularExpressionValidator, QShortcut)
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QComboBox, QDialog,
                               QFrame, QGridLayout, QHBoxLayout, QHeaderView,
                               QInputDialog, QLabel, QLineEdit, QMenu, QMessageBox,
                               QPushButton, QSpinBox, QStackedWidget, QSystemTrayIcon,
                               QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

try:
    from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer, QSoundEffect
    HAVE_AUDIO = True
except ImportError:
    HAVE_AUDIO = False

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))

# ---------- Settings ----------
DEFAULT_ROUNDS = 2
DEFAULT_FOCUS = 50           # minutes
DEFAULT_BREAK = 10           # minutes
AUTO_START_BREAK = True      # break starts automatically after each round
AUTO_START_FOCUS = False     # True = next round also starts automatically after a break

AMBIENT_FILES = {            # files next to this script; missing ones are hidden
    "Long rain":          os.path.join(SCRIPT_DIR, "mixkit-long-rain-ambience-1247.wav"),
    "Light rain A":       os.path.join(SCRIPT_DIR, "mixkit-light-rain-loop-1253.wav"),
    "Light rain B":       os.path.join(SCRIPT_DIR, "mixkit-light-rain-loop-2393.wav"),
    "Light rain looping": os.path.join(SCRIPT_DIR, "mixkit-light-rain-looping-1249.wav"),
}
AMBIENT_DEFAULT = "Long rain"
AMBIENT_VOLUME = 0.5         # background sound loudness, 0.0 - 1.0

ALARM_VOLUME = 1.0
ALARM_REPEAT_SECONDS = 4     # ring again every N seconds ...
ALARM_MAX_RINGS = 15         # ... until you close the popup

CLOSE_TO_TRAY = True         # closing the window keeps the app running in the tray
REMINDER_ENABLED = True      # "you haven't studied today" reminder (only while signed in)
REMINDER_TIME = "18:00"
REMINDER_REPEAT_MINUTES = 60 # 0 = only once per day

# SMS settings live OUTSIDE the repository. Never commit sms.json.
# Without sms.json the app runs in DEMO MODE: no SMS is sent and the code
# is shown inside the app. Create sms.json (kavenegar / smsir) for real SMS.
SMS_CONFIG = os.path.join(os.path.expanduser("~"), ".config", "pomodoro", "sms.json")
CODE_LENGTH = 6
CODE_TTL_SECONDS = 300       # code is valid for 5 minutes
CODE_RESEND_SECONDS = 60     # wait before requesting a new code (per number)
CODE_MAX_ATTEMPTS = 5        # wrong tries per code
MAX_FAILS_PER_HOUR = 10      # wrong tries per number per hour (across codes)
SMS_PER_PHONE_PER_HOUR = 5
SMS_GLOBAL_PER_HOUR = 10
MAX_RESPONSE_BYTES = 64 * 1024

NAME_MAX = 40
SUBJECT_MAX = 80


def _data_dir():
    home = os.path.expanduser("~")
    if sys.platform.startswith("win"):
        base = os.environ.get("APPDATA") or os.path.join(home, "AppData", "Roaming")
        return os.path.join(base, "Pomodoro")
    if sys.platform == "darwin":
        return os.path.join(home, "Library", "Application Support", "Pomodoro")
    base = os.environ.get("XDG_DATA_HOME", "")
    if not os.path.isabs(base):
        base = os.path.join(home, ".local", "share")
    return os.path.join(base, "pomodoro")


DATA_DIR = _data_dir()                       # private per-user folder, not the repo
DATA_FILE = os.path.join(DATA_DIR, "pomodoro_data.json")
LEGACY_DATA_FILE = os.path.join(SCRIPT_DIR, "pomodoro_data.json")

BG, FG, DIM, FIELD = "#161624", "#f2f2f7", "#8e8ea8", "#23233a"
COLORS = {"focus": "#ff6b6b", "break": "#4ade80", "done": "#fbbf24"}
LABELS = {"focus": "Focus", "break": "Break", "done": "Finished"}
FA_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
DATE_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")

QSS = """
QWidget#root {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #12121c, stop:1 #26263e);
}
QFrame#card {
    background: rgba(255, 255, 255, 10);
    border: 1px solid rgba(255, 255, 255, 24);
    border-radius: 24px;
}
QFrame#tile {
    background: rgba(255, 255, 255, 8);
    border: 1px solid rgba(255, 255, 255, 20);
    border-radius: 14px;
}
QLabel { color: #f2f2f7; background: transparent; }
QLabel#title { font-size: 34px; font-weight: 800; }
QLabel#title2 { font-size: 22px; font-weight: 800; }
QLabel#greet { font-size: 17px; color: #d0d0e0; }
QLabel#muted { color: #8e8ea8; font-size: 14px; }
QLabel#field { color: #b8b8cc; font-size: 14px; }
QLabel#round { font-size: 16px; font-weight: 600; }
QLabel#hint { color: #6c6c88; font-size: 12px; }
QLabel#section { font-size: 15px; font-weight: 700; }
QLabel#tileval { font-size: 20px; font-weight: 800; }
QLineEdit, QSpinBox, QComboBox {
    background: #23233a; border: 1px solid #36365a; border-radius: 10px;
    padding: 8px 10px; font-size: 15px; color: #f2f2f7;
    selection-background-color: #5b5bd6;
}
QLineEdit#code { font-size: 30px; font-weight: 800; padding: 10px; }
QLineEdit#phone { font-size: 20px; font-weight: 700; padding: 10px; }
QComboBox QLineEdit { border: none; padding: 0; background: transparent; }
QLineEdit:focus, QSpinBox:focus, QComboBox:focus { border: 1px solid #ff6b6b; }
QComboBox QAbstractItemView {
    background: #23233a; border: 1px solid #36365a; color: #f2f2f7;
    selection-background-color: #3a3a5c; outline: none; padding: 4px;
}
QPushButton {
    background: #2e2e48; color: #f2f2f7; border: none; border-radius: 12px;
    padding: 11px 18px; font-size: 15px; font-weight: 600;
}
QPushButton:hover { background: #3b3b5e; }
QPushButton:pressed { background: #26263e; }
QPushButton:disabled { background: #25253a; color: #6c6c88; }
QPushButton#primary {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #ff8a65, stop:1 #ff5c7a);
    color: #15151f; font-size: 16px; font-weight: 700;
}
QPushButton#primary:hover {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #ffa085, stop:1 #ff7590);
}
QPushButton#primary:disabled { background: #4a3a44; color: #8e7e88; }
QPushButton#link { background: transparent; color: #8e8ea8; font-size: 13px; padding: 4px; }
QPushButton#link:hover { color: #f2f2f7; }
QPushButton#link:disabled { color: #55556e; }
QTableWidget {
    background: #1b1b2c; alternate-background-color: #20203a; color: #f2f2f7;
    border: 1px solid #33334d; border-radius: 12px; font-size: 14px;
}
QTableWidget::item { padding: 6px; }
QTableWidget::item:selected { background: #3a3a5c; }
QHeaderView::section {
    background: #2a2a44; color: #f2f2f7; padding: 8px; border: none; font-weight: 700;
}
QScrollBar:vertical { background: transparent; width: 10px; margin: 4px; }
QScrollBar::handle:vertical { background: #3a3a5c; border-radius: 4px; min-height: 30px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QMenu {
    background: #23233a; color: #f2f2f7; border: 1px solid #36365a;
    padding: 6px; border-radius: 8px;
}
QMenu::item { padding: 6px 18px; border-radius: 6px; }
QMenu::item:selected { background: #3a3a5c; }
QMenu::separator { height: 1px; background: #36365a; margin: 4px 8px; }
"""


# ---------- Private file helpers ----------
def ensure_private_dir(path):
    os.makedirs(path, mode=0o700, exist_ok=True)
    if os.name == "posix":
        try:
            os.chmod(path, 0o700)
        except OSError:
            pass


def write_private_file(path, payload):
    """Atomically write bytes to path with owner-only permissions."""
    folder = os.path.dirname(path)
    ensure_private_dir(folder)
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".tmp-", suffix=".part")  # mode 0600
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(payload)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def migrate_legacy_data():
    """Move the old data file out of the source folder so it never gets committed."""
    if not os.path.isfile(LEGACY_DATA_FILE):
        return
    if os.path.exists(DATA_FILE):
        print(f"[Pomodoro] Warning: old data file still exists at {LEGACY_DATA_FILE}. "
              f"Data is now stored in {DATA_FILE}. Delete the old file and do not commit it.",
              file=sys.stderr)
        return
    try:
        ensure_private_dir(DATA_DIR)
        shutil.move(LEGACY_DATA_FILE, DATA_FILE)
        if os.name == "posix":
            os.chmod(DATA_FILE, 0o600)
        print(f"[Pomodoro] Data moved to {DATA_FILE}", file=sys.stderr)
    except OSError as e:
        print(f"[Pomodoro] Could not move old data file: {e}", file=sys.stderr)


def _quarantine(path):
    try:
        os.replace(path, f"{path}.corrupt-{int(time.time())}")
    except OSError:
        pass


# ---------- Storage ----------
def _opt_str(v):
    return v is None or isinstance(v, str)


def _valid_session(s):
    if not isinstance(s, dict):
        return False
    m = s.get("minutes")
    return (isinstance(s.get("date"), str) and DATE_RE.fullmatch(s["date"]) is not None
            and isinstance(m, int) and not isinstance(m, bool) and 0 < m <= 24 * 60
            and _opt_str(s.get("subject")) and _opt_str(s.get("account"))
            and _opt_str(s.get("user")) and _opt_str(s.get("time")))


def load_data():
    try:
        with open(DATA_FILE, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return {"sessions": []}
    except ValueError:                    # bad JSON or bad encoding: keep a backup
        _quarantine(DATA_FILE)
        return {"sessions": []}
    if not isinstance(data, dict):
        _quarantine(DATA_FILE)
        return {"sessions": []}
    sessions = data.get("sessions")
    data["sessions"] = ([s for s in sessions if _valid_session(s)]
                        if isinstance(sessions, list) else [])
    return data


def save_data(data):
    payload = json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")
    write_private_file(DATA_FILE, payload)


def get_setting(key, default):
    settings = load_data().get("settings")
    return settings.get(key, default) if isinstance(settings, dict) else default


def set_setting(key, value):
    data = load_data()
    if not isinstance(data.get("settings"), dict):
        data["settings"] = {}
    data["settings"][key] = value
    save_data(data)


def get_account(phone):
    accounts = load_data().get("accounts")
    acc = accounts.get(phone) if isinstance(accounts, dict) else None
    return acc if isinstance(acc, dict) else None


def has_any_account():
    accounts = load_data().get("accounts")
    return isinstance(accounts, dict) and len(accounts) > 0


def save_account(phone, name):
    data = load_data()
    if not isinstance(data.get("accounts"), dict):
        data["accounts"] = {}
    data["accounts"][phone] = {
        "name": name[:NAME_MAX],
        "created": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
    }
    save_data(data)


def account_sessions(account):
    return [s for s in load_data()["sessions"] if s.get("account") == account]


def save_session(account, name, subject, minutes):
    data = load_data()
    now = datetime.datetime.now()
    data["sessions"].append({
        "account": account, "user": name[:NAME_MAX], "subject": subject[:SUBJECT_MAX],
        "minutes": int(minutes),
        "date": now.strftime("%Y-%m-%d"), "time": now.strftime("%H:%M"),
    })
    save_data(data)


def has_unclaimed_sessions():
    return any(not s.get("account") for s in load_data()["sessions"])


def import_old_sessions(old_name, account):
    data = load_data()
    n = 0
    for s in data["sessions"]:
        if not s.get("account") and s.get("user") == old_name:
            s["account"] = account
            n += 1
    if n:
        save_data(data)
    return n


# ---------- OTP rate limiting (persists across restarts) ----------
def _otp_events(data, kind):
    otp = data.get("otp")
    events = otp.get(kind) if isinstance(otp, dict) else None
    if not isinstance(events, list):
        return []
    now = time.time()
    return [e for e in events
            if isinstance(e, list) and len(e) == 2 and isinstance(e[0], str)
            and isinstance(e[1], (int, float)) and 0 <= now - e[1] < 3600]


def otp_record(phone, kind):
    data = load_data()
    otp = data.get("otp") if isinstance(data.get("otp"), dict) else {}
    for k in ("sends", "fails"):
        otp[k] = _otp_events(data, k)
    otp[kind].append([phone, time.time()])
    data["otp"] = otp
    save_data(data)


def otp_fail_count(phone):
    return sum(1 for p, _ in _otp_events(load_data(), "fails") if p == phone)


def otp_block_reason(phone):
    data = load_data()
    sends = _otp_events(data, "sends")
    fails = _otp_events(data, "fails")
    if sum(1 for p, _ in fails if p == phone) >= MAX_FAILS_PER_HOUR:
        return "Too many wrong codes for this number. Please try again in an hour."
    mine = [t for p, t in sends if p == phone]
    if mine:
        wait = int(CODE_RESEND_SECONDS - (time.time() - max(mine))) + 1
        if wait > 0:
            return f"Please wait {wait} s before requesting a new code."
    if len(mine) >= SMS_PER_PHONE_PER_HOUR:
        return "Too many codes requested for this number. Please try again later."
    if len(sends) >= SMS_GLOBAL_PER_HOUR:
        return "Too many codes requested. Please try again later."
    return None


def today_str():
    return datetime.date.today().strftime("%Y-%m-%d")


def today_summary(account):
    today = [s for s in account_sessions(account) if s["date"] == today_str()]
    return len(today), sum(s["minutes"] for s in today)


def streak(account):
    dates = {s["date"] for s in account_sessions(account)}
    d = datetime.date.today()
    if d.strftime("%Y-%m-%d") not in dates:
        d -= datetime.timedelta(days=1)
    n = 0
    while d.strftime("%Y-%m-%d") in dates:
        n += 1
        d -= datetime.timedelta(days=1)
    return n


def fmt_minutes(m):
    h, mm = divmod(int(m), 60)
    return f"{h}h {mm}m" if h else f"{mm} min"


def fmt_short(m):
    h, mm = divmod(int(m), 60)
    if h and mm:
        return f"{h}h{mm:02d}"
    return f"{h}h" if h else f"{mm}m"


# ---------- Phone & SMS ----------
def normalize_phone(text):
    """Return an Iranian mobile number as 09xxxxxxxxx, or None if invalid."""
    t = text.translate(FA_DIGITS)
    t = re.sub(r"[\s\-()]", "", t)
    if t.startswith("+98"):
        t = "0" + t[3:]
    elif t.startswith("0098"):
        t = "0" + t[4:]
    elif t.startswith("98") and len(t) == 12:
        t = "0" + t[2:]
    elif t.startswith("9") and len(t) == 10:
        t = "0" + t
    # [0-9] instead of \d: \d also matches non-ASCII digits in Python
    return t if re.fullmatch(r"09[0-9]{9}", t) else None


def mask_phone(phone):
    return phone[:4] + "***" + phone[-4:]


def load_sms_config():
    if os.environ.get("POMODORO_SMS_TEST") == "1":
        return {"provider": "test"}
    try:
        st = os.stat(SMS_CONFIG)
    except FileNotFoundError:
        # No SMS configured: run in clearly-labelled demo mode (code shown in the app).
        return {"provider": "test"}
    if os.name == "posix" and st.st_mode & 0o077:
        try:
            os.chmod(SMS_CONFIG, 0o600)
        except OSError:
            raise ValueError(f"{SMS_CONFIG} is readable by other users. "
                             f"Run: chmod 600 {SMS_CONFIG}") from None
    with open(SMS_CONFIG, encoding="utf-8") as f:
        cfg = json.load(f)
    if not isinstance(cfg, dict):
        raise ValueError("sms.json must contain a JSON object")
    return cfg


def redact(text):
    """Remove the API key from any message shown to the user."""
    try:
        key = str(load_sms_config().get("api_key") or "")
    except Exception:
        key = ""
    if key:
        text = text.replace(key, "***").replace(urllib.parse.quote(key, safe=""), "***")
    return text


def _read_json(resp):
    raw = resp.read(MAX_RESPONSE_BYTES + 1)
    if len(raw) > MAX_RESPONSE_BYTES:
        raise ValueError("SMS service response too large")
    data = json.loads(raw.decode("utf-8"))
    if not isinstance(data, dict):
        raise ValueError("unexpected SMS service response")
    return data


def _require_str(cfg, key):
    v = cfg.get(key)
    if not isinstance(v, str) or not v:
        raise KeyError(key)
    return v


def send_sms_code(phone, code):
    """Send the code. Returns 'test' in demo/test mode, 'sent' otherwise."""
    cfg = load_sms_config()
    provider = str(cfg.get("provider", "")).lower()

    if provider == "test":
        print(f"[DEMO SMS] to {phone}: your Pomodoro code is {code}", flush=True)
        return "test"

    if provider == "kavenegar":
        api_key = _require_str(cfg, "api_key")
        query = urllib.parse.urlencode({"receptor": phone, "token": code,
                                        "template": _require_str(cfg, "template")})
        url = (f"https://api.kavenegar.com/v1/{urllib.parse.quote(api_key, safe='')}"
               f"/verify/lookup.json?{query}")
        with urllib.request.urlopen(url, timeout=20) as r:
            data = _read_json(r)
        ret = data.get("return") if isinstance(data.get("return"), dict) else {}
        if ret.get("status") != 200:
            raise RuntimeError(str(ret.get("message", "unknown error")))
        return "sent"

    if provider == "smsir":
        body = json.dumps({
            "mobile": phone,
            "templateId": int(cfg["template_id"]),
            "parameters": [{"name": str(cfg.get("param_name", "CODE")), "value": code}],
        }).encode("utf-8")
        req = urllib.request.Request(
            "https://api.sms.ir/v1/send/verify", data=body, method="POST",
            headers={"Content-Type": "application/json", "Accept": "text/plain",
                     "x-api-key": _require_str(cfg, "api_key")})
        with urllib.request.urlopen(req, timeout=20) as r:
            data = _read_json(r)
        if data.get("status") != 1:
            raise RuntimeError(str(data.get("message", "unknown error")))
        return "sent"

    raise ValueError(f"unknown provider '{provider}'")


class Sender(QObject):
    done = Signal(bool, str)


# ---------- Sound ----------
def make_chime(path):
    rate = 44100
    notes = [(0.00, 880.00), (0.20, 1108.73), (0.40, 1318.51), (0.65, 1760.00)]
    n = int(rate * 2.0)
    buf = [0.0] * n
    for start, f in notes:
        s0 = int(start * rate)
        w = 2 * math.pi * f
        for i in range(s0, n):
            t = (i - s0) / rate
            env = math.exp(-2.5 * t) * min(1.0, t / 0.005)
            buf[i] += env * (math.sin(w * t) + 0.5 * math.sin(2 * w * t)
                             + 0.25 * math.sin(3 * w * t))
    peak = max(abs(x) for x in buf) or 1.0
    data = array("h", (int(x * 32767 / peak) for x in buf))
    if sys.byteorder == "big":
        data.byteswap()
    with wave.open(path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(data.tobytes())


def chime_file():
    """Generate the chime in the private data folder (not a shared /tmp path)."""
    path = os.path.join(DATA_DIR, "chime.wav")
    if os.path.isfile(path) and not os.path.islink(path):
        return path
    ensure_private_dir(DATA_DIR)
    fd, tmp = tempfile.mkstemp(dir=DATA_DIR, prefix=".tmp-", suffix=".wav")
    os.close(fd)
    try:
        make_chime(tmp)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return path


def ambient_kinds():
    return ["Off"] + [k for k, p in AMBIENT_FILES.items() if os.path.exists(p)]


def notify(title, message, urgent=True):
    try:
        if sys.platform.startswith("linux") and shutil.which("notify-send"):
            subprocess.Popen(["notify-send", "-u", "critical" if urgent else "normal",
                              "-a", "Pomodoro", "-i", "alarm-clock", "--", title, message])
    except Exception:
        pass


def ring_icon(frac, color, running=True):
    pm = QPixmap(64, 64)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    rect = QRectF(8, 8, 48, 48)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QColor(255, 255, 255, 70), 9))
    p.drawEllipse(rect)
    if frac > 0.001:
        p.setPen(QPen(QColor(color), 9, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawArc(rect, 90 * 16, -int(360 * 16 * frac))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(color))
    if running:
        p.drawEllipse(QPointF(32, 32), 7, 7)
    else:
        p.drawRoundedRect(QRectF(24, 22, 6, 20), 2, 2)
        p.drawRoundedRect(QRectF(34, 22, 6, 20), 2, 2)
    p.end()
    return QIcon(pm)


class Audio:
    def __init__(self, parent):
        self.ok = HAVE_AUDIO
        self.current = None
        if not self.ok:
            return
        self.out = QAudioOutput(parent)
        self.out.setVolume(AMBIENT_VOLUME)
        self.player = QMediaPlayer(parent)
        self.player.setAudioOutput(self.out)
        self.player.setLoops(-1)
        self.fade = QPropertyAnimation(self.out, b"volume", parent)
        self.fade.setDuration(1500)
        self.chime = QSoundEffect(parent)
        try:
            self.chime.setSource(QUrl.fromLocalFile(chime_file()))
        except Exception:
            pass
        self.chime.setVolume(ALARM_VOLUME)

    def ambient_play(self, kind):
        if not self.ok:
            return
        path = AMBIENT_FILES.get(kind)
        if not path or not os.path.exists(path):
            self.ambient_stop()
            return
        if self.current != kind:
            self.player.stop()
            self.player.setSource(QUrl.fromLocalFile(path))
            self.current = kind
        if self.player.playbackState() != QMediaPlayer.PlaybackState.PlayingState:
            self.fade.stop()
            self.out.setVolume(0.0)
            self.player.play()
            self.fade.setStartValue(0.0)
            self.fade.setEndValue(AMBIENT_VOLUME)
            self.fade.start()

    def ambient_stop(self):
        if self.ok and self.player.playbackState() != QMediaPlayer.PlaybackState.StoppedState:
            self.fade.stop()
            self.player.stop()

    def ring(self):
        if self.ok and self.chime.status() != QSoundEffect.Status.Error:
            self.chime.play()
        else:
            QApplication.beep()

    def ring_stop(self):
        if self.ok:
            self.chime.stop()


# ---------- Widgets ----------
class Ring(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(300, 300)
        self.frac = 1.0
        self.color = QColor(COLORS["focus"])
        self.text = ""
        self.sub = ""

    def set_state(self, frac, color, text, sub):
        self.frac = max(0.0, min(1.0, frac))
        self.color = QColor(color)
        self.text, self.sub = text, sub
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        side = min(w, h) - 40
        rect = QRectF((w - side) / 2, (h - side) / 2, side, side)
        center = rect.center()
        thick = 16

        glow = QRadialGradient(center, side / 2 + 20)
        c1 = QColor(self.color)
        c1.setAlpha(55)
        c2 = QColor(self.color)
        c2.setAlpha(0)
        glow.setColorAt(0.0, c1)
        glow.setColorAt(1.0, c2)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(glow))
        p.drawEllipse(center, side / 2 + 20, side / 2 + 20)

        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(255, 255, 255, 22), thick))
        p.drawEllipse(rect)

        if self.frac > 0.001:
            grad = QConicalGradient(center, 90)
            grad.setColorAt(0.0, self.color.lighter(135))
            grad.setColorAt(1.0, self.color.darker(115))
            p.setPen(QPen(QBrush(grad), thick, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawArc(rect, 90 * 16, -int(360 * 16 * self.frac))
            ang = math.radians(90 - 360 * self.frac)
            r = side / 2
            dot = QPointF(center.x() + r * math.cos(ang), center.y() - r * math.sin(ang))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 255, 255))
            p.drawEllipse(dot, thick * 0.32, thick * 0.32)

        f = QFont(self.font())
        f.setPixelSize(int(side * 0.21))
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor(FG))
        p.drawText(QRectF(rect.x(), center.y() - side * 0.2, side, side * 0.3),
                   Qt.AlignmentFlag.AlignCenter, self.text)
        f2 = QFont(self.font())
        f2.setPixelSize(int(side * 0.065))
        f2.setBold(True)
        f2.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 3)
        p.setFont(f2)
        p.setPen(self.color)
        p.drawText(QRectF(rect.x(), center.y() + side * 0.12, side, side * 0.12),
                   Qt.AlignmentFlag.AlignCenter, self.sub.upper())
        p.end()


class WeekChart(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(200)
        self.days = []
        self.total = 0

    def set_data(self, sessions):
        today = datetime.date.today()
        days = [today - datetime.timedelta(days=i) for i in range(6, -1, -1)]
        totals = {d.strftime("%Y-%m-%d"): 0 for d in days}
        for s in sessions:
            if s["date"] in totals:
                totals[s["date"]] += s["minutes"]
        self.days = [(d.strftime("%a"), totals[d.strftime("%Y-%m-%d")], d == today) for d in days]
        self.total = sum(totals.values())
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        top, bottom, side = 26, 26, 8
        base = h - bottom
        full = base - top
        n = len(self.days) or 1
        slot = (w - 2 * side) / n
        bw = min(40.0, slot * 0.6)
        maxv = max([m for _, m, _ in self.days] + [60])
        f = QFont(self.font())
        f.setPixelSize(12)
        p.setFont(f)
        for i, (name, m, is_today) in enumerate(self.days):
            x = side + i * slot + (slot - bw) / 2
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 255, 255, 12))
            p.drawRoundedRect(QRectF(x, top, bw, full), 8, 8)
            if m > 0:
                bh = max(6.0, full * m / maxv)
                r = QRectF(x, base - bh, bw, bh)
                c = QColor(COLORS["focus"] if is_today else "#8b7cff")
                g = QLinearGradient(r.topLeft(), r.bottomLeft())
                g.setColorAt(0.0, c.lighter(125))
                g.setColorAt(1.0, c.darker(110))
                p.setBrush(QBrush(g))
                rad = min(8.0, bw / 2, bh / 2)
                p.drawRoundedRect(r, rad, rad)
                p.setPen(QColor(FG))
                p.drawText(QRectF(x - 14, base - bh - 20, bw + 28, 18),
                           Qt.AlignmentFlag.AlignCenter, fmt_short(m))
            p.setPen(QColor(FG if is_today else DIM))
            p.drawText(QRectF(x - 14, base + 4, bw + 28, 20),
                       Qt.AlignmentFlag.AlignCenter, name)
        p.end()


def label(text="", name=None, center=False):
    lbl = QLabel(text)
    lbl.setTextFormat(Qt.TextFormat.PlainText)   # never interpret user text as HTML
    if name:
        lbl.setObjectName(name)
    if center:
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
    return lbl


def card(name="card"):
    f = QFrame()
    f.setObjectName(name)
    return f


# ---------- App ----------
class App(QWidget):
    def __init__(self):
        super().__init__()
        self.setObjectName("root")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setWindowTitle("Pomodoro")
        self.setFixedSize(470, 780)
        self.idle_icon = ring_icon(1.0, COLORS["focus"])
        self.setWindowIcon(self.idle_icon)

        self.audio = Audio(self)
        self.popup = None
        self.stats_dialog = None
        self.rings = 0
        self.end_time = 0.0
        self.page = "login"
        self.account = None
        self.display_name = ""
        self.subject = ""
        self.rounds = DEFAULT_ROUNDS
        self.focus_min = DEFAULT_FOCUS
        self.break_min = DEFAULT_BREAK
        self.round = 1
        self.done_rounds = 0
        self.mode = "focus"
        self.remaining = 0.0
        self.ambient_choice = "Off"
        self.muted = False
        self.previewing = False
        self.really_quit = False
        self.last_reminder = None
        self.pending = None
        self.sending = False
        self._btn_mode = None
        self._tray_key = None
        self._tray_tip = None
        self._tray_hint_shown = False

        self.sender = Sender()
        self.sender.done.connect(self.on_send_done)

        self.tick_timer = QTimer(self)
        self.tick_timer.setInterval(50)
        self.tick_timer.timeout.connect(self.tick)
        self.ring_timer = QTimer(self)
        self.ring_timer.setInterval(ALARM_REPEAT_SECONDS * 1000)
        self.ring_timer.timeout.connect(self.ring)
        self.resend_timer = QTimer(self)
        self.resend_timer.setInterval(1000)
        self.resend_timer.timeout.connect(self.update_resend_btn)

        self.tray = None
        self.setup_tray()

        self.stack = QStackedWidget()
        self.login_page = self.build_login()
        self.setup_page = self.build_setup()
        self.timer_page = self.build_timer()
        for pg in (self.login_page, self.setup_page, self.timer_page):
            self.stack.addWidget(pg)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 18, 18, 18)
        lay.addWidget(self.stack)

        for key, fn in (("Space", self.toggle), ("R", self.reset), ("S", self.skip),
                        ("M", self.toggle_mute), ("T", self.test_alarm)):
            sc = QShortcut(QKeySequence(key), self)
            sc.activated.connect(lambda fn=fn: fn() if self.page == "timer" else None)
        for b in self.findChildren(QPushButton):
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        self.ambient_timer = QTimer(self)
        self.ambient_timer.setInterval(300)
        self.ambient_timer.timeout.connect(self.update_ambient)
        self.ambient_timer.start()

        self.reminder_timer = QTimer(self)
        self.reminder_timer.setInterval(30 * 1000)
        self.reminder_timer.timeout.connect(self.check_reminder)
        self.reminder_timer.start()

        self.show_login()

    # --- tray ---
    def setup_tray(self):
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        self.tray = QSystemTrayIcon(self.idle_icon, self)
        self.tray.setToolTip("Pomodoro")
        self.tray_menu = QMenu()
        self.tray_menu.addAction("Show / Hide").triggered.connect(self.toggle_window)
        self.tray_menu.addAction("Start / Pause").triggered.connect(
            lambda: self.toggle() if self.page == "timer" else self.show_window())
        self.tray_menu.addAction("Skip").triggered.connect(
            lambda: self.skip() if self.page == "timer" else None)
        self.tray_menu.addSeparator()
        self.tray_menu.addAction("Quit").triggered.connect(self.quit_app)
        self.tray.setContextMenu(self.tray_menu)
        self.tray.activated.connect(
            lambda reason: self.toggle_window()
            if reason == QSystemTrayIcon.ActivationReason.Trigger else None)
        self.tray.messageClicked.connect(self.show_window)
        self.tray.show()

    def update_tray(self):
        if not self.tray:
            return
        if self.page != "timer":
            key, tip = ("idle",), "Pomodoro"
            frac = 1.0
        else:
            frac = 1.0 if self.mode == "done" else self.remaining / self.duration()
            key = (self.mode, self.running, int(frac * 100))
            if self.mode == "done":
                tip = "Pomodoro - finished!"
            else:
                secs = math.ceil(self.remaining)
                state = "" if self.running else " (paused)"
                tip = (f"{LABELS[self.mode]} {secs // 60:02}:{secs % 60:02}{state}"
                       f" - Round {self.round}/{self.rounds}")
        if key != self._tray_key:
            self._tray_key = key
            if key == ("idle",):
                self.tray.setIcon(self.idle_icon)
            else:
                self.tray.setIcon(ring_icon(frac, COLORS[self.mode], self.running))
        if tip != self._tray_tip:
            self._tray_tip = tip
            self.tray.setToolTip(tip)

    def show_window(self):
        self.show()
        self.setWindowState(self.windowState() & ~Qt.WindowState.WindowMinimized)
        self.raise_()
        self.activateWindow()

    def toggle_window(self):
        if self.isVisible() and not self.isMinimized():
            self.hide()
        else:
            self.show_window()

    # --- reminder (no names shown) ---
    def check_reminder(self):
        if not REMINDER_ENABLED or not self.account or self.running:
            return
        try:
            hh, mm = map(int, REMINDER_TIME.split(":"))
        except ValueError:
            return
        now = datetime.datetime.now()
        if now.time() < datetime.time(hh, mm):
            return
        if today_summary(self.account)[0] > 0:
            return
        last = self.last_reminder
        if last is not None and last.date() == now.date():
            if REMINDER_REPEAT_MINUTES <= 0:
                return
            if (now - last).total_seconds() < REMINDER_REPEAT_MINUTES * 60:
                return
        self.last_reminder = now
        msg = "You haven't studied today yet. How about one round?"
        if self.tray:
            self.tray.showMessage("Pomodoro", msg, QSystemTrayIcon.MessageIcon.Information, 10000)
        else:
            notify("Pomodoro", msg, urgent=False)

    # --- login page ---
    def build_login(self):
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        c = card()
        v = QVBoxLayout(c)
        v.setContentsMargins(32, 44, 32, 30)
        v.setSpacing(12)
        v.addWidget(label("Pomodoro", "title", True))
        v.addWidget(label("Sign in with your phone number", "muted", True))
        v.addSpacing(30)

        self.login_stack = QStackedWidget()

        s1 = QWidget()
        l1 = QVBoxLayout(s1)
        l1.setContentsMargins(0, 0, 0, 0)
        l1.setSpacing(12)
        l1.addWidget(label("Mobile number", "field"))
        self.phone_edit = QLineEdit()
        self.phone_edit.setObjectName("phone")
        self.phone_edit.setPlaceholderText("09xx xxx xxxx")
        self.phone_edit.setMaxLength(20)
        self.phone_edit.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.phone_edit.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.phone_edit.returnPressed.connect(self.send_code)
        self.send_btn = QPushButton("Send code")
        self.send_btn.setObjectName("primary")
        self.send_btn.clicked.connect(self.send_code)
        l1.addWidget(self.phone_edit)
        l1.addWidget(self.send_btn)
        l1.addStretch(1)

        s2 = QWidget()
        l2 = QVBoxLayout(s2)
        l2.setContentsMargins(0, 0, 0, 0)
        l2.setSpacing(12)
        self.code_info = label("", "muted", True)
        self.code_info.setWordWrap(True)
        self.code_edit = QLineEdit()
        self.code_edit.setObjectName("code")
        self.code_edit.setMaxLength(CODE_LENGTH)
        self.code_edit.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.code_edit.setPlaceholderText(" ".join("•" * CODE_LENGTH))
        self.code_edit.setValidator(QRegularExpressionValidator(
            QRegularExpression(rf"[0-9]{{0,{CODE_LENGTH}}}")))
        self.code_edit.textChanged.connect(
            lambda t: self.verify_code() if len(t) == CODE_LENGTH else None)
        self.verify_btn = QPushButton("Verify")
        self.verify_btn.setObjectName("primary")
        self.verify_btn.clicked.connect(self.verify_code)
        links = QHBoxLayout()
        self.resend_btn = QPushButton("Resend code")
        self.resend_btn.setObjectName("link")
        self.resend_btn.clicked.connect(self.send_code)
        change_btn = QPushButton("Change number")
        change_btn.setObjectName("link")
        change_btn.clicked.connect(lambda: (self.login_stack.setCurrentIndex(0),
                                            self.set_login_status(""),
                                            self.phone_edit.setFocus()))
        links.addWidget(self.resend_btn)
        links.addStretch(1)
        links.addWidget(change_btn)
        l2.addWidget(self.code_info)
        l2.addWidget(self.code_edit)
        l2.addWidget(self.verify_btn)
        l2.addLayout(links)
        l2.addStretch(1)

        self.login_stack.addWidget(s1)
        self.login_stack.addWidget(s2)
        v.addWidget(self.login_stack)
        self.login_status = label("", None, True)
        self.login_status.setWordWrap(True)
        v.addWidget(self.login_status)
        v.addStretch(1)
        hint = label("Data is stored only on this computer. Sign-in separates\n"
                     "profiles; it does not encrypt your data.", "hint", True)
        hint.setWordWrap(True)
        v.addWidget(hint)
        outer.addWidget(c)
        return page

    def set_login_status(self, text, error=False):
        color = "#ff8a8a" if error else "#8e8ea8"
        self.login_status.setStyleSheet(f"color: {color}; font-size: 13px;")
        self.login_status.setText(text)

    def show_login(self):
        self.page = "login"
        self.previewing = False
        self.pending = None
        self.resend_timer.stop()
        self.phone_edit.clear()
        self.code_edit.blockSignals(True)
        self.code_edit.clear()
        self.code_edit.blockSignals(False)
        self.login_stack.setCurrentIndex(0)
        self.set_login_status("")
        self.stack.setCurrentWidget(self.login_page)
        self.setWindowTitle("Pomodoro")
        self.phone_edit.setFocus()
        self.update_tray()

    def send_code(self):
        if self.sending:
            return
        phone = normalize_phone(self.phone_edit.text())
        if not phone:
            self.login_stack.setCurrentIndex(0)
            self.set_login_status("Please enter a valid mobile number (09xxxxxxxxx).", error=True)
            return
        try:
            reason = otp_block_reason(phone)
            if reason:
                self.set_login_status(reason, error=True)
                return
            otp_record(phone, "sends")
        except OSError as e:
            self.set_login_status(f"Could not access app data:\n{e}", error=True)
            return
        code = f"{secrets.randbelow(10 ** CODE_LENGTH):0{CODE_LENGTH}d}"
        salt = secrets.token_bytes(16)
        now = time.monotonic()
        self.pending = {
            "phone": phone, "salt": salt,
            "hash": hashlib.sha256(salt + code.encode()).digest(),
            "expires": now + CODE_TTL_SECONDS,
            "resend_at": now + CODE_RESEND_SECONDS,
            "attempts": 0,
        }
        self.sending = True
        self.send_btn.setEnabled(False)
        self.resend_btn.setEnabled(False)
        self.set_login_status("Sending code...")
        threading.Thread(target=self._send_worker, args=(phone, code), daemon=True).start()

    def _send_worker(self, phone, code):
        try:
            mode = send_sms_code(phone, code)
            self.sender.done.emit(True, f"test:{code}" if mode == "test" else mode)
            return
        except urllib.error.HTTPError as e:
            detail = f"HTTP {e.code}"
            try:
                body = json.loads(e.read(MAX_RESPONSE_BYTES).decode("utf-8", "replace"))
                ret = body.get("return")
                detail = ((ret.get("message") if isinstance(ret, dict) else None)
                          or body.get("message") or detail)
            except Exception:
                pass
            msg = f"SMS service error: {detail}"
        except (KeyError, ValueError) as e:
            msg = f"SMS settings problem: {e}"
        except Exception as e:
            msg = f"{type(e).__name__}: {e}"
        self.sender.done.emit(False, redact(str(msg))[:300])

    def on_send_done(self, ok, info):
        self.sending = False
        self.send_btn.setEnabled(True)
        if ok and self.pending:
            self.login_stack.setCurrentIndex(1)
            masked = mask_phone(self.pending["phone"])
            mins = CODE_TTL_SECONDS // 60
            if info.startswith("test:"):
                self.code_info.setText(f"Enter the {CODE_LENGTH}-digit code for\n{masked}\n"
                                       f"It expires in {mins} minutes.")
                self.set_login_status(f"DEMO MODE (no SMS configured)\n"
                                      f"Your code: {info[5:]}")
            else:
                self.code_info.setText(f"We sent a {CODE_LENGTH}-digit code by SMS to\n"
                                       f"{masked}\nIt expires in {mins} minutes.")
                self.set_login_status("")
            self.code_edit.blockSignals(True)
            self.code_edit.clear()
            self.code_edit.blockSignals(False)
            self.code_edit.setFocus()
            self.resend_timer.start()
            self.update_resend_btn()
            return
        self.pending = None
        self.resend_btn.setEnabled(True)
        self.set_login_status(f"Could not send the SMS.\n{info}", error=True)

    def update_resend_btn(self):
        if not self.pending:
            self.resend_btn.setText("Resend code")
            self.resend_btn.setEnabled(not self.sending)
            self.resend_timer.stop()
            return
        left = int(self.pending["resend_at"] - time.monotonic()) + 1
        if left > 0:
            self.resend_btn.setText(f"Resend code ({left}s)")
            self.resend_btn.setEnabled(False)
        else:
            self.resend_btn.setText("Resend code")
            self.resend_btn.setEnabled(not self.sending)
            self.resend_timer.stop()

    def verify_code(self):
        p = self.pending
        code = self.code_edit.text().strip()
        if not p:
            self.set_login_status("Please request a new code.", error=True)
            return
        if len(code) != CODE_LENGTH or not code.isascii() or not code.isdigit():
            return
        if time.monotonic() > p["expires"]:
            self.pending = None
            self.update_resend_btn()
            self.set_login_status("This code has expired. Please request a new one.", error=True)
            return
        p["attempts"] += 1
        given = hashlib.sha256(p["salt"] + code.encode()).digest()
        if hmac.compare_digest(given, p["hash"]):
            phone = p["phone"]
            self.pending = None
            self.resend_timer.stop()
            self.login_success(phone)
            return
        try:
            otp_record(p["phone"], "fails")
            locked = otp_fail_count(p["phone"]) >= MAX_FAILS_PER_HOUR
        except OSError:
            locked = False
        left = CODE_MAX_ATTEMPTS - p["attempts"]
        self.code_edit.blockSignals(True)
        self.code_edit.clear()
        self.code_edit.blockSignals(False)
        if locked:
            self.pending = None
            self.update_resend_btn()
            self.set_login_status("Too many wrong codes for this number.\n"
                                  "Please try again in an hour.", error=True)
        elif left <= 0:
            self.pending = None
            self.update_resend_btn()
            self.set_login_status("Too many wrong attempts. Please request a new code.", error=True)
        else:
            self.set_login_status(f"Wrong code. {left} attempt(s) left.", error=True)

    def login_success(self, phone):
        self.account = phone
        if get_account(phone) is None:
            first_account = not has_any_account()
            name, ok = QInputDialog.getText(self, "Welcome!",
                                            "What should we call you? (optional)")
            save_account(phone, name.strip()[:NAME_MAX] if ok else "")
            # Legacy data has no owner proof, so only the first account may claim it.
            if first_account and has_unclaimed_sessions():
                old, ok = QInputDialog.getText(
                    self, "Import old data",
                    "If you used this app before (with a name),\n"
                    "type that exact name to move your old rounds to this account.\n"
                    "Leave empty to skip.")
                if ok and old.strip():
                    n = import_old_sessions(old.strip()[:NAME_MAX], phone)
                    QMessageBox.information(self, "Pomodoro", f"{n} old round(s) imported.")
        acc = get_account(phone) or {}
        name = acc.get("name")
        self.display_name = (name if isinstance(name, str) and name else "there")[:NAME_MAX]
        self.code_edit.blockSignals(True)
        self.code_edit.clear()
        self.code_edit.blockSignals(False)
        self.show_setup()

    def logout(self):
        if self.page == "timer" and self.mode != "done":
            ans = QMessageBox.question(self, "Pomodoro", "Stop the current plan and sign out?")
            if ans != QMessageBox.StandardButton.Yes:
                return
        self.dismiss()
        self.close_stats()
        self.tick_timer.stop()
        self.audio.ambient_stop()
        self.account = None
        self.display_name = ""
        self.subject = ""
        self.subject_edit.clear()
        self.show_login()

    # --- setup page ---
    def build_setup(self):
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        c = card()
        v = QVBoxLayout(c)
        v.setContentsMargins(28, 30, 28, 28)
        v.setSpacing(10)
        v.addWidget(label("Pomodoro", "title", True))
        self.greet_label = label("", "greet", True)
        v.addWidget(self.greet_label)
        acct_row = QHBoxLayout()
        acct_row.addStretch(1)
        self.acct_label = label("", "hint")
        acct_row.addWidget(self.acct_label)
        logout_btn = QPushButton("Log out")
        logout_btn.setObjectName("link")
        logout_btn.clicked.connect(self.logout)
        acct_row.addWidget(logout_btn)
        acct_row.addStretch(1)
        v.addLayout(acct_row)
        v.addSpacing(10)

        self.subject_edit = QLineEdit()
        self.subject_edit.setPlaceholderText("e.g. Math (optional)")
        self.subject_edit.setMaxLength(SUBJECT_MAX)
        self.rounds_spin = QSpinBox()
        self.rounds_spin.setRange(1, 20)
        self.rounds_spin.setValue(DEFAULT_ROUNDS)
        self.focus_spin = QSpinBox()
        self.focus_spin.setRange(1, 180)
        self.focus_spin.setValue(DEFAULT_FOCUS)
        self.focus_spin.setSuffix(" min")
        self.break_spin = QSpinBox()
        self.break_spin.setRange(1, 60)
        self.break_spin.setValue(DEFAULT_BREAK)
        self.break_spin.setSuffix(" min")

        self.sound_box = QComboBox()
        kinds = ambient_kinds()
        self.sound_box.addItems(kinds)
        saved = get_setting("ambient", AMBIENT_DEFAULT)
        if saved in kinds:
            self.sound_box.setCurrentText(saved)
        elif AMBIENT_DEFAULT in kinds:
            self.sound_box.setCurrentText(AMBIENT_DEFAULT)
        self.preview_btn = QPushButton("▶ Preview")
        self.preview_btn.clicked.connect(self.toggle_preview)
        sound_row = QHBoxLayout()
        sound_row.addWidget(self.sound_box, 1)
        sound_row.addWidget(self.preview_btn)

        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(12)
        rows = [("Subject", self.subject_edit), ("Rounds", self.rounds_spin),
                ("Focus", self.focus_spin), ("Break", self.break_spin)]
        for r, (text, w) in enumerate(rows):
            grid.addWidget(label(text, "field"), r, 0)
            grid.addWidget(w, r, 1)
        grid.addWidget(label("Sound", "field"), len(rows), 0)
        grid.addLayout(sound_row, len(rows), 1)
        grid.setColumnStretch(1, 1)
        v.addLayout(grid)
        v.addSpacing(6)

        self.setup_info = label("", "muted", True)
        v.addWidget(self.setup_info)
        v.addStretch(1)

        start = QPushButton("Start focusing")
        start.setObjectName("primary")
        start.clicked.connect(self.begin)
        stats = QPushButton("My statistics")
        stats.clicked.connect(self.show_stats)
        v.addWidget(start)
        v.addWidget(stats)
        if not HAVE_AUDIO:
            v.addWidget(label("QtMultimedia not available - no sound", "hint", True))

        self.subject_edit.returnPressed.connect(self.begin)
        outer.addWidget(c)
        return page

    def update_setup_info(self):
        if not self.account:
            self.setup_info.setText("")
            return
        r, m = today_summary(self.account)
        s = streak(self.account)
        parts = [f"Today: {fmt_minutes(m)}" if r else "Not studied today yet"]
        if s:
            parts.append(f"🔥 {s}-day streak")
        self.setup_info.setText("   ·   ".join(parts))

    def show_setup(self):
        self.page = "setup"
        self.previewing = False
        self.greet_label.setText(f"Hi {self.display_name} 👋")
        self.acct_label.setText(f"Signed in as {mask_phone(self.account)}  ·")
        self.update_setup_info()
        self.stack.setCurrentWidget(self.setup_page)
        self.setWindowTitle("Pomodoro")
        self.subject_edit.setFocus()
        self.update_tray()

    def toggle_preview(self):
        self.previewing = not self.previewing
        self.update_ambient()

    def begin(self):
        if not self.account:
            return
        self.subject = self.subject_edit.text().strip()[:SUBJECT_MAX]
        self.rounds = self.rounds_spin.value()
        self.focus_min = self.focus_spin.value()
        self.break_min = self.break_spin.value()
        self.round = 1
        self.done_rounds = 0
        self.mode = "focus"
        self.remaining = float(self.duration())

        self.previewing = False
        self.ambient_choice = self.sound_box.currentText()
        self.muted = False
        try:
            set_setting("ambient", self.ambient_choice)
        except OSError:
            pass

        self.page = "timer"
        self.stack.setCurrentWidget(self.timer_page)
        self.setFocus()
        self.update_today()
        self.update_sound_btn()
        self.start()

    # --- timer page ---
    def build_timer(self):
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        c = card()
        v = QVBoxLayout(c)
        v.setContentsMargins(24, 22, 24, 18)
        v.setSpacing(6)

        self.subject_label = label("", "muted", True)
        self.round_label = label("", "round", True)
        self.ring_widget = Ring()
        self.dots_label = label("", None, True)
        self.dots_label.setTextFormat(Qt.TextFormat.RichText)   # internal markup only
        v.addWidget(self.subject_label)
        v.addWidget(self.round_label)
        v.addWidget(self.ring_widget, 1)
        v.addWidget(self.dots_label)
        v.addSpacing(8)

        btns = QHBoxLayout()
        btns.setSpacing(10)
        self.start_btn = QPushButton("Pause")
        self.start_btn.clicked.connect(self.toggle)
        skip = QPushButton("Skip")
        skip.clicked.connect(self.skip)
        stop = QPushButton("Stop")
        stop.clicked.connect(self.stop)
        btns.addWidget(self.start_btn, 2)
        btns.addWidget(skip, 1)
        btns.addWidget(stop, 1)
        v.addLayout(btns)
        v.addSpacing(6)

        self.today_label = label("", "muted", True)
        self.sound_btn = QPushButton()
        self.sound_btn.setObjectName("link")
        self.sound_btn.clicked.connect(self.toggle_mute)
        v.addWidget(self.today_label)
        v.addWidget(self.sound_btn)
        v.addWidget(label("Space start/pause  ·  R reset  ·  S skip  ·  M mute  ·  T test",
                          "hint", True))
        outer.addWidget(c)
        return page

    def update_today(self):
        r, m = today_summary(self.account)
        s = streak(self.account)
        text = f"Today: {r} round(s)  ·  {fmt_minutes(m)}"
        if s:
            text += f"   ·   🔥 {s}-day streak"
        self.today_label.setText(text)

    def update_sound_btn(self):
        if self.ambient_choice == "Off":
            text = "Background sound: off"
        elif self.muted:
            text = f"♪ {self.ambient_choice} - muted (M)"
        else:
            text = f"♪ {self.ambient_choice} - playing (M to mute)"
        self.sound_btn.setText(text)

    def toggle_mute(self):
        if self.ambient_choice == "Off":
            return
        self.muted = not self.muted
        self.update_sound_btn()
        self.update_ambient()

    def test_alarm(self):
        self.alert("Test - can you hear me?")

    # --- background sound ---
    def update_ambient(self):
        want = False
        kind = "Off"
        if self.page == "setup":
            kind = self.sound_box.currentText()
            want = self.previewing and kind != "Off"
            self.preview_btn.setText("■ Stop" if self.previewing else "▶ Preview")
        elif self.page == "timer":
            kind = self.ambient_choice
            want = (self.running and self.mode == "focus" and kind != "Off"
                    and not self.muted and not self.ring_timer.isActive())
        if want:
            self.audio.ambient_play(kind)
        else:
            self.audio.ambient_stop()

    # --- timer logic ---
    def duration(self):
        return (self.focus_min if self.mode == "focus" else self.break_min) * 60

    @property
    def running(self):
        return self.tick_timer.isActive()

    def toggle(self):
        self.dismiss()
        if self.mode == "done":
            self.show_setup()
            return
        self.pause() if self.running else self.start()

    def start(self):
        if self.running or self.mode == "done":
            return
        self.end_time = time.monotonic() + self.remaining
        self.tick_timer.start()
        self.render()

    def pause(self):
        if not self.running:
            return
        self.tick_timer.stop()
        self.remaining = max(0.0, self.end_time - time.monotonic())
        self.render()
        self.update_ambient()

    def reset(self):
        self.dismiss()
        if self.mode == "done":
            return
        self.tick_timer.stop()
        self.remaining = float(self.duration())
        self.render()
        self.update_ambient()

    def skip(self):
        self.dismiss()
        if self.mode == "done":
            return
        self.tick_timer.stop()
        self.advance(completed=False)
        self.update_ambient()

    def stop(self):
        if self.mode != "done":
            ans = QMessageBox.question(self, "Pomodoro",
                                       "End this plan?\nCompleted rounds are already saved.")
            if ans != QMessageBox.StandardButton.Yes:
                return
        self.dismiss()
        self.tick_timer.stop()
        self.audio.ambient_stop()
        self.show_setup()

    def tick(self):
        self.remaining = max(0.0, self.end_time - time.monotonic())
        if self.remaining <= 0:
            self.tick_timer.stop()
            self.render()
            self.finish()
        else:
            self.render()

    def advance(self, completed):
        if self.mode == "focus":
            if completed:
                try:
                    save_session(self.account, self.display_name, self.subject, self.focus_min)
                except OSError as e:
                    QMessageBox.critical(self, "Pomodoro", f"Could not save data:\n{e}")
                self.done_rounds += 1
                self.update_today()
            if self.round >= self.rounds:
                self.mode = "done"
                self.remaining = 0.0
                self.render()
                return
            self.mode = "break"
        elif self.mode == "break":
            self.round += 1
            self.mode = "focus"
        self.remaining = float(self.duration())
        self.render()

    def finish(self):
        self.advance(completed=True)
        if self.mode == "done":
            total = self.done_rounds * self.focus_min
            msg = f"Well done!\n{self.done_rounds} round(s), {fmt_minutes(total)} saved."
        elif self.mode == "break":
            if AUTO_START_BREAK:
                self.start()
                msg = f"Round {self.round}/{self.rounds} done.\nBreak started!"
            else:
                msg = f"Round {self.round}/{self.rounds} done.\nTime for a break!"
        else:
            if AUTO_START_FOCUS:
                self.start()
            msg = f"Break is over.\nRound {self.round}/{self.rounds}!"
        self.alert(msg)

    # --- alarm ---
    def alert(self, message):
        self.dismiss()
        notify("Pomodoro", message.replace("\n", " "))
        self.show_window()
        self.show_popup(message)
        self.rings = 0
        self.ring()
        if self.rings < ALARM_MAX_RINGS:
            self.ring_timer.start()
        self.update_ambient()

    def ring(self):
        self.audio.ring()
        self.rings += 1
        if self.rings >= ALARM_MAX_RINGS:
            self.ring_timer.stop()

    def dismiss(self, start_next=False):
        self.ring_timer.stop()
        self.audio.ring_stop()
        if self.popup is not None:
            p = self.popup
            self.popup = None
            p.close()
        if start_next and self.mode != "done":
            self.start()

    def show_popup(self, message):
        color = COLORS[self.mode]
        d = QDialog(self)
        d.setWindowTitle("Pomodoro")
        d.setObjectName("root")
        d.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        d.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
        lay = QVBoxLayout(d)
        lay.setContentsMargins(34, 26, 34, 26)
        lay.setSpacing(12)
        icon = label("⏰", None, True)
        icon.setStyleSheet("font-size: 54px;")
        msg = label(message, None, True)
        msg.setWordWrap(True)
        msg.setStyleSheet(f"font-size: 18px; font-weight: 700; color: {color};")
        lay.addWidget(icon)
        lay.addWidget(msg)
        row = QHBoxLayout()
        if not self.running and self.mode != "done":
            b = QPushButton(f"Start {LABELS[self.mode]}")
            b.setObjectName("primary")
            b.clicked.connect(lambda: self.dismiss(True))
            row.addWidget(b)
        ok = QPushButton("OK")
        ok.clicked.connect(lambda: self.dismiss())
        ok.setDefault(True)
        row.addWidget(ok)
        lay.addLayout(row)
        d.rejected.connect(lambda: self.dismiss())
        d.setMinimumWidth(360)
        d.show()
        d.raise_()
        d.activateWindow()
        self.popup = d

    # --- statistics (only the signed-in account) ---
    def close_stats(self):
        d = self.stats_dialog
        self.stats_dialog = None
        if d is not None:
            try:
                d.close()
            except RuntimeError:      # already deleted by Qt
                pass

    def show_stats(self):
        if not self.account:
            return
        self.close_stats()
        sessions = account_sessions(self.account)
        d = QDialog(self)
        d.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        d.setWindowTitle("Pomodoro - My statistics")
        d.setObjectName("root")
        d.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.stats_dialog = d
        lay = QVBoxLayout(d)
        lay.setContentsMargins(20, 20, 20, 20)
        lay.setSpacing(12)
        lay.addWidget(label("My statistics", "title2"))
        if not sessions:
            lay.addWidget(label("No rounds saved yet - start your first one!", "muted", True))
            d.resize(460, 180)
            d.show()
            return
        d.resize(680, 760)

        today = today_str()
        week_start = (datetime.date.today() - datetime.timedelta(days=6)).strftime("%Y-%m-%d")
        t_today = sum(s["minutes"] for s in sessions if s["date"] == today)
        t_week = sum(s["minutes"] for s in sessions if s["date"] >= week_start)
        t_all = sum(s["minutes"] for s in sessions)
        st = streak(self.account)

        tiles = QHBoxLayout()
        tiles.setSpacing(10)
        for caption, value in (("Today", fmt_minutes(t_today)),
                               ("Last 7 days", fmt_minutes(t_week)),
                               ("All time", fmt_minutes(t_all)),
                               ("Streak", f"🔥 {st} days" if st else "-")):
            t = card("tile")
            tv = QVBoxLayout(t)
            tv.setContentsMargins(10, 10, 10, 10)
            tv.setSpacing(2)
            tv.addWidget(label(value, "tileval", True))
            tv.addWidget(label(caption, "muted", True))
            tiles.addWidget(t)
        lay.addLayout(tiles)

        chart = WeekChart()
        chart.set_data(sessions)
        lay.addWidget(label(f"Last 7 days:  {fmt_minutes(chart.total)}", "section"))
        lay.addWidget(chart)

        lay.addWidget(label("History", "section"))
        hist = QTableWidget(0, 4)
        hist.setHorizontalHeaderLabels(["Date", "Subject", "Rounds", "Total"])
        hist.verticalHeader().setVisible(False)
        hist.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        hist.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        hist.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        hist.setShowGrid(False)
        hist.setAlternatingRowColors(True)
        groups = {}
        for s in sessions:
            key = (s["date"], s.get("subject") or "", s["minutes"])
            groups[key] = groups.get(key, 0) + 1
        for (date, subj, mins), count in sorted(groups.items(), key=lambda kv: kv[0][0],
                                                reverse=True):
            r = hist.rowCount()
            hist.insertRow(r)
            for c, val in enumerate([date, subj or "-", f"{count} × {mins} min",
                                     fmt_minutes(count * mins)]):
                it = QTableWidgetItem(str(val))
                it.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                hist.setItem(r, c, it)
        lay.addWidget(hist, 1)
        d.show()

    # --- drawing ---
    def render(self):
        color = COLORS[self.mode]
        if self.mode == "done":
            text, frac = "Done", 1.0
        else:
            secs = math.ceil(self.remaining)
            text = f"{secs // 60:02}:{secs % 60:02}"
            frac = self.remaining / self.duration()
        self.ring_widget.set_state(frac, color, text, LABELS[self.mode])
        self.round_label.setText(f"Round {self.round} of {self.rounds}")
        self.subject_label.setText(self.subject)

        if self.rounds <= 12:
            done = f'<span style="color:{COLORS["focus"]}">' + "● " * self.done_rounds + "</span>"
            rest = '<span style="color:#44445e">' + "● " * (self.rounds - self.done_rounds) + "</span>"
            self.dots_label.setText(f'<span style="font-size:18px">{done}{rest}</span>')
        else:
            self.dots_label.setText(f"{self.done_rounds} / {self.rounds} done")

        if self._btn_mode != self.mode:
            self._btn_mode = self.mode
            hover = QColor(color).lighter(115).name()
            self.start_btn.setStyleSheet(
                f"QPushButton {{ background: {color}; color: #15151f; font-weight: 700; }}"
                f"QPushButton:hover {{ background: {hover}; }}")
        if self.mode == "done":
            self.start_btn.setText("New plan")
        else:
            self.start_btn.setText("Pause" if self.running else "Start")
        self.setWindowTitle(f"{text} - {LABELS[self.mode]}")
        self.update_tray()

    # --- closing ---
    def shutdown(self):
        self.dismiss()
        self.close_stats()
        self.tick_timer.stop()
        self.audio.ambient_stop()
        if self.tray:
            self.tray.hide()

    def quit_app(self):
        self.really_quit = True
        self.shutdown()
        QApplication.quit()

    def closeEvent(self, event):
        if self.tray and CLOSE_TO_TRAY and not self.really_quit and self.page == "timer":
            event.ignore()
            self.hide()
            if not self._tray_hint_shown:
                self._tray_hint_shown = True
                self.tray.showMessage(
                    "Pomodoro", "Still running in the tray. Right-click the icon -> Quit to exit.",
                    QSystemTrayIcon.MessageIcon.Information, 5000)
            return
        self.shutdown()
        event.accept()
        QApplication.quit()


def apply_theme(app):
    app.setStyle("Fusion")
    pal = QPalette()
    for role, col in {
        QPalette.ColorRole.Window: BG, QPalette.ColorRole.WindowText: FG,
        QPalette.ColorRole.Base: FIELD, QPalette.ColorRole.AlternateBase: "#20203a",
        QPalette.ColorRole.Text: FG, QPalette.ColorRole.Button: "#2e2e48",
        QPalette.ColorRole.ButtonText: FG, QPalette.ColorRole.Highlight: "#5b5bd6",
        QPalette.ColorRole.HighlightedText: "#ffffff", QPalette.ColorRole.ToolTipBase: FIELD,
        QPalette.ColorRole.ToolTipText: FG, QPalette.ColorRole.PlaceholderText: DIM,
    }.items():
        pal.setColor(role, QColor(col))
    app.setPalette(pal)
    app.setStyleSheet(QSS)


def main():
    migrate_legacy_data()
    app = QApplication(sys.argv)
    app.setApplicationName("Pomodoro")
    app.setQuitOnLastWindowClosed(False)
    apply_theme(app)
    w = App()
    app.setWindowIcon(w.idle_icon)
    w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()