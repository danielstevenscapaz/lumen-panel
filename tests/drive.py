"""Drive the real UI against the real daemon, for a manual end-to-end check.

    python tests/drive.py          (or: make test-hw)

This touches connected hardware: it switches effects, colours, DPI and polling
rate, then restores the state it found before exiting. Profiles, screenshots and
configuration all live in a temporary directory, so nothing in the user's real
``~/.config/lumen-panel`` is changed. It needs a running daemon and at least one
device; without them it reports that and exits 0.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import lumen_panel  # noqa: E402,F401  (pins the GTK versions)
from gi.repository import Adw, Gdk, GLib  # noqa: E402

from lumen_panel.app import LumenPanelApp, make_backend  # noqa: E402
from lumen_panel.backend import rgb_to_hex  # noqa: E402
from lumen_panel.profiles import Config, ProfileStore  # noqa: E402

OUT = Path(tempfile.mkdtemp(prefix="lumen-panel-test-"))
PROFILE = "Verification"
CLASSES = ("io.github.danielstevenscapaz.LumenPanel", "lumen-panel")


def hypr(*args) -> str:
    try:
        return subprocess.run(["hyprctl", *args], capture_output=True, text=True).stdout
    except OSError:
        return ""


def window() -> dict | None:
    try:
        clients = json.loads(hypr("clients", "-j"))
    except ValueError:
        return None
    return next((c for c in clients if c.get("class") in CLASSES), None)


def float_window(width=740, height=520) -> None:
    client = window()
    if not client:
        return
    addr = client["address"]
    hypr("dispatch", f'hl.dsp.window.float({{ window = "address:{addr}" }})')
    hypr("dispatch", f'hl.dsp.window.resize({{ window = "address:{addr}", x = {width}, y = {height} }})')


def shot(name: str) -> None:
    client = window()
    if not client:
        return
    at, size = client["at"], client["size"]
    path = OUT / name
    try:
        subprocess.run(
            ["grim", "-g", f"{at[0]},{at[1]} {size[0]}x{size[1]}", str(path)],
            check=False, timeout=15,
        )
    except (OSError, subprocess.SubprocessError):
        return
    if path.exists():
        print(f"  screenshot: {path}")


def describe(device) -> str:
    parts = [
        f"{zone.id}={zone.effect} {rgb_to_hex(zone.colors[0])} {zone.brightness:.0f}%"
        for zone in device.zones
    ]
    if device.dpi:
        parts.append(f"dpi={device.dpi[0]}x{device.dpi[1]}")
    if device.poll_rate:
        parts.append(f"poll={device.poll_rate}Hz")
    return f"{device.name}: " + ", ".join(parts)


def read_device(backend, predicate) -> str:
    return describe(next(d for d in backend.devices() if predicate(d)))


def main() -> int:
    backend = make_backend()
    status = backend.status()
    if not status.ok:
        print(f"skipping: {status.message}")
        return 0

    store = Path(tempfile.mkdtemp(prefix="lumen-panel-conf-"))
    config = Config(store)
    backend.poll_overrides = config.poll_rate_overrides()
    app = LumenPanelApp(backend, ProfileStore(store), config)
    devices = backend.devices()
    originals = [device.snapshot() for device in devices]
    kinds = {device.type for device in devices}
    print(f"derived state: {', '.join(d.type for d in devices)}")
    print(f"temporary output: {OUT}")

    def page(kind: str):
        win = app.window
        serial = next(d.serial for d in win.devices if d.type == kind)
        row = next(r for r in win.rows if r.get_name() == serial)
        win.device_list.select_row(row)
        return win.pages[win.selected]

    def arrange() -> None:
        float_window()
        print("sidebar:", [row.get_title() for row in app.window.rows])
        print("selected:", app.window.selected)

    def save() -> None:
        app.window._save_profile(PROFILE)
        path = app.window.profiles._path(PROFILE)
        data = json.loads(path.read_text())
        print("profile saved:", path.name, "| devices:", len(data["devices"]))

    def edit_keyboard() -> None:
        if "keyboard" not in kinds:
            raise Skip("no keyboard connected")
        keyboard = page("keyboard")
        index = next(i for i, e in enumerate(keyboard._zone.effects) if e.id == "static")
        keyboard.effect_row.set_selected(index)
        rgba = Gdk.RGBA()
        rgba.parse("#ff0000")
        keyboard.color_rows[0][1].set_rgba(rgba)
        keyboard.brightness_scale.set_value(40)

    def check_keyboard() -> None:
        print("after UI change:", read_device(backend, lambda d: d.type == "keyboard"))
        shot("ui-keyboard.png")

    def edit_mouse() -> None:
        if "mouse" not in kinds:
            raise Skip("no mouse connected")
        mouse = page("mouse")
        if mouse.stage_rows:
            mouse.stage_rows[min(2, len(mouse.stage_rows) - 1)]["radio"].set_active(True)

    def check_mouse() -> None:
        print("after DPI stage:", read_device(backend, lambda d: d.type == "mouse"))
        shot("ui-mouse.png")

    def apply() -> None:
        app.window.apply_profile(PROFILE)

    def check_apply() -> None:
        for kind in sorted(kinds):
            print(f"after apply ({kind}):", read_device(backend, lambda d, k=kind: d.type == k))
        shot("ui-profile-menu.png")

    def restore() -> None:
        for device, snap in zip(backend.devices(), originals):
            for note in device.restore(snap):
                print(f"  note: {note}")
        print("restored:", ", ".join(describe(d) for d in backend.devices()))

    steps = [
        ("arrange window", arrange),
        ("save profile", save),
        ("set keyboard to static red", edit_keyboard),
        ("read back", check_keyboard),
        ("switch mouse DPI stage", edit_mouse),
        ("read back", check_mouse),
        ("apply profile", apply),
        ("read back", check_apply),
        ("restore original state", restore),
    ]
    plan: list[tuple[str, object]] = []
    failures = []

    def run(index: int) -> bool:
        if index >= len(plan):
            app.quit()
            return False
        label, action = plan[index]
        print(f"\n== {label}")
        try:
            action()
        except Skip as exc:
            print(f"  skipped: {exc}")
        except Exception:  # keep going so the remaining checks still run
            failures.append(label)
            traceback.print_exc()
        GLib.timeout_add(1000, run, index + 1)
        return False

    def on_startup(_app) -> None:
        plan.extend(steps)
        GLib.timeout_add(1500, run, 0)

    app.connect("startup", on_startup)
    app.run(["lumen-panel"])
    if failures:
        print(f"\nfailed steps: {', '.join(failures)}")
        return 1
    print("\nall steps passed")
    return 0


class Skip(Exception):
    """A step that needs hardware this machine does not have."""


if __name__ == "__main__":
    sys.exit(main())
