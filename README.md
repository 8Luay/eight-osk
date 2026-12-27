# Eight On-Screen Keyboard

A floating on-screen keyboard for KDE Plasma 6 on Wayland. It stays above other
windows and never takes focus, so what you press goes to the app you were typing in.

![The keyboard](docs/keyboard.png)

- Move it by the bar at the top, resize it from any edge. It remembers its size.
- Follows your Plasma keyboard layouts and shows their real labels, including Shift, AltGr and Caps Lock.
- The flag button switches to the next layout.
- Shift, Ctrl, Alt, AltGr and Super: click for the next key only, double-click to keep them on.
- An emoji page, using Plasma's own emoji list.
- Uses the colors of your Plasma color scheme.

![The emoji page](docs/emoji.png)

## Install

You need KDE Plasma 6 on Wayland.

```bash
git clone https://github.com/8Luay/eight-osk.git
```
```bash
./eight-osk/install.sh
```

Then open **On-Screen Keyboard** from the application launcher. Opening it again closes it.
For a panel button, right-click it in the launcher and add it to the panel.

The installer only changes your own user account. It uses `sudo` for one thing: installing
PyQt6 with your package manager if it is missing (`apt`, `dnf`, `pacman` or `zypper`).

Tested on Pop!_OS 26.04 with Plasma 6.6. Other distributions should work but have not been tested.

## Update

```bash
git -C eight-osk pull && ./eight-osk/install.sh
```

## Uninstall

```bash
./eight-osk/uninstall.sh
```

Add `--purge` to also remove the saved size and recent emoji.

## How it works

| Installed file | Purpose |
|---|---|
| `~/.local/lib/eight-osk/` | The keyboard, and its own copy of the Python interpreter |
| `~/.local/bin/toggle-onscreen-keyboard` | Opens or closes the keyboard |
| `~/.local/share/applications/toggle-onscreen-keyboard.desktop` | The launcher entry |
| `~/.local/share/applications/eight-osk-permission.desktop` | Hidden entry that lets it type |
| A rule named `eight-osk` in `~/.config/kwinrulesrc` | Keeps it on top and without focus |

On Wayland, a program can't type into other windows unless the compositor allows it. KWin
allows a program when a `.desktop` file names that exact executable and asks for
`org_kde_kwin_fake_input`. Naming `/usr/bin/python3` would allow every Python script, so the
keyboard runs with a private copy of the interpreter and only that copy is allowed. The copy is
refreshed when your system's Python is updated.

This means anything started with `~/.local/lib/eight-osk/eight-osk` can send key presses.

Emoji can't be sent as key presses. They go through the clipboard and are pasted with Ctrl+V
(Ctrl+Shift+V in terminals), then your previous clipboard text is put back. An image or file
on the clipboard is not put back.

## Customize

In `src/osk.py`:

- `FLAG_FOR` and `LANG_FOR` set the flag and the short name for a layout. Arabic (`ara`) is shown with the Tunisian flag.
- `build_rows` defines the keys and their widths.

Run `./install.sh` again after a change. To see what it sends, start it from a terminal with
`OSK_DEBUG=1 toggle-onscreen-keyboard`.
