# Xed Markdown Preview Plugin

A Python 3 plugin for **Xed** (the default text editor on Linux Mint) that renders a live Markdown preview in a right-hand split pane, respecting the user's GTK theme, editor font, and `GtkSourceView` syntax color scheme.

## Features

- **Right-hand split pane** inside Xed with an icon-only toolbar toggle button (plus `View -> Markdown Preview` and `Ctrl+Shift+M`).
- **Live, flicker-free preview** powered by `WebKit2` (`4.1`) and `markdown-it-py` (CommonMark + GFM tables, strikethrough, task lists).
- **Theme-matched rendering:**
  - Inherits window/view colors, dark mode preference, and editor monospace font from GTK / Xed preferences.
  - Dynamically generates `Pygments` CSS and Markdown accent colors directly from the active `GtkSource.StyleScheme` (including built-in and custom user XML schemes).
- **Editor-to-preview scroll sync** using block source-line mapping.
- **Relative asset resolution** (local images) and external browser opening for `http(s)://` links.

## Installation

```bash
./scripts/install.sh
```

Then restart Xed and enable **Markdown Preview** in **Edit → Preferences → Plugins**.

## Testing

```bash
python3 -m unittest discover -s tests -v
```
