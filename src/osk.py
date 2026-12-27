#!/usr/bin/env python3
"""Eight On-Screen Keyboard: a floating, movable, resizable keyboard for Plasma Wayland.

It is a normal window kept above other windows that never takes keyboard focus
(KWin rule "eight-osk" in ~/.config/kwinrulesrc), so key presses go to the app
you were typing in. Keys are sent through KWin's org_kde_kwin_fake_input
protocol, which KWin allows because eight-osk-permission.desktop lists it in
X-KDE-Wayland-Interfaces and its Exec is this folder's own interpreter copy
(the toggle-onscreen-keyboard script keeps that copy up to date).

Run it again to close it (the panel button toggles it).
"""
import os
import signal
import socket
import struct
import sys
import time
import unicodedata

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import xkblabels  # noqa: E402
import emoji_panel  # noqa: E402

from PyQt6.QtCore import QPoint, QRect, QRectF, QSocketNotifier, Qt, QTimer, pyqtSlot
from PyQt6.QtDBus import QDBusConnection, QDBusInterface, QDBusMessage
from PyQt6.QtGui import QColor, QFont, QGuiApplication, QPainter, QPalette
from PyQt6.QtWidgets import QApplication, QPushButton, QWidget

APP_ID = "toggle-onscreen-keyboard"
PIDFILE = os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), "eight-osk.pid")
SIZEFILE = os.path.expanduser("~/.config/eight-osk-size")  # "width height"; KWin remembers the position


# ---------------------------------------------------------------- Wayland fake input
class FakeInput:
    """Minimal Wayland client speaking org_kde_kwin_fake_input (keyboard_key, since v4)."""

    def __init__(self):
        self.sock = None
        self.notifier = None

    @staticmethod
    def _wl_str(s):
        b = s.encode() + b"\0"
        return struct.pack("<I", len(b)) + b + b"\0" * (-len(b) % 4)

    def _send(self, obj, opcode, payload=b""):
        self.sock.sendall(struct.pack("<II", obj, ((8 + len(payload)) << 16) | opcode) + payload)

    def _messages(self, buf):
        while len(buf) >= 8:
            obj, word = struct.unpack_from("<II", buf)
            size = word >> 16
            if size < 8 or len(buf) < size:
                break
            yield obj, word & 0xFFFF, buf[8:size]
            buf = buf[size:]
        self._rest = buf

    def connect(self):
        self.close()
        path = os.path.join(os.environ["XDG_RUNTIME_DIR"], os.environ.get("WAYLAND_DISPLAY", "wayland-0"))
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.connect(path)
        self._send(1, 1, struct.pack("<I", 2))  # wl_display.get_registry -> id 2
        self._send(1, 0, struct.pack("<I", 3))  # wl_display.sync -> callback id 3
        found, buf, done = None, b"", False
        while not done:
            data = self.sock.recv(65536)
            if not data:
                raise ConnectionError("Wayland connection closed")
            buf += data
            for obj, op, p in list(self._messages(buf)):
                if obj == 2 and op == 0:  # wl_registry.global(name, interface, version)
                    name, ln = struct.unpack_from("<II", p)
                    iface = p[8:8 + ln - 1].decode()
                    ver = struct.unpack_from("<I", p, 8 + ln + (-ln % 4))[0]
                    if iface == "org_kde_kwin_fake_input":
                        found = (name, ver)
                elif obj == 3 and op == 0:
                    done = True
                elif obj == 1 and op == 0:
                    raise ConnectionError("Wayland protocol error")
            buf = self._rest
        if not found or found[1] < 4:
            raise PermissionError("KWin did not offer org_kde_kwin_fake_input to this program")
        name, ver = found
        # wl_registry.bind(name, interface, version, new_id=4)
        self._send(2, 0, struct.pack("<I", name) + self._wl_str("org_kde_kwin_fake_input")
                   + struct.pack("<II", min(ver, 6), 4))
        self._send(4, 0, self._wl_str("On-Screen Keyboard") + self._wl_str("Typing from the on-screen keyboard"))
        self.sock.setblocking(False)
        self.notifier = QSocketNotifier(self.sock.fileno(), QSocketNotifier.Type.Read)
        self.notifier.activated.connect(self._drain)

    def _drain(self):
        try:
            if not self.sock.recv(65536):
                self.close()
        except BlockingIOError:
            pass
        except OSError:
            self.close()

    def close(self):
        if self.notifier:
            self.notifier.setEnabled(False)
            self.notifier = None
        if self.sock:
            self.sock.close()
            self.sock = None

    def key(self, code, pressed):
        for attempt in (0, 1):
            try:
                if self.sock is None:
                    self.connect()
                self._send(4, 10, struct.pack("<II", code, 1 if pressed else 0))  # keyboard_key
                return
            except (OSError, ConnectionError):
                self.close()
                if attempt:
                    raise


# ---------------------------------------------------------------- layout (physical keys, evdev keycodes)
# (kind, keycode, width in units, fixed label). kind: "char" = label from the active xkb layout,
# "key"/"repeat" = fixed label, "mod" = sticky modifier, "caps" = Caps Lock.
def ch(code, w=1.0):
    return ("char", code, w, "")


def build_rows(has86, has89, altgr):
    row0 = [ch(c) for c in (41, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13)] + [("repeat", 14, 2, "⌫")]
    row1 = [("key", 15, 1.5, "Tab")] + [ch(c) for c in range(16, 28)] + [ch(43, 1.5)]
    row2 = [("caps", 58, 1.75, "Caps")] + [ch(c) for c in range(30, 41)] + [("key", 28, 2.25, "Enter")]
    row3 = [("mod", 42, 1.0 if has89 else (1.25 if has86 else 2.25), "Shift")]
    if has86:
        row3.append(ch(86))   # extra ISO key left of Z (AZERTY, ABNT2)
    row3 += [ch(c) for c in range(44, 54)]
    row3.append(ch(89) if has89 else ("mod", 54, 0.75, "⇧"))  # ABNT2 has its own /? key here
    row3 += [("repeat", 103, 1, "↑"), ("repeat", 111, 1, "Del")]
    row4 = [("mod", 29, 1.25, "Ctrl"), ("mod", 125, 1, "Super"), ("mod", 56, 1, "Alt"), ("key", 1, 1, "Esc"),
            ("repeat", 57, 6.5, ""), ("mod", 100, 1.25, "AltGr" if altgr else "Alt"),
            ("repeat", 105, 1, "←"), ("repeat", 108, 1, "↓"), ("repeat", 106, 1, "→")]
    return [row0, row1, row2, row3, row4]


CHAR_KEYS = (41, *range(2, 14), *range(16, 28), 43, *range(30, 41), 86, *range(44, 54), 89)
SHIFTS = {42, 54}
UNITS = 15.0
BAR = 0.55      # drag bar height, in key rows
GAP = 4         # px between keys
EDGE = 8        # px resize border
FLAG_FOR = {"ara": "tn"}                       # Arabic AZERTY is shown with the Tunisian flag
LANG_FOR = {"us": "EN", "tn": "AR", "ara": "AR", "br": "PT"}


def flag(code):
    code = FLAG_FOR.get(code, code)
    if len(code) == 2 and code.isalpha():
        return "".join(chr(0x1F1E6 + ord(c) - 97) for c in code.lower())
    return ""


def read_kxkbrc():
    vals = {}
    try:
        group = None
        for line in open(os.path.expanduser("~/.config/kxkbrc")):
            line = line.strip()
            if line.startswith("["):
                group = line
            elif group == "[Layout]" and "=" in line:
                k, v = line.split("=", 1)
                vals[k.strip()] = v.strip()
    except OSError:
        pass
    # No layout chosen in System Settings: KWin falls back to these variables, then to "us".
    if not vals.get("LayoutList"):
        env = os.environ
        vals = {"LayoutList": env.get("XKB_DEFAULT_LAYOUT", ""), "VariantList": env.get("XKB_DEFAULT_VARIANT", ""),
                "Model": env.get("XKB_DEFAULT_MODEL", "")}
    layouts = (vals["LayoutList"] or "us").split(",")
    variants = vals.get("VariantList", "").split(",")
    variants += [""] * (len(layouts) - len(variants))
    return list(zip(layouts, variants)), vals.get("Model") or "pc105"


class Keyboard(QWidget):
    def __init__(self):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setWindowTitle("On-Screen Keyboard")
        self.setMouseTracking(True)
        self.setMinimumSize(420, 150)
        self.fake = FakeInput()
        self.latched = set()   # modifier keycodes held for the next key
        self.locked = set()    # modifier keycodes held until clicked again
        self.caps = False
        self.buttons = []      # (button, spec, row, x_units)
        self.shape = None
        self.bar_h = 20
        self.label_cache = {}
        self.emoji_mode = False
        self.cur = {}
        pal = QApplication.palette()
        win = pal.color(QPalette.ColorRole.Window)
        btn = pal.color(QPalette.ColorRole.Button)
        txt = pal.color(QPalette.ColorRole.ButtonText)
        hl = pal.color(QPalette.ColorRole.Highlight)
        dim = QColor(txt)
        dim.setAlpha(140)
        self.bg = win.darker(135)
        self.bar_text = txt
        self.setStyleSheet(f"""
            QPushButton {{ background: {btn.name()}; color: {txt.name()}; border: 1px solid {btn.lighter(125).name()};
                           border-radius: 3px; }}
            QPushButton:hover {{ background: {btn.lighter(120).name()}; }}
            QPushButton:pressed, QPushButton:checked {{ background: {hl.name()}; color: {pal.color(QPalette.ColorRole.HighlightedText).name()};
                                                        border-color: {hl.lighter(130).name()}; }}
            QPushButton#space {{ color: rgba({dim.red()},{dim.green()},{dim.blue()},{dim.alpha()}); }}
            QPushButton#close, QPushButton#layout {{ background: transparent; border: none; }}
            QPushButton#layout:hover {{ background: {btn.lighter(120).name()}; }}
            QPushButton#close:hover {{ background: #c0392b; }}
        """)
        self.layout_btn = QPushButton("", self)
        self.layout_btn.setObjectName("layout")
        self.layout_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.layout_btn.setToolTip("Switch keyboard layout")
        self.layout_btn.clicked.connect(self.next_layout)
        self.emoji_btn = QPushButton("😀", self)
        self.emoji_btn.setObjectName("layout")
        self.emoji_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.emoji_btn.setToolTip("Emoji")
        self.emoji_btn.setCheckable(True)
        self.emoji_btn.clicked.connect(self.toggle_emoji)
        self.emoji = emoji_panel.EmojiPanel(self, self.send_combo, self.toggle_emoji)
        self.emoji.hide()
        emoji_panel.start_focus_tracking(self.emoji)
        self.kbd = QDBusInterface("org.kde.keyboard", "/Layouts", "org.kde.KeyboardLayouts",
                                  QDBusConnection.sessionBus(), self)
        bus = QDBusConnection.sessionBus()
        bus.connect("org.kde.keyboard", "/Layouts", "org.kde.KeyboardLayouts", "layoutChanged", self.on_layout_signal)
        bus.connect("org.kde.keyboard", "/Layouts", "org.kde.KeyboardLayouts", "layoutListChanged",
                    self.on_layout_signal)
        self.close_btn = QPushButton("✕", self)
        self.close_btn.setObjectName("close")
        self.close_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.close_btn.setToolTip("Close the on-screen keyboard")
        self.close_btn.clicked.connect(QApplication.quit)
        self.last_mod_click = {}
        try:
            w, h = (int(v) for v in open(SIZEFILE).read().split())
        except (OSError, ValueError):
            w, h = 940, 330
        self.resize(w, h)
        self.save_timer = QTimer(self)
        self.save_timer.setSingleShot(True)
        self.save_timer.setInterval(500)
        self.save_timer.timeout.connect(self.save_size)
        self.apply_layout()

    # ---- typing
    def send(self, code, pressed):
        if os.environ.get("OSK_DEBUG"):
            print("send", code, pressed, file=sys.stderr, flush=True)
        try:
            self.fake.key(code, pressed)
        except Exception as e:  # noqa: BLE001
            print("on-screen keyboard: cannot send key:", e, file=sys.stderr)

    def send_combo(self, code, mods=()):
        for m in mods:
            self.send(m, True)
        self.send(code, True)
        self.send(code, False)
        for m in reversed(mods):
            self.send(m, False)

    def toggle_emoji(self):
        self.emoji_mode = not self.emoji_mode
        self.emoji_btn.setChecked(self.emoji_mode)
        for b, _, _, _ in self.buttons:
            b.setVisible(not self.emoji_mode)
        self.emoji.setVisible(self.emoji_mode)
        self.relayout()

    def tap(self, spec):
        if os.environ.get("OSK_DEBUG"):
            print("tap", spec, file=sys.stderr, flush=True)
        mods = sorted(self.latched | self.locked)
        for m in mods:
            self.send(m, True)
        self.send(spec[1], True)
        self.send(spec[1], False)
        for m in reversed(mods):
            self.send(m, False)
        if self.latched:
            self.latched.clear()
            self.refresh()

    def toggle_mod(self, spec, button):
        code = spec[1]
        if spec[0] == "caps":
            self.send(code, True)
            self.send(code, False)
            self.caps = not self.caps
        else:
            group = SHIFTS if code in SHIFTS else {code}
            t = time.monotonic()
            double = t - self.last_mod_click.get(code, 0) < 0.4
            self.last_mod_click[code] = t
            if double and (group & self.latched or group & self.locked):
                self.latched -= group
                self.locked |= {code}
            elif group & (self.latched | self.locked):
                self.latched -= group
                self.locked -= group
            else:
                self.latched |= {code}
        self.refresh()

    def refresh(self):
        held = self.latched | self.locked
        shift = bool(held & SHIFTS)
        altgr = 100 in held and self.cur.get("altgr", False)
        labels = self.cur.get("labels") or {}
        for b, spec, _, _ in self.buttons:
            kind, code = spec[0], spec[1]
            if kind == "mod":
                b.setChecked(bool(held & (SHIFTS if code in SHIFTS else {code})))
            elif kind == "caps":
                b.setChecked(self.caps)
            elif kind == "char":
                t = labels.get(code, {}).get((shift, altgr, self.caps), "")
                if t and unicodedata.combining(t[0]):
                    t = "◌" + t
                b.setText(t.replace("&", "&&"))

    # ---- keyboard layouts (follow the system layout, KWin /Layouts on D-Bus)
    def current_index(self):
        r = self.kbd.call("getLayout")
        try:
            return int(r.arguments()[0])
        except (IndexError, TypeError, ValueError):
            return 0

    def next_layout(self):
        self.kbd.call("switchToNextLayout")

    @pyqtSlot(QDBusMessage)
    def on_layout_signal(self, _msg):
        QTimer.singleShot(50, self.apply_layout)

    def apply_layout(self):
        layouts, model = read_kxkbrc()
        idx = self.current_index()
        lay, var = layouts[idx] if idx < len(layouts) else ("us", "")
        key = (lay, var, model)
        if key not in self.label_cache:
            self.label_cache[key] = xkblabels.labels(lay, var, model, CHAR_KEYS) or xkblabels.labels("us", "", model, CHAR_KEYS)
        labels = self.label_cache[key]
        base = lambda kc: labels.get(kc, {}).get((False, False, False), "")
        has86 = lay != "us" and bool(base(86))
        has89 = bool(base(89))
        altgr = any(labels[kc][(False, True, False)] not in ("", labels[kc][(False, False, False)]) for kc in CHAR_KEYS)
        self.cur = {"layout": lay, "labels": labels, "altgr": altgr}
        shape = (has86, has89, altgr)
        if shape != self.shape:
            self.build_buttons(build_rows(*shape))
            self.shape = shape
        for b, spec, _, _ in self.buttons:
            if spec[1] == 57:
                b.setText(labels.get("_name", ""))
        self.emoji.space.setText(labels.get("_name", ""))
        self.layout_btn.setText(f"{flag(lay)} {LANG_FOR.get(lay, lay.upper())}".strip())
        self.refresh()
        self.relayout()

    def build_buttons(self, rows):
        for b, _, _, _ in self.buttons:
            b.deleteLater()
        self.buttons = []
        for r, row in enumerate(rows):
            x = 0.0
            for spec in row:
                kind, code, width, text = spec
                b = QPushButton(text, self)
                b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
                if code == 57:
                    b.setObjectName("space")
                if kind in ("mod", "caps"):
                    b.setCheckable(True)
                    b.clicked.connect(lambda _=False, s=spec, bb=b: self.toggle_mod(s, bb))
                    if kind == "mod":
                        b.setToolTip("Click: next key only. Double-click: stay on.")
                else:
                    if kind == "repeat":
                        b.setAutoRepeat(True)
                        b.setAutoRepeatDelay(400)
                        b.setAutoRepeatInterval(60)
                    b.clicked.connect(lambda _=False, s=spec: self.tap(s))
                b.setVisible(not self.emoji_mode)
                self.buttons.append((b, spec, r, x))
                x += width

    # ---- layout
    def resizeEvent(self, ev):
        self.relayout()
        super().resizeEvent(ev)
        if self.isVisible():
            self.save_timer.start()

    def relayout(self):
        w, h = self.width(), self.height()
        rows = 5
        inner_w = w - 2 * EDGE
        row_h = (h - 2 * EDGE) / (rows + BAR)
        bar_h = row_h * BAR
        unit = inner_w / UNITS
        f = QFont(self.font())
        f.setPixelSize(max(9, int(row_h * 0.34)))
        for b, spec, r, x in self.buttons:
            rect = QRectF(EDGE + x * unit, EDGE + bar_h + r * row_h, spec[2] * unit, row_h)
            b.setGeometry(rect.adjusted(GAP / 2, GAP / 2, -GAP / 2, -GAP / 2).toRect())
            if spec[1] == 57:
                fs = QFont(f)
                fs.setPixelSize(max(8, int(row_h * 0.24)))
                b.setFont(fs)
            else:
                b.setFont(f)
        cs = int(bar_h)
        self.close_btn.setGeometry(w - EDGE - cs * 2, EDGE, cs * 2, cs)
        fc = QFont(self.font())
        fc.setPixelSize(max(8, int(cs * 0.6)))
        self.close_btn.setFont(fc)
        self.layout_btn.setGeometry(EDGE, EDGE, cs * 3, cs)
        self.layout_btn.setFont(fc)
        self.emoji_btn.setGeometry(EDGE + cs * 3 + 4, EDGE, int(cs * 1.6), cs)
        self.emoji_btn.setFont(fc)
        self.emoji.setGeometry(QRect(int(EDGE + GAP / 2), int(EDGE + bar_h + GAP / 2),
                                     int(inner_w - GAP), int(h - 2 * EDGE - bar_h - GAP)))
        self.emoji.set_sizes(row_h, f)
        self.bar_h = bar_h
        self.update()

    def save_size(self):
        try:
            with open(SIZEFILE, "w") as fh:
                fh.write(f"{self.width()} {self.height()}\n")
        except OSError:
            pass

    def paintEvent(self, ev):
        p = QPainter(self)
        p.fillRect(self.rect(), self.bg)
        # grip dots in the drag bar
        p.setPen(Qt.PenStyle.NoPen)
        c = QColor(self.bar_text)
        c.setAlpha(110)
        p.setBrush(c)
        cx, cy = self.width() / 2, EDGE + self.bar_h / 2
        for i in range(-3, 4):
            p.drawEllipse(QRectF(cx + i * 9 - 2, cy - 2, 4, 4))
        # resize corner hint
        p.setPen(c)
        for i in (4, 8, 12):
            p.drawLine(self.width() - 2, self.height() - 2 - i, self.width() - 2 - i, self.height() - 2)

    # ---- move / resize (frameless)
    def _edges(self, pos: QPoint):
        e = Qt.Edge(0)
        if pos.x() < EDGE:
            e |= Qt.Edge.LeftEdge
        if pos.x() > self.width() - EDGE:
            e |= Qt.Edge.RightEdge
        if pos.y() < EDGE:
            e |= Qt.Edge.TopEdge
        if pos.y() > self.height() - EDGE:
            e |= Qt.Edge.BottomEdge
        return e

    def mouseMoveEvent(self, ev):
        e = self._edges(ev.position().toPoint())
        L, R, T, B = Qt.Edge.LeftEdge, Qt.Edge.RightEdge, Qt.Edge.TopEdge, Qt.Edge.BottomEdge
        if e in (L | T, R | B):
            self.setCursor(Qt.CursorShape.SizeFDiagCursor)
        elif e in (R | T, L | B):
            self.setCursor(Qt.CursorShape.SizeBDiagCursor)
        elif e in (L, R):
            self.setCursor(Qt.CursorShape.SizeHorCursor)
        elif e in (T, B):
            self.setCursor(Qt.CursorShape.SizeVerCursor)
        elif ev.position().y() < EDGE + self.bar_h:
            self.setCursor(Qt.CursorShape.SizeAllCursor)
        else:
            self.unsetCursor()

    def mousePressEvent(self, ev):
        if os.environ.get("OSK_DEBUG"):
            print("winpress", ev.position(), file=sys.stderr, flush=True)
        if ev.button() != Qt.MouseButton.LeftButton:
            return
        e = self._edges(ev.position().toPoint())
        handle = self.windowHandle()
        if e != Qt.Edge(0):
            handle.startSystemResize(e)
        elif ev.position().y() < EDGE + self.bar_h:
            handle.startSystemMove()


def exe_of(pid):
    # " (deleted)" is added when the interpreter copy was refreshed while the keyboard was open
    return os.readlink(f"/proc/{pid}/exe").removesuffix(" (deleted)")


def toggle_existing():
    try:
        pid = int(open(PIDFILE).read().strip())
        if exe_of(pid) == exe_of("self") and pid != os.getpid():
            os.kill(pid, signal.SIGTERM)
            return True
    except (OSError, ValueError):
        pass
    return False


def main():
    if toggle_existing():
        return 0
    with open(PIDFILE, "w") as fh:
        fh.write(str(os.getpid()))
    QGuiApplication.setDesktopFileName(APP_ID)
    app = QApplication(sys.argv)
    app.setApplicationName(APP_ID)
    app.setQuitOnLastWindowClosed(True)
    signal.signal(signal.SIGTERM, lambda *_: app.quit())
    tick = QTimer()  # let Python see SIGTERM while Qt runs
    tick.start(300)
    tick.timeout.connect(lambda: None)
    kb = Keyboard()
    try:
        kb.fake.connect()
    except Exception as e:  # noqa: BLE001
        print("on-screen keyboard:", e, file=sys.stderr)
    kb.show()
    rc = app.exec()
    emoji_panel.stop_focus_tracking()
    try:
        if int(open(PIDFILE).read().strip()) == os.getpid():
            os.remove(PIDFILE)
    except (OSError, ValueError):
        pass
    return rc


if __name__ == "__main__":
    sys.exit(main())
