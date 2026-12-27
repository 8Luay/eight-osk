"""Emoji page for the on-screen keyboard.

Emoji list: Plasma's own emoji picker data (/usr/share/plasma/emoji/<lang>.dict).
Inserting: an app can't receive an emoji as a key press, so the emoji is put on the
clipboard through Klipper and pasted with Ctrl+V (Ctrl+Shift+V in terminals). The
previous clipboard text is put back afterwards.
"""
import os
import struct
import zlib

from PyQt6.QtCore import QSize, Qt, QTimer, pyqtClassInfo, pyqtSlot
from PyQt6.QtDBus import QDBusAbstractAdaptor, QDBusConnection, QDBusInterface
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (QAbstractItemView, QHBoxLayout, QListView, QListWidget, QListWidgetItem,
                             QPushButton, QVBoxLayout, QWidget)

DICT_DIR = "/usr/share/plasma/emoji"
RECENT_FILE = os.path.expanduser("~/.config/eight-osk-recent-emoji")
SERVICE = "local.EightOsk"
KWIN_SCRIPT_NAME = "eight-osk-focus"
# Plasma emoji categories (Unicode groups); 3 = skin-tone components, not shown.
CATEGORIES = [(0, "🕘", "Recent"), (1, "😀", "Smileys & emotion"), (2, "👋", "People & body"),
              (4, "🐵", "Animals & nature"), (5, "🍇", "Food & drink"), (6, "🌍", "Travel & places"),
              (7, "🎃", "Activities"), (8, "👓", "Objects"), (9, "🏧", "Symbols"), (10, "🏁", "Flags")]
TERMINALS = {"org.kde.konsole", "konsole", "kitty", "alacritty", "org.wezfurlong.wezterm", "foot", "footclient",
             "gnome-terminal-server", "org.gnome.console", "kgx", "com.mitchellh.ghostty", "xterm", "uxterm",
             "yakuake", "org.kde.yakuake", "terminator", "tilix", "com.gexperts.tilix", "urxvt", "st-256color",
             "org.codeberg.dnkl.foot", "ptyxis", "org.gnome.ptyxis", "warp", "tabby", "hyper", "rio", "cool-retro-term"}
SKIN_TONES = set(range(0x1F3FB, 0x1F400))
KEY_CTRL, KEY_SHIFT, KEY_V = 29, 42, 47


def load_emoji():
    """[(emoji, description, category)] from Plasma's emoji dictionary, skin-tone variants left out."""
    lang = (os.environ.get("LANG", "en").split(".")[0] or "en")
    for name in (lang, lang.split("_")[0], "en"):
        path = os.path.join(DICT_DIR, name + ".dict")
        if os.path.exists(path):
            break
    else:
        return []
    raw = open(path, "rb").read()
    d = zlib.decompress(raw[4:])  # qCompress: 4-byte size + zlib
    off = 0

    def u32():
        nonlocal off
        v = struct.unpack_from("<I", d, off)[0]
        off += 4
        return v

    def s():
        nonlocal off
        n = u32()
        v = d[off:off + n].decode("utf-8", "replace")
        off += n
        return v

    out = []
    for _ in range(u32()):
        e, desc, cat = s(), s(), u32()
        for _ in range(u32()):
            s()
        if cat != 3 and not any(ord(c) in SKIN_TONES for c in e):
            out.append((e, desc, cat))
    return out


@pyqtClassInfo("D-Bus Interface", SERVICE)
class FocusAdaptor(QDBusAbstractAdaptor):
    """Receives the active window's class from a small KWin script (the keyboard never gets focus itself)."""

    def __init__(self, panel):
        super().__init__(panel)
        self.panel = panel

    @pyqtSlot(str)
    def activeClass(self, cls):
        self.panel.active_class = cls.lower()


class EmojiPanel(QWidget):
    def __init__(self, parent, send_key, on_back):
        super().__init__(parent)
        self.send_key = send_key
        self.active_class = ""
        self.klipper = QDBusInterface("org.kde.klipper", "/klipper", "org.kde.klipper.klipper",
                                      QDBusConnection.sessionBus(), self)
        self.emoji = load_emoji()
        try:
            self.recent = [x for x in open(RECENT_FILE).read().split("\n") if x][:40]
        except OSError:
            self.recent = []

        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(4)
        tabs = QHBoxLayout()
        tabs.setSpacing(4)
        self.tab_buttons = []
        for cat, icon, name in CATEGORIES:
            b = QPushButton(icon, self)
            b.setToolTip(name)
            b.setCheckable(True)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.clicked.connect(lambda _=False, c=cat: self.show_category(c))
            tabs.addWidget(b)
            self.tab_buttons.append((cat, b))
        v.addLayout(tabs)

        self.list = QListWidget(self)
        self.list.setViewMode(QListView.ViewMode.IconMode)
        self.list.setResizeMode(QListView.ResizeMode.Adjust)
        self.list.setMovement(QListView.Movement.Static)
        self.list.setUniformItemSizes(True)
        self.list.setWrapping(True)
        self.list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.list.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.list.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.list.setFrameShape(QListWidget.Shape.NoFrame)
        self.list.setStyleSheet("QListWidget { background: transparent; } "
                                "QListWidget::item { border-radius: 3px; } "
                                "QListWidget::item:hover { background: rgba(255,255,255,30); }")
        self.list.itemClicked.connect(lambda it: self.insert(it.text()))
        v.addWidget(self.list, 1)

        bottom = QHBoxLayout()
        bottom.setSpacing(4)
        self.abc = QPushButton("ABC", self)
        self.abc.setToolTip("Back to the keyboard")
        self.abc.clicked.connect(on_back)
        self.space = QPushButton("", self)
        self.space.setObjectName("space")
        self.space.clicked.connect(lambda: self.send_key(57))
        self.back = QPushButton("⌫", self)
        self.back.setAutoRepeat(True)
        self.back.setAutoRepeatDelay(400)
        self.back.setAutoRepeatInterval(60)
        self.back.clicked.connect(lambda: self.send_key(14))
        self.enter = QPushButton("Enter", self)
        self.enter.clicked.connect(lambda: self.send_key(28))
        for b, stretch in ((self.abc, 2), (self.space, 8), (self.back, 2), (self.enter, 3)):
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            bottom.addWidget(b, stretch)
        v.addLayout(bottom)
        self.current = None
        self.show_category(0 if self.recent else 1)

    # ---- pages
    def show_category(self, cat):
        self.current = cat
        for c, b in self.tab_buttons:
            b.setChecked(c == cat)
        self.list.clear()
        items = self.recent if cat == 0 else [e for e, _, c in self.emoji if c == cat]
        names = {e: d for e, d, _ in self.emoji}
        for e in items:
            it = QListWidgetItem(e)
            it.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            it.setToolTip(names.get(e, ""))
            self.list.addItem(it)
        self.list.scrollToTop()

    def set_sizes(self, row_h, font):
        cell = max(28, int(row_h * 0.95))
        f = QFont(font)
        f.setPixelSize(max(14, int(cell * 0.62)))
        self.list.setFont(f)
        self.list.setGridSize(QSize(cell, cell))
        tf = QFont(font)
        tf.setPixelSize(max(12, int(row_h * 0.42)))
        for _, b in self.tab_buttons:
            b.setFont(tf)
            b.setFixedHeight(int(row_h * 0.85))
        kf = QFont(font)
        kf.setPixelSize(max(9, int(row_h * 0.34)))
        for b in (self.abc, self.space, self.back, self.enter):
            b.setFont(kf)
            b.setFixedHeight(int(row_h * 0.9))

    # ---- inserting
    def insert(self, e):
        prev = self.klipper.call("getClipboardContents")
        prev = prev.arguments()[0] if prev.arguments() else ""
        self.klipper.call("setClipboardContents", e)
        terminal = self.active_class in TERMINALS
        QTimer.singleShot(60, lambda: self.paste(terminal))
        if prev and prev != e:
            QTimer.singleShot(800, lambda: self.restore(prev, e))
        if e in self.recent:
            self.recent.remove(e)
        self.recent.insert(0, e)
        del self.recent[40:]
        try:
            with open(RECENT_FILE, "w") as fh:
                fh.write("\n".join(self.recent) + "\n")
        except OSError:
            pass

    def paste(self, terminal):
        mods = [KEY_CTRL, KEY_SHIFT] if terminal else [KEY_CTRL]
        self.send_key(KEY_V, mods)

    def restore(self, prev, mine):
        cur = self.klipper.call("getClipboardContents")
        cur = cur.arguments()[0] if cur.arguments() else ""
        if cur == mine:  # nothing else was copied meanwhile
            self.klipper.call("setClipboardContents", prev)


def start_focus_tracking(panel):
    """Register our D-Bus service and load a KWin script that reports the active window's class."""
    bus = QDBusConnection.sessionBus()
    panel._adaptor = FocusAdaptor(panel)
    bus.registerObject("/", panel)
    bus.registerService(SERVICE)
    path = os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), "eight-osk-focus.js")
    with open(path, "w") as fh:
        fh.write(f"""function send(w) {{
    callDBus("{SERVICE}", "/", "{SERVICE}", "activeClass", w ? String(w.resourceClass) : "");
}}
workspace.windowActivated.connect(send);
send(workspace.activeWindow);
""")
    scripting = QDBusInterface("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting", bus)
    scripting.call("unloadScript", KWIN_SCRIPT_NAME)
    r = scripting.call("loadScript", path, KWIN_SCRIPT_NAME)
    if r.arguments():
        sid = r.arguments()[0]
        QDBusInterface("org.kde.KWin", f"/Scripting/Script{sid}", "org.kde.kwin.Script", bus).call("run")


def stop_focus_tracking():
    QDBusInterface("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting",
                   QDBusConnection.sessionBus()).call("unloadScript", KWIN_SCRIPT_NAME)
