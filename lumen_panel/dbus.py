"""D-Bus transport for the openrazer daemon on the session bus.

Nothing here guesses the API: interfaces, methods and argument signatures come
from ``org.freedesktop.DBus.Introspectable`` on the running daemon.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET

from gi.repository import Gio, GLib

from .backend import Backend, Device, MethodSig, RazerError, Status

# openrazer 3.x owns "org.razer"; older releases used the second name.
BUS_NAMES = ("org.razer", "org.zuwwark0s.openrazer")
MANAGER_PATH = "/org/razer"
DEVICE_PATH = "/org/razer/device/"
DBUS = "org.freedesktop.DBus"
DBUS_PATH = "/org/freedesktop/DBus"
CALL_TIMEOUT_MS = 5000

_ERROR_PREFIX = re.compile(r"^\w*Error:\s*")


def _clean_error(message: str) -> str:
    """Daemon errors arrive as Python tracebacks; keep the last line."""
    lines = [line.strip() for line in message.splitlines() if line.strip()]
    return _ERROR_PREFIX.sub("", lines[-1] if lines else message)


class DbusBackend(Backend):
    label = "openrazer daemon"

    def __init__(self):
        self.conn = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        self.bus_name = next((name for name in BUS_NAMES if self._has_owner(name)), BUS_NAMES[0])
        self._subscriptions: list[int] = []

    def _has_owner(self, name: str) -> bool:
        try:
            result = self.conn.call_sync(
                DBUS, DBUS_PATH, DBUS, "NameHasOwner",
                GLib.Variant("(s)", (name,)), GLib.VariantType.new("(b)"),
                Gio.DBusCallFlags.NONE, CALL_TIMEOUT_MS, None,
            )
        except GLib.Error:
            return False
        return bool(result.unpack()[0])

    def call(self, path: str, iface: str, method: str, args=(), in_sig: str = ""):
        try:
            params = GLib.Variant(f"({in_sig})", tuple(args)) if in_sig else None
        except (TypeError, ValueError, OverflowError) as exc:
            raise RazerError(f"bad arguments for {method}: {exc}") from None
        try:
            result = self.conn.call_sync(
                self.bus_name, path, iface, method, params, None,
                Gio.DBusCallFlags.NONE, CALL_TIMEOUT_MS, None,
            )
        except GLib.Error as exc:
            raise RazerError(_clean_error(exc.message)) from None
        out = result.unpack()
        return out[0] if len(out) == 1 else out

    def _serials(self) -> list[str]:
        return [str(s) for s in self.call(MANAGER_PATH, "razer.devices", "getDevices")]

    def set_sync_effects(self, enabled: bool) -> None:
        self.call(MANAGER_PATH, "razer.devices", "syncEffects", (bool(enabled),), "b")

    def status(self) -> Status:
        if not self._has_owner(self.bus_name):
            return Status(
                False, "no-daemon", "The openrazer daemon is not running",
                "Start it with:\n\nsystemctl --user enable --now openrazer-daemon",
            )
        try:
            version = self.call(MANAGER_PATH, "razer.daemon", "version")
            serials = self._serials()
        except RazerError as exc:
            return Status(False, "error", "Cannot talk to the openrazer daemon", str(exc))
        if not serials:
            return Status(
                False, "no-devices", "No Razer devices found",
                "Connect a Razer device and it will show up here.\n"
                "openrazer only sees devices that are plugged in.",
            )
        return Status(True, "ok", f"openrazer {version}", f"{len(serials)} device(s) on {self.bus_name}")

    def devices(self) -> list[Device]:
        found = []
        for serial in self._serials():
            try:
                device = DbusDevice(self, serial)
                device.refresh()
            except RazerError as exc:
                print(f"lumen-panel: skipping {serial}: {exc}")
                continue
            found.append(device)
        return found

    def introspect(self, path: str) -> dict[str, dict[str, MethodSig]]:
        xml = self.call(path, "org.freedesktop.DBus.Introspectable", "Introspect")
        try:
            root = ET.fromstring(xml)
        except ET.ParseError as exc:
            raise RazerError(f"unreadable introspection data for {path}: {exc}") from None
        interfaces: dict[str, dict[str, MethodSig]] = {}
        for iface in root.findall("interface"):
            methods = {}
            for method in iface.findall("method"):
                args = tuple(
                    (arg.get("name") or "", arg.get("type") or "")
                    for arg in method.findall("arg")
                    if arg.get("direction") == "in"
                )
                methods[method.get("name", "")] = MethodSig(method.get("name", ""), args)
            interfaces[iface.get("name", "")] = methods
        return interfaces

    def watch(self, callback) -> None:
        def notify(*_args) -> None:
            GLib.idle_add(callback)

        def owner_changed(_conn, _sender, _path, _iface, _signal, params) -> None:
            if params.unpack()[0] == self.bus_name:
                notify()

        for signal in ("device_added", "device_removed"):
            self._subscriptions.append(self.conn.signal_subscribe(
                self.bus_name, "razer.devices", signal, MANAGER_PATH, None,
                Gio.DBusSignalFlags.NONE, lambda *args: notify(),
            ))
        self._subscriptions.append(self.conn.signal_subscribe(
            DBUS, DBUS, "NameOwnerChanged", DBUS_PATH, None,
            Gio.DBusSignalFlags.NONE, owner_changed,
        ))


class DbusDevice(Device):
    def __init__(self, backend: DbusBackend, serial: str):
        super().__init__(backend, serial)
        self.path = DEVICE_PATH + serial
        self._ifaces = backend.introspect(self.path)

    def interfaces(self) -> list[str]:
        return list(self._ifaces)

    def methods(self, iface: str) -> dict[str, MethodSig]:
        return self._ifaces.get(iface, {})

    def call(self, iface: str, method: str, *args):
        sig = self.methods(iface).get(method)
        if sig is None:
            raise RazerError(f"{self.name or self.serial} does not support {method}")
        return self.backend.call(self.path, iface, method, args, "".join(t for _, t in sig.args))
