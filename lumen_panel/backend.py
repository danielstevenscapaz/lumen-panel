"""Transport-independent model of the openrazer daemon.

The UI is written against these classes only.  ``dbus.py`` talks to the real
daemon and ``mock.py`` fakes it in memory; both share the discovery and state
keeping that lives here.
"""

from __future__ import annotations

import abc
from dataclasses import dataclass, replace

from .effects import COLOR_SLOTS, EFFECTS, EffectSpec

RGB = tuple[int, int, int]
BLACK: RGB = (0, 0, 0)
MISC = "razer.device.misc"
DPI = "razer.device.dpi"
CUSTOM = "razer.device.lighting.custom"
BRIGHTNESS = "razer.device.lighting.brightness"
GAME_MODE = "razer.device.led.gamemode"
MACRO_MODE = "razer.device.led.macromode"
POWER = "razer.device.power"
# Used by the daemon when a device has setPollRate but no explicit POLL_RATES.
DEFAULT_POLL_RATES = [125, 500, 1000]


class RazerError(Exception):
    """A daemon call failed, or the device does not support it."""


@dataclass(frozen=True)
class MethodSig:
    name: str
    args: tuple[tuple[str, str], ...] = ()  # (argument name, D-Bus type)


@dataclass
class Status:
    ok: bool
    kind: str  # "ok" | "no-daemon" | "no-devices" | "error"
    message: str
    detail: str = ""


def hex_to_rgb(value: str) -> RGB:
    value = value.lstrip("#")
    if len(value) != 6:
        return BLACK
    try:
        return tuple(int(value[i : i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]
    except ValueError:
        return BLACK


def rgb_to_hex(rgb: RGB) -> str:
    return "#%02x%02x%02x" % tuple(max(0, min(255, int(c))) for c in rgb)


class Zone:
    """One lighting zone of a device (backlight, logo, scroll wheel, ...)."""

    ZONE_ORDER = (
        "backlight", "logo", "scroll", "left", "right", "underglow",
        "front", "charging", "fast_charging", "fully_charged",
    )
    # lighting interfaces that are not zones
    SKIP = frozenset({"brightness", "custom", "kraken", "channel", "power", "profile_led"})
    LABELS = {
        "backlight": "Backlight",
        "scroll": "Scroll wheel",
        "left": "Left side",
        "right": "Right side",
        "fast_charging": "Fast charging",
        "fully_charged": "Fully charged",
    }

    def __init__(self, device: "Device", zone_id: str, iface: str, prefix: str):
        self.device = device
        self.id = zone_id
        self.iface = iface
        self.prefix = prefix
        self.label = self.LABELS.get(zone_id, zone_id.replace("_", " ").capitalize())
        self.effects: list[EffectSpec] = []
        self._sigs: dict[str, tuple[str, MethodSig]] = {}
        self._brightness: tuple[str, str, str] | None = None
        self.effect = ""
        self.effect_known = False  # False on interfaces without an effect getter
        self.colors: list[RGB] = [BLACK, BLACK, BLACK]
        self.speed = 1
        self.direction = 1
        self.period = 0.5  # ripple only; the daemon has no getter for it
        self.brightness: float | None = None

    @property
    def has_brightness(self) -> bool:
        return self._brightness is not None

    def spec(self, effect_id: str) -> EffectSpec | None:
        return next((e for e in self.effects if e.id == effect_id), None)

    def discover(self) -> None:
        """Work out which effects and brightness control this zone has."""
        dev = self.device
        zone_methods = dev.methods(self.iface)
        custom = dev.methods(CUSTOM)
        self.effects, self._sigs = [], {}
        for spec in EFFECTS:
            method = "set" + self.prefix + spec.method
            for iface, methods in ((self.iface, zone_methods), (CUSTOM, custom)):
                sig = methods.get(method)
                if sig is not None:
                    # Some devices expose a colour-less variant of an effect
                    # (BlackWidow 2013's setStatic/setPulsate take no args).
                    # Trust the introspected signature over the catalogue.
                    slots = {COLOR_SLOTS.index(name) // 3 for name, _ in sig.args if name in COLOR_SLOTS}
                    color_count = max(slots) + 1 if slots else 0
                    actual = replace(spec, colors=color_count) if color_count != spec.colors else spec
                    self.effects.append(actual)
                    self._sigs[spec.id] = (iface, sig)
                    break
        p = self.prefix
        if f"get{p}Brightness" in zone_methods:
            self._brightness = (self.iface, f"get{p}Brightness", f"set{p}Brightness")
        elif self.id == "backlight" and "getBrightness" in dev.methods(BRIGHTNESS):
            self._brightness = (BRIGHTNESS, "getBrightness", "setBrightness")
        else:
            self._brightness = None

    def refresh(self) -> None:
        """Read the current effect, colours, speed, direction and brightness."""
        dev, p = self.device, self.prefix
        methods = dev.methods(self.iface)
        g = "get" + p
        if g + "Effect" in methods:
            self.effect = dev.call(self.iface, g + "Effect")
            self.effect_known = True
        if g + "EffectColors" in methods:
            raw = list(dev.call(self.iface, g + "EffectColors"))
            colors = [tuple(raw[i : i + 3]) for i in range(0, min(len(raw), 9), 3)]
            self.colors = (colors + [BLACK, BLACK, BLACK])[:3]  # type: ignore[assignment]
        if g + "EffectSpeed" in methods:
            self.speed = int(dev.call(self.iface, g + "EffectSpeed"))
        if g + "WaveDir" in methods:
            self.direction = int(dev.call(self.iface, g + "WaveDir"))
        if self._brightness:
            self.brightness = float(dev.call(self._brightness[0], self._brightness[1]))

    def apply(self, effect: str, colors=None, speed=None, direction=None, period=None) -> None:
        """Set an effect; arguments are matched to the daemon's signature."""
        entry = self._sigs.get(effect)
        if entry is None:
            raise RazerError(f"{self.label} does not support the {effect} effect")
        iface, sig = entry
        colors = list(colors or self.colors)
        colors = (colors + [BLACK, BLACK, BLACK])[:3]
        args = []
        for name, _type in sig.args:
            if name in COLOR_SLOTS:
                index, channel = divmod(COLOR_SLOTS.index(name), 3)
                args.append(int(colors[index][channel]))
            elif name == "speed":
                args.append(int(self.speed if speed is None else speed))
            elif name == "direction":
                args.append(int(self.direction if direction is None else direction))
            elif name == "refresh_rate":
                args.append(float(self.period if period is None else period))
            else:
                raise RazerError(f"unexpected argument {name!r} for {sig.name}")
        try:
            self.device.backend.set_sync_effects(False)
        except RazerError:
            pass
        self.device.call(iface, sig.name, *args)
        self.effect = effect
        self.effect_known = True
        self.colors = [tuple(int(c) for c in rgb) for rgb in colors]  # type: ignore[misc]
        if speed is not None:
            self.speed = int(speed)
        if direction is not None:
            self.direction = int(direction)
        if period is not None:
            self.period = float(period)

    def set_brightness(self, value: float) -> None:
        if not self._brightness:
            raise RazerError(f"{self.label} has no brightness control")
        value = max(0.0, min(100.0, float(value)))
        self.device.call(self._brightness[0], self._brightness[2], value)
        self.brightness = value

    def state(self) -> dict:
        return {
            "effect": self.effect,
            "colors": [rgb_to_hex(c) for c in self.colors],
            "speed": self.speed,
            "direction": self.direction,
            "period": self.period,
            "brightness": self.brightness,
        }

    def restore(self, data: dict) -> list[str]:
        if not data.get("effect"):
            return []  # this interface had no read-back and nothing was ever set
        notes = []
        spec = self.spec(data.get("effect", ""))
        if spec is None:
            return [f"{self.label}: effect {data.get('effect')!r} is not supported"]
        try:
            self.apply(
                spec.id,
                colors=[hex_to_rgb(c) for c in data.get("colors", [])],
                speed=data.get("speed"),
                direction=data.get("direction"),
                period=data.get("period"),
            )
        except RazerError as exc:
            notes.append(f"{self.label}: {exc}")
        brightness = data.get("brightness")
        if brightness is not None and self._brightness:
            try:
                self.set_brightness(float(brightness))
            except RazerError as exc:
                notes.append(f"{self.label}: {exc}")
        return notes


class Device(abc.ABC):
    """A Razer device: lighting zones, DPI and polling rate."""

    def __init__(self, backend: "Backend", serial: str):
        self.backend = backend
        self.serial = serial
        self.name = ""
        self.type = ""
        self.firmware = ""
        self.driver_version = ""
        self.zones: list[Zone] = []
        self.dpi: tuple[int, int] | None = None
        self.dpi_max: int | None = None
        self.dpi_xy = False
        self.poll_rate: int | None = None
        self.poll_rates: list[int] = []
        self.poll_rates_reported = False
        self.game_mode: bool | None = None
        self.macro_mode: bool | None = None
        self.battery: float | None = None  # -1.0 means the level is unknown
        self.charging: bool | None = None
        self._dpi_iface = DPI

    # -- transport, implemented by dbus.py / mock.py -------------------------
    @abc.abstractmethod
    def interfaces(self) -> list[str]:
        """Names of the D-Bus interfaces the device exposes."""

    @abc.abstractmethod
    def methods(self, iface: str) -> dict[str, MethodSig]:
        """Methods of one interface, with their argument signatures."""

    @abc.abstractmethod
    def call(self, iface: str, method: str, *args):
        """Call a method; raises RazerError when the daemon refuses."""

    # -- state ---------------------------------------------------------------
    def refresh(self) -> None:
        methods = self.methods(MISC)
        self.name = self.call(MISC, "getDeviceName")
        self.type = self.call(MISC, "getDeviceType")
        if "getFirmware" in methods:
            self.firmware = self.call(MISC, "getFirmware")
        if "getDriverVersion" in methods:
            self.driver_version = self.call(MISC, "getDriverVersion")
        self._discover_zones()
        for zone in self.zones:
            zone.refresh()
        self._refresh_dpi()
        self._refresh_poll()
        self._refresh_game_mode()
        self._refresh_macro_mode()
        self._refresh_battery()

    def _discover_zones(self) -> None:
        found: dict[str, Zone] = {}
        for iface in self.interfaces():
            if not iface.startswith("razer.device.lighting."):
                continue
            zone_id = iface.rsplit(".", 1)[1]
            if zone_id in Zone.SKIP:
                continue
            if zone_id in ("chroma", "bw2013"):
                zone_id, prefix = "backlight", ""
            else:
                prefix = "".join(part.capitalize() for part in zone_id.split("_"))
            found[zone_id] = Zone(self, zone_id, iface, prefix)
        order = Zone.ZONE_ORDER
        zones = sorted(found.values(), key=lambda z: (order.index(z.id) if z.id in order else len(order), z.id))
        self.zones = []
        for zone in zones:
            zone.discover()
            if zone.effects or zone.has_brightness:
                self.zones.append(zone)

    def _refresh_dpi(self) -> None:
        self.dpi = None
        for iface in (DPI, MISC):
            methods = self.methods(iface)
            if "getDPI" not in methods:
                continue
            self._dpi_iface = iface
            self.dpi_max = int(self.call(iface, "maxDPI")) if "maxDPI" in methods else None
            values = [int(v) for v in self.call(iface, "getDPI")]
            x = values[0] if values else 0
            y = values[1] if len(values) > 1 else 0
            self.dpi_xy = y > 0  # X-only devices report a Y of 0
            self.dpi = (x, y if self.dpi_xy else x)
            return

    def set_dpi(self, x: int, y: int | None = None) -> None:
        if self.dpi is None:
            raise RazerError("DPI is not supported by this device")
        x = int(x)
        y = x if (y is None or not self.dpi_xy) else int(y)
        if self.dpi == (x, y):
            return  # some devices reject a write of the value they already have
        self.call(self._dpi_iface, "setDPI", x, y)
        self.dpi = (x, y)

    def _refresh_poll(self) -> None:
        methods = self.methods(MISC)
        self.poll_rate = None
        self.poll_rates = []
        if "getPollRate" not in methods:
            return
        self.poll_rate = int(self.call(MISC, "getPollRate"))
        if "getSupportedPollRates" in methods:
            self.poll_rates = sorted(int(r) for r in self.call(MISC, "getSupportedPollRates"))
            self.poll_rates_reported = True
        else:
            self.poll_rates = list(DEFAULT_POLL_RATES)
            self.poll_rates_reported = False
        override = self.backend.poll_overrides.get(self.serial)
        if override:
            self.poll_rates = sorted(int(r) for r in override)
        if self.poll_rate not in self.poll_rates:
            self.poll_rates = sorted({*self.poll_rates, self.poll_rate})

    def set_poll_rate(self, hz: int) -> None:
        if self.poll_rate is None:
            raise RazerError("Polling rate is not supported by this device")
        hz = int(hz)
        if self.poll_rate == hz:
            return
        self.call(MISC, "setPollRate", hz)
        self.poll_rate = hz

    def _refresh_game_mode(self) -> None:
        methods = self.methods(GAME_MODE)
        self.game_mode = bool(self.call(GAME_MODE, "getGameMode")) if "getGameMode" in methods else None

    def set_game_mode(self, enabled: bool) -> None:
        if self.game_mode is None:
            raise RazerError("Game mode is not supported by this device")
        if self.game_mode == bool(enabled):
            return
        self.call(GAME_MODE, "setGameMode", bool(enabled))
        self.game_mode = bool(enabled)

    def _refresh_macro_mode(self) -> None:
        methods = self.methods(MACRO_MODE)
        self.macro_mode = bool(self.call(MACRO_MODE, "getMacroMode")) if "getMacroMode" in methods else None

    def set_macro_mode(self, enabled: bool) -> None:
        if self.macro_mode is None:
            raise RazerError("Macro mode is not supported by this device")
        if self.macro_mode == bool(enabled):
            return
        self.call(MACRO_MODE, "setMacroMode", bool(enabled))
        self.macro_mode = bool(enabled)

    def _refresh_battery(self) -> None:
        """Battery level (0-100, or -1.0 when the device reports none)."""
        methods = self.methods(POWER)
        self.battery = self.charging = None
        if "getBattery" not in methods:
            return
        try:
            self.battery = float(self.call(POWER, "getBattery"))
        except (RazerError, ValueError):
            return
        if "isCharging" in methods:
            try:
                self.charging = bool(self.call(POWER, "isCharging"))
            except RazerError:
                self.charging = None

    # -- profiles ------------------------------------------------------------
    def snapshot(self) -> dict:
        return {
            "serial": self.serial,
            "name": self.name,
            "type": self.type,
            "zones": {zone.id: zone.state() for zone in self.zones},
            "dpi": list(self.dpi) if self.dpi else None,
            "poll_rate": self.poll_rate,
            "game_mode": self.game_mode,
            "macro_mode": self.macro_mode,
        }

    def restore(self, snap: dict) -> list[str]:
        """Apply a profile snapshot; returns human readable notes about skips."""
        notes = []
        zones = {zone.id: zone for zone in self.zones}
        for zone_id, data in snap.get("zones", {}).items():
            zone = zones.get(zone_id)
            if zone is None:
                notes.append(f"{self.name}: zone {zone_id} is not available")
                continue
            notes += zone.restore(data)
        dpi = snap.get("dpi")
        if dpi and self.dpi is not None:
            try:
                self.set_dpi(int(dpi[0]), int(dpi[1]) if len(dpi) > 1 else None)
            except (RazerError, ValueError) as exc:
                notes.append(f"{self.name}: DPI: {exc}")
        rate = snap.get("poll_rate")
        if rate and self.poll_rate is not None:
            try:
                self.set_poll_rate(int(rate))
            except (RazerError, ValueError) as exc:
                notes.append(f"{self.name}: polling rate: {exc}")
        mode = snap.get("game_mode")
        if mode is not None and self.game_mode is not None:
            try:
                self.set_game_mode(bool(mode))
            except (RazerError, ValueError) as exc:
                notes.append(f"{self.name}: game mode: {exc}")
        mode = snap.get("macro_mode")
        if mode is not None and self.macro_mode is not None:
            try:
                self.set_macro_mode(bool(mode))
            except (RazerError, ValueError) as exc:
                notes.append(f"{self.name}: macro mode: {exc}")
        return notes


class Backend(abc.ABC):
    """Where devices come from: the daemon over D-Bus, or a mock."""

    label = "backend"
    # serial -> supported polling rates, set by the app from its config file
    poll_overrides: dict[str, list[int]] = {}

    @abc.abstractmethod
    def status(self) -> Status:
        """Is the daemon usable, and are there any devices?"""

    @abc.abstractmethod
    def devices(self) -> list[Device]:
        """All connected devices, fully refreshed."""

    def watch(self, callback) -> None:
        """Call ``callback`` (on the main loop) whenever devices change."""

    def set_sync_effects(self, enabled: bool) -> None:
        """Turn daemon-side effect syncing on or off."""
