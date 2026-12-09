"""Live theme watcher: in-place edits, replacement swaps, late state dirs.

    python -m unittest discover -s tests -t .    (or: make test)

No display is needed; the watcher is exercised with a recording callback
instead of a real CSS provider.
"""

from __future__ import annotations

import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from gi.repository import GLib  # noqa: E402

from lumen_panel.theme import (  # noqa: E402
    _TextSizeWatcher,
    _ThemeWatcher,
    _css_font_size,
    _font,
    _luminance,
    _nearest_existing_ancestor,
    _on_color,
    _radii,
    _shell_base_size,
    build_css,
)


def pump_until(predicate, timeout: float = 3.0) -> bool:
    """Iterate the default main context until predicate() or the deadline."""
    context = GLib.MainContext.default()
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        context.iteration(False)
        time.sleep(0.01)
    return predicate()


class ThemeWatcherTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="lumen-panel-state-"))
        self.state = self.root / "current"
        self.theme = self.state / "theme"
        self.theme.mkdir(parents=True)
        self.colors = self.theme / "colors.toml"
        self.colors.write_text('accent = "#111111"\n')
        self.calls: list[int] = []
        self.watcher = _ThemeWatcher(self.state, lambda: self.calls.append(1)).start()

    def tearDown(self):
        self.watcher.stop()
        shutil.rmtree(self.root, ignore_errors=True)

    def test_inplace_edit_fires_and_rearms(self):
        self.colors.write_text('accent = "#222222"\n')
        self.assertTrue(pump_until(lambda: len(self.calls) >= 1))
        self.colors.write_text('accent = "#333333"\n')
        self.assertTrue(pump_until(lambda: len(self.calls) >= 2))

    def test_theme_swap_fires_and_rearms(self):
        """theme-set replaces the theme dir with rm+mv; the watcher must survive."""
        nxt = self.state / "next-theme"
        nxt.mkdir()
        (nxt / "colors.toml").write_text('accent = "#222222"\n')
        shutil.rmtree(self.theme)
        shutil.move(str(nxt), str(self.theme))
        (self.state / "theme.name").write_text("new\n")
        self.assertTrue(pump_until(lambda: len(self.calls) >= 1))

        (self.theme / "colors.toml").write_text('accent = "#333333"\n')
        self.assertTrue(pump_until(lambda: len(self.calls) >= 2))

    def test_theme_name_write_fires(self):
        (self.state / "theme.name").write_text("other\n")
        self.assertTrue(pump_until(lambda: len(self.calls) >= 1))

    def test_unrelated_state_change_does_not_fire(self):
        (self.state / "background").write_text("not a theme file\n")
        pump_until(lambda: False, timeout=0.4)
        self.assertEqual(self.calls, [])

    def test_state_created_after_start_is_picked_up(self):
        self.watcher.stop()
        shutil.rmtree(self.state)
        self.calls.clear()
        self.watcher = _ThemeWatcher(self.state, lambda: self.calls.append(1)).start()

        self.state.mkdir()
        self.assertTrue(pump_until(lambda: self.watcher._watched_dir == self.state))
        self.theme.mkdir()
        (self.theme / "colors.toml").write_text('accent = "#222222"\n')
        self.assertTrue(pump_until(lambda: len(self.calls) >= 1))


class FontTest(unittest.TestCase):
    def test_family_is_omarchy_monospace_alias(self):
        self.assertEqual(_font()[0], "monospace")

    def test_css_uses_monospace_without_gtk_family(self):
        css = build_css({})
        self.assertIn("font-family: monospace;", css)
        self.assertNotIn("Adwaita", css)


class ShellBaseSizeTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="lumen-panel-shell-"))
        self.user = self.root / "shell.toml"
        self.theme = self.root / "theme-shell.toml"

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_user_wins_over_theme(self):
        self.user.write_text("[font]\nbase-size = 16\n")
        self.theme.write_text("[font]\nbase-size = 10\n")
        self.assertEqual(_shell_base_size(self.user, self.theme), 16)

    def test_theme_used_when_user_missing(self):
        self.theme.write_text("[font]\nbase-size = 10\n")
        self.assertEqual(_shell_base_size(self.user, self.theme), 10)

    def test_default_when_neither_exists(self):
        self.assertEqual(_shell_base_size(self.user, self.theme), 12)

    def test_malformed_user_falls_through_to_theme(self):
        self.user.write_text("not = [\n")
        self.theme.write_text("[font]\nbase-size = 14\n")
        self.assertEqual(_shell_base_size(self.user, self.theme), 14)

    def test_user_without_font_key_falls_through(self):
        self.user.write_text("[bar]\nsize-horizontal = 26\n")
        self.theme.write_text("[font]\nbase-size = 14\n")
        self.assertEqual(_shell_base_size(self.user, self.theme), 14)


class CssFontSizeTest(unittest.TestCase):
    def test_default_anchor_is_unchanged(self):
        self.assertEqual(_css_font_size(11, 12, 1.0), "11")

    def test_rendered_size_quantizes_with_factor_applied_by_gtk(self):
        # 16px base: display-text-size sets factor 1.3636 with an 11pt font,
        # so the CSS size stays 11pt and GTK renders a whole 15pt.
        css = float(_css_font_size(11, 16, 1.3636))
        self.assertAlmostEqual(css * 1.3636, 15, places=1)

    def test_base_size_alone_drives_css_when_factor_unmoved(self):
        self.assertEqual(_css_font_size(11, 16, 1.0), "15")

    def test_small_anchor(self):
        css = float(_css_font_size(11, 9, 0.7273))
        self.assertAlmostEqual(css * 0.7273, 8, places=1)

    def test_unusable_factor_falls_back_to_one(self):
        self.assertEqual(_css_font_size(11, 12, 0), "11")


class FakeSettings:
    """Minimal Gio.Settings stand-in recording `changed::<key>` handlers."""

    def __init__(self):
        self.handlers: dict[int, tuple[str, object]] = {}
        self._next = 0

    def connect(self, signal, callback):
        self._next += 1
        self.handlers[self._next] = (signal, callback)
        return self._next

    def disconnect(self, handler_id):
        self.handlers.pop(handler_id, None)

    def emit(self, key):
        for signal, callback in list(self.handlers.values()):
            if signal == f"changed::{key}":
                callback(self, key)


class TextSizeWatcherTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="lumen-panel-text-"))
        self.omarchy = self.root / "omarchy"
        self.omarchy.mkdir()
        self.shell_toml = self.omarchy / "shell.toml"
        self.shell_toml.write_text("[font]\nbase-size = 12\n")
        self.calls: list[int] = []
        self.settings = FakeSettings()
        self.watcher = _TextSizeWatcher(
            self.shell_toml, lambda: self.calls.append(1), self.settings).start()

    def tearDown(self):
        self.watcher.stop()
        shutil.rmtree(self.root, ignore_errors=True)

    def test_shell_toml_write_fires_and_keeps_firing(self):
        self.shell_toml.write_text("[font]\nbase-size = 16\n")
        self.assertTrue(pump_until(lambda: len(self.calls) >= 1))
        self.shell_toml.write_text("[font]\nbase-size = 14\n")
        self.assertTrue(pump_until(lambda: len(self.calls) >= 2))

    def test_settings_change_fires(self):
        self.settings.emit("text-scaling-factor")
        self.assertTrue(pump_until(lambda: len(self.calls) >= 1))
        self.settings.emit("font-name")
        self.assertTrue(pump_until(lambda: len(self.calls) >= 2))

    def test_stop_disconnects_settings(self):
        self.watcher.stop()
        self.assertEqual(self.settings.handlers, {})
        self.settings.emit("text-scaling-factor")
        pump_until(lambda: False, timeout=0.3)
        self.assertEqual(self.calls, [])

    def test_shell_toml_created_after_start_is_picked_up(self):
        self.watcher.stop()
        shutil.rmtree(self.omarchy)
        self.calls.clear()
        self.watcher = _TextSizeWatcher(
            self.shell_toml, lambda: self.calls.append(1), self.settings).start()

        self.omarchy.mkdir()
        self.assertTrue(pump_until(lambda: self.watcher._watched_dir == self.omarchy))
        self.shell_toml.write_text("[font]\nbase-size = 16\n")
        self.assertTrue(pump_until(lambda: len(self.calls) >= 1))


class RadiiTest(unittest.TestCase):
    def test_sharp_at_zero_rounding(self):
        self.assertEqual(_radii(0), (0, 0))

    def test_small_rounding(self):
        self.assertEqual(_radii(4), (4, 0))

    def test_mid_rounding_keeps_trailing_controls(self):
        self.assertEqual(_radii(10), (10, 6))

    def test_caps_at_large_rounding(self):
        self.assertEqual(_radii(24), (16, 12))

    def test_negative_rounding_clamped(self):
        self.assertEqual(_radii(-3), (0, 0))

    def test_css_gives_buttons_the_control_radius(self):
        self.assertIn("button { border-radius:", build_css({}))


class StateCssTest(unittest.TestCase):
    """Interactive-state fills follow the Omarchy shell's alpha tokens."""

    def setUp(self):
        self.css = build_css({"foreground": "#eeeeee", "accent": "#ff0000"})

    def test_hover_and_focus_fills(self):
        self.assertIn(".rz-device-list row:hover { background-color: alpha(#eeeeee, 0.08); }", self.css)
        self.assertIn(".rz-device-list row:focus-visible { background-color: alpha(#eeeeee, 0.08); }", self.css)
        self.assertIn("row.activatable:hover { background-color: alpha(#eeeeee, 0.08); }", self.css)
        self.assertIn("row.activatable:focus-visible { background-color: alpha(#eeeeee, 0.08); }", self.css)

    def test_selected_is_translucent_foreground_not_opaque_selection(self):
        self.assertIn(".rz-device-list row:selected { background-color: alpha(#eeeeee, 0.18); }", self.css)

    def test_pressed_and_focus_outline(self):
        self.assertIn("button:active { background-color: alpha(#eeeeee, 0.22); }", self.css)
        self.assertIn("button:focus-visible", self.css)
        self.assertIn("outline-color: alpha(#eeeeee, 0.25);", self.css)


class SemanticCssTest(unittest.TestCase):
    def setUp(self):
        self.css = build_css({
            "foreground": "#eeeeee",
            "accent": "#0000ff",
            "red": "#ff0000",
            "green": "#00ff00",
            "yellow": "#ffff00",
            "selection": "#123456",
        })

    def test_battery_tiers_use_semantic_roles(self):
        self.assertIn("levelbar.rz-batt-ok > trough > block.filled { background-color: #00ff00; }", self.css)
        self.assertIn("levelbar.rz-batt-low > trough > block.filled { background-color: #ffff00; }", self.css)
        self.assertIn("levelbar.rz-batt-critical > trough > block.filled { background-color: #ff0000; }", self.css)
        self.assertIn("label.rz-batt-ok { color: #00ff00; }", self.css)
        self.assertIn("label.rz-batt-low { color: #ffff00; }", self.css)
        self.assertIn("label.rz-batt-critical { color: #ff0000; }", self.css)

    def test_error_banner_uses_red_role(self):
        # The banner paints its inner widget, mixed from --banner-color.
        self.assertIn("banner.rz-banner-error { --banner-color: #ff0000; }", self.css)
        self.assertIn("banner.rz-banner-error > revealer > widget", self.css)
        self.assertIn("background-color: #ff0000; color:", self.css)

    def test_accent_stays_primary_and_selection_role_is_unused(self):
        self.assertIn("button.suggested-action { background-color: #0000ff;", self.css)
        self.assertNotIn("#123456", self.css)


class BatteryTierClassTest(unittest.TestCase):
    def test_tiers(self):
        from lumen_panel.ui.device_page import _battery_tier_class

        self.assertEqual(_battery_tier_class(87), "rz-batt-ok")
        self.assertEqual(_battery_tier_class(40), "rz-batt-ok")
        self.assertEqual(_battery_tier_class(39), "rz-batt-low")
        self.assertEqual(_battery_tier_class(15), "rz-batt-low")
        self.assertEqual(_battery_tier_class(14), "rz-batt-critical")
        self.assertEqual(_battery_tier_class(0), "rz-batt-critical")

    def test_unknown_levels_have_no_tier(self):
        from lumen_panel.ui.device_page import _battery_tier_class

        self.assertIsNone(_battery_tier_class(None))
        self.assertIsNone(_battery_tier_class(-1.0))
        self.assertIsNone(_battery_tier_class(101))


class OnColorTest(unittest.TestCase):
    """Foreground on accent/red follows the template's WCAG rule."""

    def test_wcag_luminance(self):
        self.assertAlmostEqual(_luminance("#ffffff"), 1.0, places=6)
        self.assertAlmostEqual(_luminance("#000000"), 0.0, places=6)
        self.assertAlmostEqual(_luminance("#777777"), 0.1845, places=3)

    def test_template_cases(self):
        # The app template's own test palette: #FFD60A takes black text,
        # #112233 takes white.
        self.assertEqual(_on_color("#FFD60A", "#000000", "#ffffff"), "#000000")
        self.assertEqual(_on_color("#112233", "#000000", "#ffffff"), "#ffffff")

    def test_threshold_bracket(self):
        self.assertEqual(_on_color("#777777", "dark", "bright"), "dark")
        self.assertEqual(_on_color("#000000", "dark", "bright"), "bright")

    def test_build_css_uses_theme_pair(self):
        dark_css = build_css({"accent": "#e3b341", "dark_background": "#111111",
                              "bright_foreground": "#ffffff", "foreground": "#eeeeee"})
        self.assertIn("button.suggested-action { background-color: #e3b341; color: #111111; }", dark_css)
        bright_css = build_css({"accent": "#112233", "dark_background": "#111111",
                                "bright_foreground": "#ffffff", "foreground": "#eeeeee"})
        self.assertIn("button.suggested-action { background-color: #112233; color: #ffffff; }", bright_css)
        self.assertIn("banner.rz-banner-error label { color:", bright_css)


class DensityCssTest(unittest.TestCase):
    def setUp(self):
        self.css = build_css({})

    def test_rows_tightened(self):
        self.assertIn(".boxed-list > row { border-radius:", self.css)
        self.assertIn("min-height: 28px; padding: 4px 12px;", self.css)
        self.assertIn("row > box.header > box.title { margin-top: 3px; margin-bottom: 3px; }", self.css)

    def test_controls_at_shell_height(self):
        self.assertIn("button { border-radius:", self.css)
        self.assertIn("min-height: 28px; padding-top: 2px; padding-bottom: 2px;", self.css)
        self.assertIn("entry, spinbutton { border-radius:", self.css)


class NearestAncestorTest(unittest.TestCase):
    def test_walks_up_to_existing_dir(self):
        root = Path(tempfile.mkdtemp(prefix="lumen-panel-anc-"))
        try:
            missing = root / "a" / "b" / "c"
            self.assertEqual(_nearest_existing_ancestor(missing), root)
            self.assertEqual(_nearest_existing_ancestor(root), root)
        finally:
            shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
