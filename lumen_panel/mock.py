"""In-memory stand-in for the daemon, for UI work without hardware.

``python -m lumen_panel --mock`` starts the panel against two fake devices
modelled on a DeathAdder Chroma and an Ornata V2.  The mock answers the same
method names and signatures as the daemon, so the shared model code in
``backend.py`` runs unchanged.
"""

from __future__ import annotations

from .backend import (
    BLACK, BRIGHTNESS, CUSTOM, DPI, GAME_MODE, MACRO_MODE, MISC, POWER,
    Backend, Device, MethodSig, RazerError, Status,
)
from .effects import BY_ID, COLOR_SLOTS, EFFECTS

MOUSE_EFFECTS = ["none", "static", "breathSingle", "breathMono", "blinking", "spectrum"]
KEYBOARD_EFFECTS = [
    "none", "static", "spectrum", "wave", "wheel", "breathSingle", "breathDual",
    "breathTriple", "breathRandom", "blinking", "reactive", "ripple",
    "rippleRandomColour", "starlightSingle", "starlightDual", "starlightRandom",
]


def _zone(zone_id, iface, prefix, effects, effect="static", color=(227, 179, 65), brightness=None,
          readable=True, arg_overrides=None):
    return {
        "id": zone_id,
        "iface": iface,
        "prefix": prefix,
        "effects": effects,
        "readable": readable,
        "arg_overrides": arg_overrides or {},
        "state": {
            "effect": effect,
            "colors": [*color, 0, 0, 0, 0, 0, 0],
            "speed": 1,
            "direction": 1,
            "brightness": brightness,
        },
    }


MOCK_DEVICES = [
    {
        "serial": "MOCK-MOUSE-0001",
        "name": "Razer DeathAdder Chroma",
        "type": "mouse",
        "firmware": "v1.4",
        "driver": "mock",
        "zones": [
            _zone("logo", "razer.device.lighting.logo", "Logo", MOUSE_EFFECTS, brightness=75.0),
            _zone("scroll", "razer.device.lighting.scroll", "Scroll", MOUSE_EFFECTS, brightness=75.0),
        ],
        "dpi_max": 10000,
        "dpi": [1800, 1800],
        "poll_rates": [125, 500, 1000],
        "poll_rate": 500,
        "brightness": None,
        "battery": 87.0,
        "charging": False,
    },
    {
        "serial": "MOCK-KEYBOARD-0001",
        "name": "Razer Ornata V2",
        "type": "keyboard",
        "firmware": "v1.1",
        "driver": "mock",
        "zones": [_zone("backlight", "razer.device.lighting.chroma", "", KEYBOARD_EFFECTS, effect="reactive")],
        "dpi_max": None,
        "dpi": None,
        "poll_rates": [],
        "poll_rate": None,
        "brightness": 75.0,
        "game_mode": False,
        "macro_mode": False,
    },
    {
        "serial": "MOCK-NAGAHEX-0001",
        "name": "Razer Naga Hex V2",
        "type": "mouse",
        "firmware": "v1.0",
        "driver": "mock",
        "zones": [
            _zone("logo", "razer.device.lighting.logo", "Logo", MOUSE_EFFECTS, brightness=100.0),
            _zone("scroll", "razer.device.lighting.scroll", "Scroll", MOUSE_EFFECTS, brightness=100.0),
        ],
        "dpi_max": 16000,
        "dpi": [1600, 1600],
        "poll_rates": [125, 500, 1000],
        "poll_rate": 1000,
        "brightness": None,
        "battery": -1.0,
        "charging": True,
    },
    {
        "serial": "MOCK-BW2013-0001",
        "name": "Razer BlackWidow Ultimate 2013",
        "type": "keyboard",
        "firmware": "v1.0",
        "driver": "mock",
        "zones": [_zone(
            "backlight", "razer.device.lighting.bw2013", "", ["pulsate", "static"],
            effect="pulsate", readable=False, arg_overrides={"static": ()},
        )],
        "dpi_max": None,
        "dpi": None,
        "poll_rates": [],
        "poll_rate": None,
        "brightness": None,
        "game_mode": False,
        "macro_mode": False,
    },
]


def _sig(name, args=()):
    return MethodSig(name, tuple(args))


def _arg_types(names):
    return tuple(
        (n, "d" if n == "refresh_rate" else "i" if n in ("speed", "direction") else "y") for n in names
    )


class MockDevice(Device):
    def __init__(self, backend: "MockBackend", spec: dict):
        super().__init__(backend, spec["serial"])
        self.spec = spec
        self._dpi = list(spec.get("dpi") or [])
        self._poll = spec.get("poll_rate")
        self._brightness = spec.get("brightness")
        self._game_mode = spec.get("game_mode")
        self._macro_mode = spec.get("macro_mode")
        self._battery = spec.get("battery")
        self._charging = spec.get("charging")
        self._ifaces: dict[str, dict[str, MethodSig]] = {
            MISC: {name: _sig(name) for name in (
                "getDeviceName", "getDeviceType", "getSerial", "getFirmware", "getDriverVersion",
            )}
        }
        if self._poll is not None:
            self._ifaces[MISC].update({
                "getPollRate": _sig("getPollRate"),
                "setPollRate": _sig("setPollRate", (("rate", "q"),)),
                "getSupportedPollRates": _sig("getSupportedPollRates"),
            })
        if self._dpi:
            self._ifaces[DPI] = {
                "maxDPI": _sig("maxDPI"),
                "getDPI": _sig("getDPI"),
                "setDPI": _sig("setDPI", (("dpi_x", "q"), ("dpi_y", "q"))),
            }
        for zone in spec["zones"]:
            p, iface = zone["prefix"], zone["iface"]
            methods = {}
            if zone.get("readable", True):
                methods.update({
                    f"get{p}Effect": _sig(f"get{p}Effect"),
                    f"get{p}EffectColors": _sig(f"get{p}EffectColors"),
                    f"get{p}EffectSpeed": _sig(f"get{p}EffectSpeed"),
                    f"get{p}WaveDir": _sig(f"get{p}WaveDir"),
                })
            if zone["state"]["brightness"] is not None:
                methods[f"get{p}Brightness"] = _sig(f"get{p}Brightness")
                methods[f"set{p}Brightness"] = _sig(f"set{p}Brightness", (("brightness", "d"),))
            self._ifaces[iface] = methods
            for effect_id in zone["effects"]:
                effect = BY_ID[effect_id]
                names = zone.get("arg_overrides", {}).get(effect_id, effect.arg_names)
                sig = _sig("set" + p + effect.method, _arg_types(names))
                # The daemon exposes ripple on a separate interface.
                target = CUSTOM if effect.period else iface
                self._ifaces.setdefault(target, {})[sig.name] = sig
        if self._brightness is not None:
            self._ifaces[BRIGHTNESS] = {
                "getBrightness": _sig("getBrightness"),
                "setBrightness": _sig("setBrightness", (("brightness", "d"),)),
            }
        if self._game_mode is not None:
            self._ifaces[GAME_MODE] = {
                "getGameMode": _sig("getGameMode"),
                "setGameMode": _sig("setGameMode", (("enable", "b"),)),
            }
        if self._macro_mode is not None:
            self._ifaces[MACRO_MODE] = {
                "getMacroMode": _sig("getMacroMode"),
                "setMacroMode": _sig("setMacroMode", (("enable", "b"),)),
            }
        if self._battery is not None:
            self._ifaces[POWER] = {
                "getBattery": _sig("getBattery"),
                "isCharging": _sig("isCharging"),
            }

    def interfaces(self) -> list[str]:
        return list(self._ifaces)

    def methods(self, iface: str) -> dict[str, MethodSig]:
        return self._ifaces.get(iface, {})

    def _zone_for(self, iface: str) -> dict:
        zone = next((z for z in self.spec["zones"] if z["iface"] == iface), None)
        return zone or self.spec["zones"][0]

    def call(self, iface: str, method: str, *args):
        sig = self.methods(iface).get(method)
        if sig is None:
            raise RazerError(f"{self.name} does not support {method}")
        if method.startswith(("get", "is", "has")) or method == "maxDPI":
            return self._get(iface, method)
        if method == "setDPI":
            self._dpi = [int(args[0]), int(args[1])]
        elif method == "setGameMode":
            self._game_mode = bool(args[0])
        elif method == "setMacroMode":
            self._macro_mode = bool(args[0])
        elif method == "setPollRate":
            if int(args[0]) not in self.spec["poll_rates"]:
                raise RazerError(f"Poll rate {args[0]} is not allowed")
            self._poll = int(args[0])
        elif method.endswith("Brightness"):
            value = max(0.0, min(100.0, float(args[0])))
            if iface == BRIGHTNESS:
                self._brightness = value
            else:
                self._zone_for(iface)["state"]["brightness"] = value
        else:
            zone = self._zone_for(iface)
            state = zone["state"]
            effect = next(e for e in EFFECTS if "set" + zone["prefix"] + e.method == method)
            values = dict(zip((n for n, _ in sig.args), args))
            state["effect"] = effect.id
            state["colors"] = [int(values.get(slot, 0)) for slot in COLOR_SLOTS]
            if "speed" in values:
                state["speed"] = int(values["speed"])
            if "direction" in values:
                state["direction"] = int(values["direction"])
        return None

    def _get(self, iface: str, method: str):
        if iface == MISC:
            return {
                "getDeviceName": self.spec["name"],
                "getDeviceType": self.spec["type"],
                "getSerial": self.serial,
                "getFirmware": self.spec["firmware"],
                "getDriverVersion": self.spec["driver"],
                "getPollRate": self._poll,
                "getSupportedPollRates": list(self.spec.get("poll_rates", [])),
            }[method]
        if iface == DPI:
            return {"maxDPI": self.spec["dpi_max"], "getDPI": list(self._dpi)}[method]
        if iface == BRIGHTNESS:
            return self._brightness
        if iface == GAME_MODE:
            return self._game_mode
        if iface == MACRO_MODE:
            return self._macro_mode
        if iface == POWER:
            return {"getBattery": self._battery, "isCharging": self._charging}[method]
        zone = self._zone_for(iface)
        p, state = zone["prefix"], zone["state"]
        return {
            f"get{p}Effect": state["effect"],
            f"get{p}EffectColors": list(state["colors"]),
            f"get{p}EffectSpeed": state["speed"],
            f"get{p}WaveDir": state["direction"],
            f"get{p}Brightness": state["brightness"],
        }[method]


class MockBackend(Backend):
    label = "mock backend"

    def __init__(self, devices=None):
        self.specs = MOCK_DEVICES if devices is None else devices

    def status(self) -> Status:
        if not self.specs:
            return Status(False, "no-devices", "No Razer devices found", "This is the simulated empty state.")
        return Status(True, "ok", "mock backend", f"{len(self.specs)} simulated device(s)")

    def devices(self) -> list[Device]:
        found = []
        for spec in self.specs:
            device = MockDevice(self, spec)
            device.refresh()
            found.append(device)
        return found
