# Shared by install.sh and uninstall.sh (sourced, not run).
# shellcheck shell=bash disable=SC2034

LIBDIR="$HOME/.local/lib/eight-osk"
BINDIR="$HOME/.local/bin"
APPDIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
RULE=eight-osk

say()  { printf '\033[1m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[33mwarning:\033[0m %s\n' "$*" >&2; }
die()  { printf '\033[31merror:\033[0m %s\n' "$*" >&2; exit 1; }

rules_get() { kreadconfig6 --file kwinrulesrc --group General --key rules; }

# rules_set "a,b,c": store the list of KWin window rules and its count
rules_set() {
    if [ -n "$1" ]; then
        kwriteconfig6 --file kwinrulesrc --group General --key rules "$1"
        kwriteconfig6 --file kwinrulesrc --group General --key count "$(tr ',' '\n' <<<"$1" | grep -c .)"
    else
        kwriteconfig6 --file kwinrulesrc --group General --key rules --delete ""
        kwriteconfig6 --file kwinrulesrc --group General --key count 0
    fi
}

# Tell Plasma about new or removed launchers, and KWin about changed window rules
reload_plasma() {
    kbuildsycoca6 >/dev/null 2>&1 || true
    dbus-send --session --type=method_call --dest=org.kde.KWin /KWin org.kde.KWin.reconfigure 2>/dev/null \
        || warn "could not reach KWin; log out and back in to finish"
}

# Close the keyboard if it is open
stop_keyboard() {
    local pidfile="${XDG_RUNTIME_DIR:-/tmp}/eight-osk.pid" pid exe
    [ -r "$pidfile" ] || return 0
    pid=$(cat "$pidfile")
    exe=$(readlink "/proc/$pid/exe" 2>/dev/null) || return 0
    if [ "${exe% (deleted)}" = "$LIBDIR/eight-osk" ]; then kill "$pid" 2>/dev/null || true; fi
}
