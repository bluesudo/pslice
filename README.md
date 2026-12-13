# pslice
A property list (`.plist`) editor written in Python and Qt 6.

## Goal
I am not a fan of the current offerings for a Plist editor. JetBrains Rider works great in this sense, but is not free.

The goal is an intuitive, free editor that runs anywhere Python and Qt do.

See something you don't like or that could be better? I'd appreciate a PR.

## Preview
![Image showing preview of the PSlice Window](./media/window-preview.png)

## Features
- Opens and saves **XML and binary** plists. Key order is preserved, and you can switch the format under *File -> Save Format*.
- Edit keys, types and values in place, with an editor that fits each type: a true/false picker for Booleans, a date/time picker with a calendar, hex for Data, and multi-line text for long strings.
- Input is checked, so a bad value can't be saved by mistake: `12x` is rejected for an Integer and out-of-range numbers are refused.
- Changing a type keeps what it can: `"42"` -> Integer gives `42`, and Dictionary <-> Array keeps the children.
- Full **undo/redo** for every change.
- Add, add child, duplicate, delete, move up/down, sort keys, plus cut/copy/paste between documents.
- Filter keys and values as you type.
- Light and dark themes that follow your system, or can be picked under *View -> Appearance*.
- Recent files, drag-and-drop to open, a prompt about unsaved changes, and atomic saves.

## Running
```sh
pip install -r requirements.txt
python pslice.py              # or: python pslice.py path/to/file.plist
```

## Keyboard shortcuts
| Action | Shortcut |
| --- | --- |
| Edit selected cell | F2 / double-click |
| Add item / add child | Ctrl+Enter / Ctrl+Shift+Enter |
| Delete | Delete or Backspace |
| Duplicate | Ctrl+D |
| Move up / down | Alt+Up / Alt+Down |
| Filter | Ctrl+F (Esc clears) |
| Expand / collapse all | Ctrl+Shift+Right / Ctrl+Shift+Left |

On macOS, use Cmd in place of Ctrl.

## Tests
```sh
python -m unittest discover tests
```

## Project layout
| File | Purpose |
| --- | --- |
| `pslice.py` | Entry point |
| `lib/plistnode.py` | Plist tree, type conversion and parsing (no Qt) |
| `lib/model.py` | Qt item model; every edit is an undoable command |
| `lib/delegates.py` | Per-type cell editors and the type badges |
| `lib/window.py` | Main window, menus, toolbar, file handling |
| `lib/theme.py`, `lib/icons.py` | Light/dark themes and the built-in icon set |
