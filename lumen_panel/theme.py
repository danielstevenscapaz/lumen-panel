"""Derive the panel's CSS from the active Omarchy theme and the GTK settings.

Colours come from the current theme's colors.toml, the corner radius from
Hyprland's live decoration:rounding, and the font family is Omarchy's
``monospace`` alias with its size following the shell's base-size (see
``_font``). Nothing is hard-coded except fallbacks for when those are
unavailable.

``watch_theme_changes()`` re-applies the theme when Omarchy switches it while
the panel is open, and ``watch_text_size_changes()`` does the same when the
display text size changes, so the window never keeps a stale palette or size.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path
from string import Template

from gi.repository import Adw, Gdk, GLib, Gio, Gtk

STATE = Path.home() / ".local/state/omarchy/current"
THEMES = Path.home() / ".config/omarchy/themes"
USER_SHELL_TOML = Path.home() / ".config" / "omarchy" / "shell.toml"
DEFAULT_RADIUS = 10
INTERFACE_SCHEMA = "org.gnome.desktop.interface"
SHELL_DEFAULT_PX = 12  # base-size the display-text-size anchors (12px == factor 1.0)

_provider: Gtk.CssProvider | None = None
_watcher: "_ThemeWatcher | None" = None
_text_watcher: "_TextSizeWatcher | None" = None

_CSS = Template("""
window {
  background-color: $bg;
  color: $fg;
  font-family: $font;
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
/* State fills use the Omarchy shell's tokens: hover/visible-focus 0.08,
   selected 0.18, pressed 0.22, focus outline at the shell's 0.25 alpha. */
.rz-device-list row:hover { background-color: alpha($fg, 0.08); }
.rz-device-list row:focus-visible { background-color: alpha($fg, 0.08); }
.rz-device-list row:selected { background-color: alpha($fg, 0.18); }
.rz-device-list row:selected .title { color: $bright; }
.rz-device-list row:selected .subtitle { color: alpha($bright, 0.7); }
.rz-content, .rz-content scrolledwindow { background-color: $bg; }
.boxed-list {
  background-color: $lighter;
  border-radius: ${card}px;
}
.boxed-list > row { border-radius: ${card}px; min-height: 28px; padding: 4px 12px; }
row > box.header > box.title { margin-top: 3px; margin-bottom: 3px; }
row.activatable:hover { background-color: alpha($fg, 0.08); }
row.activatable:focus-visible { background-color: alpha($fg, 0.08); }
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
levelbar.rz-batt-ok > trough > block.filled { background-color: $green; }
levelbar.rz-batt-low > trough > block.filled { background-color: $yellow; }
levelbar.rz-batt-critical > trough > block.filled { background-color: $red; }
label.rz-batt-ok { color: $green; }
label.rz-batt-low { color: $yellow; }
label.rz-batt-critical { color: $red; }
button { border-radius: ${control}px; min-height: 28px; padding-top: 2px; padding-bottom: 2px; }
button:active { background-color: alpha($fg, 0.22); }
button.suggested-action { background-color: $accent; color: $on_accent; }
button.suggested-action:hover { background-color: shade($accent, 1.12); }
button.suggested-action:active { background-color: shade($accent, 0.92); }
button.flat:hover { background-color: alpha($fg, 0.08); }
button.flat:active { background-color: alpha($fg, 0.22); }
button:focus-visible, checkbutton:focus-visible, entry:focus-visible,
spinbutton:focus-visible, switch:focus-visible, row:focus-visible {
  outline-width: 1px;
  outline-style: solid;
  outline-color: alpha($fg, 0.25);
  outline-offset: -1px;
}
selection { background-color: $accent; color: $on_accent; }
entry, spinbutton { border-radius: ${control}px; min-height: 28px; padding-top: 2px; padding-bottom: 2px; }
popover > contents {
  background-color: $lighter;
  border: 1px solid alpha($fg, 0.12);
  border-radius: ${card}px;
}
popover button.flat { border-radius: ${control}px; }
toast { background-color: $lighter; color: $fg; border-radius: ${card}px; }
banner.rz-banner-error { --banner-color: $red; }
banner.rz-banner-error > revealer > widget,
banner.rz-banner-error > revealer > widget:backdrop { background-color: $red; color: $on_red; }
banner.rz-banner-error label { color: $on_red; }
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
    """WCAG relative luminance of a #rrggbb colour, as the Omarchy app
    template computes it for accentForeground (sRGB channels linearized)."""
    value = hex_color.lstrip("#")
    if len(value) != 6:
        return 0.0

    def linear(channel: int) -> float:
        channel /= 255
        return channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4

    try:
        r, g, b = (linear(int(value[i : i + 2], 16)) for i in (0, 2, 4))
    except ValueError:
        return 0.0
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _on_color(color: str, dark: str, bright: str) -> str:
    """Foreground that reads on `color`: the theme's dark on light colours
    (WCAG luminance above the template's .179 threshold), else its bright.
    No theme ships an explicit accent-foreground key, so this derivation
    is the convention; the theme's near-black/near-white pair stands in
    for the template's pure black/white."""
    return dark if _luminance(color) > 0.179 else bright


def _interface_settings() -> Gio.Settings | None:
    source = Gio.SettingsSchemaSource.get_default()
    if source is None or source.lookup(INTERFACE_SCHEMA, True) is None:
        return None
    return Gio.Settings.new(INTERFACE_SCHEMA)


def _text_scaling_factor() -> float:
    """GTK's text-scaling-factor, or 1.0 when it is unavailable or unusable."""
    settings = _interface_settings()
    if settings is None:
        return 1.0
    value = settings.get_double("text-scaling-factor")
    return value if 0.25 <= value <= 4.0 else 1.0


def _gtk_font_pt() -> float:
    """Point size named by GTK's interface font; the anchor text sizes scale from."""
    _family, _, size = _gsettings(INTERFACE_SCHEMA, "font-name", "Adwaita Sans 11").rpartition(" ")
    try:
        pt = float(size)
    except ValueError:
        return 11.0
    return pt if pt > 0 else 11.0


def _shell_base_size(user_toml: Path = USER_SHELL_TOML, theme_toml: Path | None = None) -> float:
    """The shell's ``[font] base-size`` in px.

    The user's shell.toml wins over the theme's, mirroring the shell's own
    precedence; either may be missing or malformed, in which case the next
    source (and finally the 12px default) applies.
    """
    theme_toml = STATE / "theme" / "shell.toml" if theme_toml is None else theme_toml
    for path in (Path(user_toml), Path(theme_toml)):
        try:
            data = tomllib.loads(path.read_text())
        except (OSError, tomllib.TOMLDecodeError):
            continue
        font = data.get("font")
        if not isinstance(font, dict):
            continue
        try:
            value = float(font.get("base-size"))
        except (TypeError, ValueError):
            continue
        return max(6.0, min(32.0, value))
    return float(SHELL_DEFAULT_PX)


def _css_font_size(gtk_pt: float, base_px: float, factor: float) -> str:
    """CSS point size that renders at the shell's base-size, quantized to whole points.

    ``omarchy display text size`` maps a base-size of N px to a whole
    GTK point size (12px anchored at the interface font's own size), and
    GTK then multiplies CSS sizes by its text-scaling-factor — which the
    same command sets from the same base-size. Dividing the factor back
    out leaves the rendered size on that whole point whether the command
    has set both knobs or only the shell.toml one has changed.
    """
    quantized = max(1, int(gtk_pt * base_px / SHELL_DEFAULT_PX + 0.5))
    safe_factor = factor if 0.25 <= factor <= 4.0 else 1.0
    return ("%.2f" % (quantized / safe_factor)).rstrip("0").rstrip(".")


def _font() -> tuple[str, str]:
    # The family is the `monospace` alias that `omarchy font set` owns via
    # fontconfig — the same alias the Omarchy shell binds — rather than
    # GTK's interface font, which nothing on an Omarchy desktop sets. The
    # size follows the shell's base-size, like the shell and terminals do.
    size = _css_font_size(_gtk_font_pt(), _shell_base_size(), _text_scaling_factor())
    return "monospace", size


def _radii(radius: int) -> tuple[int, int]:
    """(card, control) corner radii for a Hyprland window rounding.

    Cards take the rounding itself (capped), small controls trail it by
    4px. There are no minimums: at Omarchy's default rounding of 0 the
    panel is sharp-cornered like its windows, and only true circles
    (switches, radios) keep their fixed round shape.
    """
    card = min(max(radius, 0), 16)
    control = max(0, min(radius - 4, 12))
    return card, control


def build_css(colors: dict | None = None) -> str:
    c = palette() if colors is None else colors
    bg = c.get("background", "#242424")
    fg = c.get("foreground", "#ffffff")
    dark = c.get("dark_background", bg)
    lighter = c.get("lighter_background", dark)
    accent = c.get("accent", "#3584e4")
    red = c.get("red", "#e01b24")
    bright = c.get("bright_foreground", fg)
    family, size = _font()
    card_radius, control_radius = _radii(_radius())
    return _CSS.substitute(
        bg=bg,
        fg=fg,
        dark=dark,
        lighter=lighter,
        accent=accent,
        red=red,
        green=c.get("green", "#26a269"),
        yellow=c.get("yellow", "#e5a50f"),
        muted=c.get("muted", fg),
        bright=bright,
        on_accent=_on_color(accent, dark, bright),
        on_red=_on_color(red, dark, bright),
        card=card_radius,
        control=control_radius,
        font=family,
        size=size,
    )


def apply_theme() -> None:
    """Apply the current palette, reusing one CSS provider on live updates."""
    global _provider
    colors = palette()
    mode = colors.get("mode", "dark")
    scheme = Adw.ColorScheme.FORCE_DARK if mode == "dark" else Adw.ColorScheme.FORCE_LIGHT
    Adw.StyleManager.get_default().set_color_scheme(scheme)
    display = Gdk.Display.get_default()
    if display is None:
        return
    if _provider is None:
        _provider = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_display(
            display, _provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    _provider.load_from_data(build_css(colors).encode())


def _nearest_existing_ancestor(path: Path) -> Path:
    """The closest existing ancestor of ``path`` (or ``path`` itself).

    Watching the nearest existing directory lets the watcher start before
    Omarchy has created its state tree, instead of failing until a restart.
    """
    for candidate in (path, *path.parents):
        if candidate.exists():
            return candidate
    return Path(path.anchor)


class _ThemeWatcher:
    """Re-run a callback when Omarchy's current theme changes.

    A theme switch replaces the whole theme directory (``rm -rf`` then
    ``mv``), which kills a monitor on colors.toml itself, so two monitors
    are kept: one on the directory holding the theme (which survives
    replacement, as parents do) and one on colors.toml (which catches
    in-place edits inside the theme, invisible to a non-recursive
    directory monitor). The file monitor is re-armed after every relevant
    change, because its old target may have been moved away.
    """

    def __init__(self, state_dir: Path, on_change) -> None:
        self._state_dir = Path(state_dir)
        self._colors = self._state_dir / "theme" / "colors.toml"
        self._on_change = on_change
        self._dir_monitor = None
        self._file_monitor = None
        self._watched_dir: Path | None = None
        self._pending = 0

    def start(self) -> "_ThemeWatcher":
        self._arm()
        return self

    def stop(self) -> None:
        if self._pending:
            GLib.source_remove(self._pending)
            self._pending = 0
        self._cancel_dir_monitor()
        self._cancel_file_monitor()

    def _arm(self) -> None:
        self._cancel_dir_monitor()
        self._watched_dir = _nearest_existing_ancestor(self._state_dir)
        try:
            monitor = Gio.File.new_for_path(str(self._watched_dir)).monitor_directory(
                Gio.FileMonitorFlags.WATCH_MOVES, None)
        except GLib.Error:
            return
        monitor.connect("changed", self._on_dir_changed)
        self._dir_monitor = monitor
        self._arm_file_monitor()

    def _arm_file_monitor(self) -> None:
        self._cancel_file_monitor()
        if not self._colors.exists():
            return
        try:
            monitor = Gio.File.new_for_path(str(self._colors)).monitor_file(
                Gio.FileMonitorFlags.WATCH_MOVES, None)
        except GLib.Error:
            return
        monitor.connect("changed", self._on_file_changed)
        self._file_monitor = monitor

    def _cancel_dir_monitor(self) -> None:
        if self._dir_monitor is not None:
            self._dir_monitor.cancel()
            self._dir_monitor = None

    def _cancel_file_monitor(self) -> None:
        if self._file_monitor is not None:
            self._file_monitor.cancel()
            self._file_monitor = None

    def _on_file_changed(self, _monitor, _file, _other, _event) -> None:
        self._arm_file_monitor()
        self._schedule()

    def _on_dir_changed(self, _monitor, file, other, _event) -> None:
        if _nearest_existing_ancestor(self._state_dir) != self._watched_dir:
            self._arm()
        if self._is_relevant(file, other):
            self._arm_file_monitor()
            self._schedule()

    def _is_relevant(self, file, other) -> bool:
        names = {p.get_basename() for p in (file, other) if p is not None}
        # "theme" appears when theme-set replaces the directory; theme.name
        # and theme.generation are written after the swap, when the new
        # palette is complete.
        relevant = {"theme", "theme.name", "theme.generation", self._state_dir.name}
        return bool(names & relevant)

    def _schedule(self) -> None:
        # A single switch produces a burst of monitor events; coalesce
        # them into one re-apply, after the writes have settled.
        if self._pending:
            return
        self._pending = GLib.timeout_add(75, self._fire)

    def _fire(self) -> bool:
        self._pending = 0
        try:
            self._on_change()
        except Exception as exc:  # keep watching after a failed re-apply
            print(f"lumen-panel: could not apply theme: {exc}", file=sys.stderr)
        return GLib.SOURCE_REMOVE


def watch_theme_changes(on_change=None) -> _ThemeWatcher:
    """Start watching for theme switches; idempotent and safe to re-call."""
    global _watcher
    if _watcher is None:
        _watcher = _ThemeWatcher(STATE, apply_theme if on_change is None else on_change).start()
    return _watcher


class _TextSizeWatcher:
    """Re-run a callback when either display-text-size source changes.

    `omarchy display text size` writes the user's shell.toml and GTK's
    text-scaling-factor together, so both are watched: the shell.toml
    through a directory monitor on its parent (which sees writes to the
    file and survives its replacement, and is moved in from the nearest
    existing ancestor when the config directory does not exist yet), and
    the GSettings keys through change signals. A theme switch also
    replaces the theme's shell.toml, but that is already covered by
    ``_ThemeWatcher``, which re-applies on every theme change.
    """

    def __init__(self, shell_toml: Path, on_change, settings=None) -> None:
        self._shell_toml = Path(shell_toml)
        self._on_change = on_change
        self._settings = settings
        self._monitor = None
        self._watched_dir: Path | None = None
        self._pending = 0
        self._handler_ids: list[int] = []

    def start(self) -> "_TextSizeWatcher":
        self._arm()
        if self._settings is not None:
            for key in ("text-scaling-factor", "font-name"):
                self._handler_ids.append(
                    self._settings.connect(f"changed::{key}", self._on_settings_changed))
        return self

    def stop(self) -> None:
        if self._pending:
            GLib.source_remove(self._pending)
            self._pending = 0
        if self._monitor is not None:
            self._monitor.cancel()
            self._monitor = None
        if self._settings is not None:
            for handler_id in self._handler_ids:
                self._settings.disconnect(handler_id)
            self._handler_ids = []

    def _arm(self) -> None:
        if self._monitor is not None:
            self._monitor.cancel()
            self._monitor = None
        self._watched_dir = _nearest_existing_ancestor(self._shell_toml.parent)
        try:
            monitor = Gio.File.new_for_path(str(self._watched_dir)).monitor_directory(
                Gio.FileMonitorFlags.WATCH_MOVES, None)
        except GLib.Error:
            return
        monitor.connect("changed", self._on_dir_changed)
        self._monitor = monitor

    def _on_dir_changed(self, _monitor, file, other, _event) -> None:
        if _nearest_existing_ancestor(self._shell_toml.parent) != self._watched_dir:
            self._arm()
        names = {p.get_basename() for p in (file, other) if p is not None}
        if names & {self._shell_toml.name, self._shell_toml.parent.name}:
            self._schedule()

    def _on_settings_changed(self, _settings, _key) -> None:
        self._schedule()

    def _schedule(self) -> None:
        # Display-text-size writes both sources at once; coalesce the
        # resulting burst into one re-apply, after the writes settle.
        if self._pending:
            return
        self._pending = GLib.timeout_add(75, self._fire)

    def _fire(self) -> bool:
        self._pending = 0
        try:
            self._on_change()
        except Exception as exc:  # keep watching after a failed re-apply
            print(f"lumen-panel: could not apply theme: {exc}", file=sys.stderr)
        return GLib.SOURCE_REMOVE


def watch_text_size_changes(on_change=None) -> _TextSizeWatcher:
    """Start watching display text size; idempotent and safe to re-call."""
    global _text_watcher
    if _text_watcher is None:
        _text_watcher = _TextSizeWatcher(
            USER_SHELL_TOML,
            apply_theme if on_change is None else on_change,
            _interface_settings(),
        ).start()
    return _text_watcher
