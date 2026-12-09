"""``lumen-panel --probe``: list devices and capabilities from the daemon."""

from __future__ import annotations

from .app import make_backend


def run_probe(mock: bool = False) -> int:
    backend = make_backend(mock)
    status = backend.status()
    print(f"backend : {backend.label}")
    print(f"status  : {status.message}")
    if status.detail:
        print(f"          {status.detail}")
    if not status.ok:
        return 1
    for device in backend.devices():
        path = getattr(device, "path", "")
        print(f"\n{device.name}  [{device.type}]")
        print(f"  serial {device.serial}{f'  ({path})' if path else ''}")
        print(f"  firmware {device.firmware}, driver {device.driver_version}")
        for zone in device.zones:
            brightness = f"{zone.brightness:.0f}%" if zone.brightness is not None else "n/a"
            colors = " ".join("#%02x%02x%02x" % c for c in zone.colors)
            print(f"  zone {zone.id:<10} effect={zone.effect:<10} colours={colors}  brightness={brightness}")
            print(f"       effects: {', '.join(e.label for e in zone.effects)}")
        if device.dpi is not None:
            axes = "separate X/Y" if device.dpi_xy else "X only"
            print(f"  dpi     : {device.dpi[0]} x {device.dpi[1]} (max {device.dpi_max}, {axes})")
        if device.poll_rate is not None:
            source = "" if device.poll_rates_reported else " (daemon defaults, not reported)"
            print(f"  polling : {device.poll_rate} Hz; supported: {device.poll_rates}{source}")
        if device.game_mode is not None:
            print(f"  game    : {'on' if device.game_mode else 'off'}")
        if device.macro_mode is not None:
            print(f"  macro   : {'on' if device.macro_mode else 'off'}")
        if device.battery is not None:
            level = f"{device.battery:.0f}%" if device.battery >= 0 else "unknown"
            print(f"  battery : {level}{', charging' if device.charging else ''}")
    return 0
