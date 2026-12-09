"""Derive the panel's CSS from the active Omarchy theme and the GTK settings.

Colours come from the current theme's colors.toml, the corner radius from
Hyprland's live decoration:rounding, the font from the GTK interface setting.
Nothing is hard-coded except fallbacks for when those are unavailable.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import tomllib
from pathlib import Path
from string import Template

from gi.repository import Adw, Gdk, Gio, Gtk

STATE = Path.home() / ".local/state/omarchy/current"
THEMES = Path.home() / ".config/omarchy/themes"
DEFAULT_RADIUS = 10

_CSS = Template("""
window {
  background-color: $bg;
  color: $fg;
  font-family: "$font";
  font-size: ${size}pt;
}
headerbar {
  background-color: $dark;
  color: $fg;
  box-shadow: none;
  border-bottom: 1px solid alpha($fg, 0.08);
}
headerbar .heading, .heading { color: $fg; }
.rz-sidebar, .rz-sidebar scrolledwindow { background-color: $dark; }
.rz-device-list { background-color: transparent; }
.rz-device-list row {
  border-radius: ${control}px;
  margin: 2px 6px;
  padding: 4px 6px;
}
.rz-device-list row:hover { background-color: alpha($fg, 0.06); }
.rz-device-list row:selected { background-color: $selection; }
.rz-device-list row:selected .title { color: $bright; }
.rz-device-list row:selected .subtitle { color: alpha($bright, 0.7); }
.rz-content, .rz-content scrolledwindow { background-color: $bg; }
.boxed-list {
  background-color: $lighter;
  border-radius: ${card}px;
}
.boxed-list > row { border-radius: ${card}px; }
row.activatable:hover { background-color: alpha($fg, 0.05); }
.dim-label { color: $muted; }
switch:checked { background-color: $accent; }
switch:checked > slider { background-color: $on_accent; }
scale > trough > highlight, scale highlight { background-color: $accent; }
check:checked, radio:checked {
  background-color: $accent;
  border-color: $accent;
  color: $on_accent;
}
levelbar > trough > block.filled { background-color: $accent; }
levelbar > trough > block.empty { background-color: alpha($fg, 0.14); }
button.suggested-action { background-color: $accent; color: $on_accent; }
button.suggested-action:hover { background-color: shade($accent, 1.12); }
button.flat:hover { background-color: alpha($fg, 0.08); }
selection { background-color: $accent; color: $on_accent; }
entry, spinbutton { border-radius: ${control}px; }
popover > contents {
  background-color: $lighter;
  border: 1px solid alpha($fg, 0.12);
  border-radius: ${card}px;
}
popover button.flat { border-radius: ${control}px; }
toast { background-color: $lighter; color: $fg; border-radius: ${card}px; }
""")


def palette() -> dict:
    """The active Omarchy theme's colours, as parsed from colors.toml."""
    candidates = [STATE / "theme" / "colors.toml"]
    try:
        candidates.append(THEMES / (STATE / "theme.name").read_text().strip() / "colors.toml")
    except OSError:
        pass
    for path in candidates:
        try:
            return tomllib.loads(path.read_text())
        except (OSError, tomllib.TOMLDecodeError):
            continue
    return {}


def _gsettings(schema: str, key: str, default: str = "") -> str:
    source = Gio.SettingsSchemaSource.get_default()
    if source is None or source.lookup(schema, True) is None:
        return default
    return Gio.Settings.new(schema).get_string(key) or default


def _radius() -> int:
    if shutil.which("hyprctl"):
        try:
            out = subprocess.run(
                ["hyprctl", "getoption", "decoration:rounding", "-j"],
                capture_output=True, text=True, timeout=2,
            ).stdout
            return max(0, min(24, int(json.loads(out)["int"])))
        except (OSError, ValueError, KeyError, subprocess.SubprocessError):
            pass
    return DEFAULT_RADIUS


def _luminance(hex_color: str) -> float:
    value = hex_color.lstrip("#")
    if len(value) != 6:
        return 0.0
    try:
        r, g, b = (int(value[i : i + 2], 16) / 255 for i in (0, 2, 4))
    except ValueError:
        return 0.0
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _font() -> tuple[str, str]:
    family, _, size = _gsettings("org.gnome.desktop.interface", "font-name", "Adwaita Sans 11").rpartition(" ")
    try:
        float(size)
    except ValueError:
        return "Adwaita Sans", "11"
    return family, size


def build_css(colors: dict | None = None) -> str:
    c = palette() if colors is None else colors
    bg = c.get("background", "#242424")
    fg = c.get("foreground", "#ffffff")
    dark = c.get("dark_background", bg)
    lighter = c.get("lighter_background", dark)
    accent = c.get("accent", "#3584e4")
    family, size = _font()
    radius = _radius()
    return _CSS.substitute(
        bg=bg,
        fg=fg,
        dark=dark,
        lighter=lighter,
        accent=accent,
        selection=c.get("selection", accent),
        muted=c.get("muted", fg),
        bright=c.get("bright_foreground", fg),
        on_accent=dark if _luminance(accent) > 0.45 else c.get("bright_foreground", fg),
        card=max(6, min(radius, 16)),
        control=max(4, min(radius - 4, 12)),
        font=family,
        size=size,
    )


def apply_theme() -> None:
    colors = palette()
    mode = colors.get("mode", "dark")
    scheme = Adw.ColorScheme.FORCE_DARK if mode == "dark" else Adw.ColorScheme.FORCE_LIGHT
    Adw.StyleManager.get_default().set_color_scheme(scheme)
    display = Gdk.Display.get_default()
    if display is None:
        return
    provider = Gtk.CssProvider()
    provider.load_from_data(build_css(colors).encode())
    Gtk.StyleContext.add_provider_for_display(display, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
