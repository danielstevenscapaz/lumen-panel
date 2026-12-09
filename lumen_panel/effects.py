"""Catalogue of the lighting effects the openrazer daemon knows about.

The daemon names an effect in camelCase (``breathDual``) and exposes it as a
D-Bus method made of the zone prefix plus the effect's method suffix
(``setLogoBreathDual``).  Which effects a zone really has is decided by
introspection, never by this table: an entry here only says what the effect is
called, how many colours it takes and which extra parameter it needs.  The
argument list of each call is read from the daemon's own signature.
"""

from __future__ import annotations

from dataclasses import dataclass

# (value, label) pairs as the driver understands them.
SPEED_REACTIVE = ((1, "Short"), (2, "Medium"), (3, "Long"))
SPEED_STARLIGHT = ((1, "Slow"), (2, "Medium"), (3, "Fast"))
DIRECTIONS = ((1, "Left to right"), (2, "Right to left"))
WHEEL_DIRECTIONS = ((1, "Right"), (2, "Left"))

COLOR_SLOTS = ("red", "green", "blue", "red1", "green1", "blue1", "red2", "green2", "blue2")


@dataclass(frozen=True)
class EffectSpec:
    id: str  # name used by the daemon, e.g. "breathDual"
    label: str  # what the user sees
    method: str  # method suffix, e.g. "BreathDual"
    colors: int = 0  # how many colours the effect takes
    speed: tuple = ()  # speed options, if the effect has a speed
    directions: tuple = ()  # direction options, if the effect has a direction
    period: bool = False  # ripple refresh rate in seconds

    @property
    def arg_names(self) -> tuple[str, ...]:
        """Argument names in the order the daemon expects them."""
        names = COLOR_SLOTS[: 3 * self.colors]
        if self.speed:
            names += ("speed",)
        if self.directions:
            names += ("direction",)
        if self.period:
            names += ("refresh_rate",)
        return names


EFFECTS = (
    EffectSpec("none", "Off", "None"),
    EffectSpec("static", "Static", "Static", colors=1),
    EffectSpec("spectrum", "Spectrum", "Spectrum"),
    EffectSpec("wave", "Wave", "Wave", directions=DIRECTIONS),
    EffectSpec("wheel", "Wheel", "Wheel", directions=WHEEL_DIRECTIONS),
    EffectSpec("breathSingle", "Breathing", "BreathSingle", colors=1),
    EffectSpec("breathMono", "Breathing (mono)", "BreathMono"),
    EffectSpec("breathDual", "Breathing (two colours)", "BreathDual", colors=2),
    EffectSpec("breathTriple", "Breathing (three colours)", "BreathTriple", colors=3),
    EffectSpec("breathRandom", "Breathing (random)", "BreathRandom"),
    EffectSpec("blinking", "Blinking", "Blinking", colors=1),
    EffectSpec("pulsate", "Pulsate", "Pulsate"),
    EffectSpec("reactive", "Reactive", "Reactive", colors=1, speed=SPEED_REACTIVE),
    EffectSpec("ripple", "Ripple", "Ripple", colors=1, period=True),
    EffectSpec("rippleRandomColour", "Ripple (random colours)", "RippleRandomColour", period=True),
    EffectSpec("starlightSingle", "Starlight", "StarlightSingle", colors=1, speed=SPEED_STARLIGHT),
    EffectSpec("starlightDual", "Starlight (two colours)", "StarlightDual", colors=2, speed=SPEED_STARLIGHT),
    EffectSpec("starlightRandom", "Starlight (random)", "StarlightRandom", speed=SPEED_STARLIGHT),
    EffectSpec("on", "On", "On"),
)

BY_ID = {spec.id: spec for spec in EFFECTS}
