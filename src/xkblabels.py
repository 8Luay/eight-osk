"""Key labels for the on-screen keyboard, read from the real xkb layouts via libxkbcommon."""
import ctypes
import ctypes.util

_xkb = ctypes.CDLL(ctypes.util.find_library("xkbcommon") or "libxkbcommon.so.0")


class _RuleNames(ctypes.Structure):
    _fields_ = [(n, ctypes.c_char_p) for n in ("rules", "model", "layout", "variant", "options")]


_xkb.xkb_context_new.restype = ctypes.c_void_p
_xkb.xkb_context_new.argtypes = [ctypes.c_int]
_xkb.xkb_keymap_new_from_names.restype = ctypes.c_void_p
_xkb.xkb_keymap_new_from_names.argtypes = [ctypes.c_void_p, ctypes.POINTER(_RuleNames), ctypes.c_int]
_xkb.xkb_keymap_unref.argtypes = [ctypes.c_void_p]
_xkb.xkb_state_new.restype = ctypes.c_void_p
_xkb.xkb_state_new.argtypes = [ctypes.c_void_p]
_xkb.xkb_state_unref.argtypes = [ctypes.c_void_p]
_xkb.xkb_state_update_key.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int]
_xkb.xkb_state_key_get_one_sym.restype = ctypes.c_uint32
_xkb.xkb_state_key_get_one_sym.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
_xkb.xkb_keysym_to_utf8.argtypes = [ctypes.c_uint32, ctypes.c_char_p, ctypes.c_size_t]
_xkb.xkb_keysym_get_name.argtypes = [ctypes.c_uint32, ctypes.c_char_p, ctypes.c_size_t]
_xkb.xkb_keymap_layout_get_name.restype = ctypes.c_char_p
_xkb.xkb_keymap_layout_get_name.argtypes = [ctypes.c_void_p, ctypes.c_uint32]

_ctx = _xkb.xkb_context_new(0)  # default include paths, so custom layouts in ~/.config/xkb are found

DEAD = {"grave": "`", "acute": "´", "circumflex": "^", "tilde": "~", "diaeresis": "¨", "cedilla": "¸",
        "macron": "¯", "breve": "˘", "abovedot": "˙", "abovering": "˚", "doubleacute": "˝", "caron": "ˇ",
        "ogonek": "˛", "belowdot": "̣", "hook": "̉", "horn": "̛", "stroke": "/", "abovecomma": "̓",
        "abovereversedcomma": "̔", "iota": "ͅ", "voiced_sound": "゛", "semivoiced_sound": "゜"}

SHIFT, ALTGR, CAPS = 42, 100, 58  # evdev keycodes


def _label(sym):
    if sym == 0:
        return ""
    buf = ctypes.create_string_buffer(64)
    n = _xkb.xkb_keysym_to_utf8(sym, buf, 64)
    text = buf.value.decode("utf-8", "replace") if n > 0 else ""
    if text and text.isprintable() and not text.isspace():
        return text
    _xkb.xkb_keysym_get_name(sym, buf, 64)
    name = buf.value.decode()
    if name.startswith("dead_"):
        return DEAD.get(name[5:], "◌")
    return ""


def labels(layout, variant="", model="pc105", keycodes=()):
    """Return {keycode: {(shift, altgr, caps): label}, "_name": name} for one layout, or None if it fails."""
    names = _RuleNames(b"evdev", model.encode(), layout.encode(), (variant or "").encode(), b"")
    keymap = _xkb.xkb_keymap_new_from_names(_ctx, ctypes.byref(names), 0)
    if not keymap:
        return None
    out = {"_name": (_xkb.xkb_keymap_layout_get_name(keymap, 0) or b"").decode()}
    try:
        for shift in (False, True):
            for altgr in (False, True):
                for caps in (False, True):
                    st = _xkb.xkb_state_new(keymap)
                    if caps:
                        _xkb.xkb_state_update_key(st, CAPS + 8, 1)
                        _xkb.xkb_state_update_key(st, CAPS + 8, 0)
                    if shift:
                        _xkb.xkb_state_update_key(st, SHIFT + 8, 1)
                    if altgr:
                        _xkb.xkb_state_update_key(st, ALTGR + 8, 1)
                    for kc in keycodes:
                        out.setdefault(kc, {})[(shift, altgr, caps)] = _label(
                            _xkb.xkb_state_key_get_one_sym(st, kc + 8))
                    _xkb.xkb_state_unref(st)
    finally:
        _xkb.xkb_keymap_unref(keymap)
    return out
