"""Headless tests: model, mock daemon, effects and profiles.

    python -m unittest discover -s tests -t .    (or: make test)

No display, no D-Bus and no hardware are needed: everything runs against
``lumen_panel.mock`` and temporary directories.
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from lumen_panel.backend import RazerError, rgb_to_hex  # noqa: E402
from lumen_panel.effects import BY_ID  # noqa: E402
from lumen_panel.mock import MockBackend  # noqa: E402
from lumen_panel.profiles import Config, ProfileStore  # noqa: E402
from lumen_panel.theme_lighting import theme_colors  # noqa: E402

ACCENT = (0xE3, 0xB3, 0x41)


def devices():
    return {d.name: d for d in MockBackend().devices()}


class MockBackendTest(unittest.TestCase):
    def test_lists_devices_with_types(self):
        found = devices()
        self.assertGreaterEqual(len(found), 4)
        types = {d.type for d in found.values()}
        self.assertTrue({"mouse", "keyboard"} <= types)

    def test_only_supported_effects_are_offered(self):
        keyboard = next(d for n, d in devices().items() if "Ornata" in n)
        effects = {e.id for e in keyboard.zones[0].effects}
        self.assertTrue({"breathTriple", "wheel", "reactive"} <= effects)
        mouse = next(d for n, d in devices().items() if "DeathAdder" in n)
        mouse_effects = {e.id for zone in mouse.zones for e in zone.effects}
        self.assertNotIn("breathTriple", mouse_effects)
        self.assertIn("breathMono", mouse_effects)

    def test_effect_colour_count_follows_signature(self):
        keyboard = next(d for n, d in devices().items() if "Ornata" in n)
        triple = keyboard.zones[0].spec("breathTriple")
        self.assertEqual(triple.colors, 3)

    def test_applicationless_effect_has_no_colours(self):
        bw = next(d for n, d in devices().items() if "BlackWidow" in n)
        zone = bw.zones[0]
        self.assertFalse(zone.effect_known)  # bw2013 has no getter
        self.assertEqual(zone.spec("static").colors, 0)
        zone.apply("static")
        self.assertTrue(zone.effect_known)

    def test_apply_three_colours(self):
        keyboard = next(d for n, d in devices().items() if "Ornata" in n)
        zone = keyboard.zones[0]
        zone.apply("breathTriple", colors=[(255, 0, 0), (0, 255, 0), (0, 0, 255)])
        self.assertEqual(zone.effect, "breathTriple")
        self.assertEqual([rgb_to_hex(c) for c in zone.colors[:3]],
                         ["#ff0000", "#00ff00", "#0000ff"])

    def test_wheel_keeps_its_direction(self):
        keyboard = next(d for n, d in devices().items() if "Ornata" in n)
        zone = keyboard.zones[0]
        zone.apply("wheel", direction=2)
        self.assertEqual((zone.effect, zone.direction), ("wheel", 2))

    def test_unsupported_effect_raises(self):
        mouse = next(d for n, d in devices().items() if "DeathAdder" in n)
        with self.assertRaises(RazerError):
            mouse.zones[0].apply("breathTriple")

    def test_dpi_and_polling(self):
        mouse = next(d for n, d in devices().items() if "DeathAdder" in n)
        mouse.set_dpi(1600, 1600)
        self.assertEqual(mouse.dpi, (1600, 1600))
        mouse.set_poll_rate(1000)
        self.assertEqual(mouse.poll_rate, 1000)

    def test_game_and_macro_mode(self):
        keyboard = next(d for n, d in devices().items() if "Ornata" in n)
        keyboard.set_game_mode(True)
        keyboard.set_macro_mode(True)
        self.assertTrue(keyboard.game_mode)
        self.assertTrue(keyboard.macro_mode)
        mouse = next(d for n, d in devices().items() if "DeathAdder" in n)
        self.assertIsNone(mouse.game_mode)

    def test_battery_reading(self):
        mouse = next(d for n, d in devices().items() if "DeathAdder" in n)
        self.assertAlmostEqual(mouse.battery, 87.0)
        naga = next(d for n, d in devices().items() if "Naga" in n)
        self.assertLess(naga.battery, 0)  # daemon's "unknown" value

    def test_noop_writes_are_skipped(self):
        """Devices reject writes of the value they already have; do not send them."""
        mouse = next(d for n, d in devices().items() if "DeathAdder" in n)
        mouse.set_dpi(1800, 1800)  # the mock's current value
        mouse.set_poll_rate(500)
        mouse.zones[0].set_brightness(mouse.zones[0].brightness)
        self.assertEqual(mouse.dpi, (1800, 1800))

    def test_theme_colours_use_accent(self):
        hexes = [rgb_to_hex(c) for c in theme_colors({"accent": "#e3b341", "cyan": "#4fd1c5"})]
        self.assertEqual(hexes[0], "#e3b341")
        self.assertEqual(hexes[1], "#4fd1c5")
        self.assertEqual(len(hexes), 3)


class ProfilesTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="lumen-panel-test-"))
        self.store = ProfileStore(self.root)
        self.config = Config(self.root)

    def test_save_load_rename_delete(self):
        self.store.save("Evening", {"devices": [{"serial": "X"}]})
        self.assertEqual(self.store.list(), ["Evening"])
        self.assertEqual(self.store.load("Evening")["devices"][0]["serial"], "X")
        self.store.rename("Evening", "Night")
        self.assertEqual(self.store.list(), ["Night"])
        self.assertIsNone(self.store.load("Evening"))
        self.store.delete("Night")
        self.assertEqual(self.store.list(), [])

    def test_missing_profile_is_none(self):
        self.assertIsNone(self.store.load("nope"))

    def test_slugs_are_filesystem_safe(self):
        self.store.save("My Profile / 2", {})
        self.assertEqual(self.store.list(), ["My Profile / 2"])
        self.assertEqual([p.name for p in self.store.dir.glob("*.json")], ["my-profile-2.json"])

    def test_snapshot_round_trip(self):
        device = next(d for n, d in devices().items() if "DeathAdder" in n)
        device.set_dpi(800, 800)
        snap = device.snapshot()
        device.set_dpi(3200, 3200)
        device.restore(snap)
        self.assertEqual(device.dpi, (800, 800))

    def test_stages_and_poll_overrides(self):
        self.config.set_stages("SERIAL", [{"x": 400, "y": 400}])
        self.assertEqual(self.config.stages("SERIAL")[0]["x"], 400)
        self.assertEqual(self.config.poll_rate_overrides(), {})


class EffectCatalogueTest(unittest.TestCase):
    def test_every_effect_has_consistent_arguments(self):
        for spec in BY_ID.values():
            names = spec.arg_names
            self.assertEqual(len(names), 3 * spec.colors + bool(spec.speed)
                             + bool(spec.directions) + bool(spec.period), spec.id)


if __name__ == "__main__":
    unittest.main()
