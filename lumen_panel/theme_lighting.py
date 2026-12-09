"""Lighting that follows the Omarchy theme.

Zones whose current effect takes colours keep that effect and just take the
theme's colours; zones on a colour-less effect (spectrum, wave, random
breathing) switch to static, since those effects ignore colours entirely.
"""

from __future__ import annotations

from .backend import Device, RazerError, hex_to_rgb
from .theme import palette

# Fallbacks for the second colour of dual-colour effects.
SECONDARY = ("cyan", "blue", "magenta", "green")


def theme_colors(colors: dict | None = None) -> list[tuple[int, int, int]]:
    """(accent, contrast, accent) as the colour slots for any effect."""
    p = palette() if colors is None else colors
    accent = hex_to_rgb(p.get("accent") or "#e3b341")
    contrast = next((hex_to_rgb(p[k]) for k in SECONDARY if p.get(k)), None)
    contrast = contrast or hex_to_rgb(p.get("foreground") or "#ffffff")
    return [accent, contrast, accent]


def apply_to_device(device: Device, colors: dict | None = None) -> list[str]:
    notes = []
    slots = theme_colors(colors)
    for zone in device.zones:
        spec = zone.spec(zone.effect)
        if spec is None or spec.colors == 0:
            spec = zone.spec("static") or next((e for e in zone.effects if e.colors), None)
        if spec is None:
            continue
        try:
            zone.apply(spec.id, colors=slots)
        except RazerError as exc:
            notes.append(f"{device.name}: {exc}")
    return notes


def apply_to_all(backend) -> list[str]:
    status = backend.status()
    if not status.ok:
        return [status.message]
    notes = []
    for device in backend.devices():
        notes += apply_to_device(device)
    return notes


def apply_theme_lighting() -> int:
    """Headless entry point for --apply-theme and the omarchy theme-set hook."""
    import sys

    from .app import make_backend

    notes = apply_to_all(make_backend())
    for note in notes:
        print(f"lumen-panel: {note}", file=sys.stderr)
    if not notes:
        print("Lighting now follows the Omarchy theme.")
    return 1 if notes else 0
