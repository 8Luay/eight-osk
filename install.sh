#!/bin/bash
# Install the Eight On-Screen Keyboard for the current user. Safe to run again to update.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
. ./common.sh

# --- checks -------------------------------------------------------------------
[ "$(id -u)" -ne 0 ] || die "run this as your normal user, not with sudo"
for tool in kwriteconfig6 kreadconfig6 kbuildsycoca6 dbus-send; do
    command -v "$tool" >/dev/null || die "'$tool' not found. This keyboard needs KDE Plasma 6."
done
[ -x /usr/bin/python3 ] || die "/usr/bin/python3 not found"
[ "${XDG_SESSION_TYPE:-wayland}" = wayland ] || warn "this is not a Wayland session; the keyboard only works on Plasma Wayland"

has_pyqt() { /usr/bin/python3 -c 'from PyQt6 import QtDBus, QtWidgets' 2>/dev/null; }
if ! has_pyqt; then
    if   command -v apt-get >/dev/null; then cmd=(sudo apt-get install python3-pyqt6)
    elif command -v dnf     >/dev/null; then cmd=(sudo dnf install python3-pyqt6)
    elif command -v pacman  >/dev/null; then cmd=(sudo pacman -S --needed python-pyqt6)
    elif command -v zypper  >/dev/null; then cmd=(sudo zypper install python3-PyQt6)
    else die "PyQt6 is missing. Install your distribution's PyQt6 package, then run this again."
    fi
    say "PyQt6 is missing. Installing it: ${cmd[*]}"
    "${cmd[@]}"
    has_pyqt || die "PyQt6 still can't be loaded by /usr/bin/python3"
fi

# --- files ----------------------------------------------------------------------
stop_keyboard
say "Installing to $LIBDIR"
mkdir -p "$LIBDIR" "$BINDIR" "$APPDIR"
install -m 644 src/osk.py src/emoji_panel.py src/xkblabels.py "$LIBDIR/"

esc() { printf '%s' "$1" | sed 's/[&|\\]/\\&/g'; }
fill() { sed -e "s|@LIBDIR@|$(esc "$LIBDIR")|g" -e "s|@BINDIR@|$(esc "$BINDIR")|g" "$1" > "$2"; }
fill src/toggle-onscreen-keyboard "$BINDIR/toggle-onscreen-keyboard"
chmod 755 "$BINDIR/toggle-onscreen-keyboard"
fill data/toggle-onscreen-keyboard.desktop "$APPDIR/toggle-onscreen-keyboard.desktop"
fill data/eight-osk-permission.desktop "$APPDIR/eight-osk-permission.desktop"
install -m 755 "$(readlink -f /usr/bin/python3)" "$LIBDIR/eight-osk"

# --- KWin window rule: keep the keyboard on top and never give it focus -----------
say "Adding the KWin window rule"
while read -r key value; do
    kwriteconfig6 --file kwinrulesrc --group "$RULE" --key "$key" "$value"
done <<'RULES'
Description On-screen keyboard: on top, never takes focus
wmclass toggle-onscreen-keyboard
wmclassmatch 1
wmclasscomplete false
above true
aboverule 2
acceptfocus false
acceptfocusrule 2
positionrule 4
sizerule 4
skippager true
skippagerrule 2
skipswitcher true
skipswitcherrule 2
skiptaskbar true
skiptaskbarrule 2
RULES
rules=$(rules_get)
case ",$rules," in
    *",$RULE,"*) ;;
    *) rules_set "${rules:+$rules,}$RULE" ;;
esac
reload_plasma

[ -d /usr/share/plasma/emoji ] || warn "Plasma's emoji list was not found, so the emoji page will be empty"
say "Done. Open \"On-Screen Keyboard\" from the application launcher."
echo "    To get a panel button, right-click it there and choose to add it to the panel."
