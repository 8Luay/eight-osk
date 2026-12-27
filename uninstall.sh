#!/bin/bash
# Remove the Eight On-Screen Keyboard. Add --purge to also remove its saved size and recent emoji.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
. ./common.sh
[ "$(id -u)" -ne 0 ] || die "run this as your normal user, not with sudo"

stop_keyboard
say "Removing files"
rm -f "$BINDIR/toggle-onscreen-keyboard" \
      "$APPDIR/toggle-onscreen-keyboard.desktop" "$APPDIR/eight-osk-permission.desktop"
rm -f "$LIBDIR"/{osk.py,emoji_panel.py,xkblabels.py,eight-osk}
rm -rf "$LIBDIR/__pycache__"
rmdir "$LIBDIR" 2>/dev/null || true

say "Removing the KWin window rule"
for key in Description wmclass wmclassmatch wmclasscomplete above aboverule acceptfocus acceptfocusrule \
           position positionrule size sizerule skippager skippagerrule skipswitcher skipswitcherrule \
           skiptaskbar skiptaskbarrule; do
    kwriteconfig6 --file kwinrulesrc --group "$RULE" --key "$key" --delete ""
done
rules_set "$(rules_get | tr ',' '\n' | grep -vx "$RULE" | paste -sd, - || true)"
reload_plasma

if [ "${1:-}" = --purge ]; then
    rm -f "$HOME/.config/eight-osk-size" "$HOME/.config/eight-osk-recent-emoji"
fi
say "Done. If you added a panel button, remove it from the panel by hand."
