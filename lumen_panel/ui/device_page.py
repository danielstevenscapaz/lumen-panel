"""Controls for one device: lighting zones, DPI stages and polling rate."""

from __future__ import annotations

from gi.repository import Adw, Gdk, GLib, Gtk

from ..backend import Device, RazerError, Zone, rgb_to_hex

RIPPLE_MIN, RIPPLE_MAX, RIPPLE_DEFAULT = 0.05, 2.0, 0.5
DEFAULT_STAGES = (400, 800, 1600, 3200)
COLOR_TITLES = ("Primary colour", "Secondary colour", "Tertiary colour")
NONE = Gtk.INVALID_LIST_POSITION


def _rgba(rgb) -> Gdk.RGBA:
    rgba = Gdk.RGBA()
    rgba.parse(rgb_to_hex(rgb))
    return rgba


def _rgb(button: Gtk.ColorDialogButton) -> tuple[int, int, int]:
    c = button.get_rgba()
    return (round(c.red * 255), round(c.green * 255), round(c.blue * 255))


def _battery_tier_class(level: float | None) -> str | None:
    """Semantic battery colour class: green ok, yellow low, red critical.

    Thresholds match the icon tiers in ``DevicePage.BATTERY_TIERS``; an
    unknown level (the daemon's -1.0) gets no class and the bar hides.
    """
    if level is None or not 0 <= level <= 100:
        return None
    if level >= 40:
        return "rz-batt-ok"
    if level >= 15:
        return "rz-batt-low"
    return "rz-batt-critical"


class DevicePage(Gtk.Box):
    """Everything adjustable on one device, in collapsible sections."""

    def __init__(self, device: Device, config, on_error):
        super().__init__(
            orientation=Gtk.Orientation.VERTICAL, spacing=8,
            margin_top=12, margin_bottom=18, margin_start=14, margin_end=14,
        )
        self.device = device
        self.config = config
        self.on_error = on_error
        self._updating = False
        self._zone: Zone | None = None
        self.zone_row = None
        self.dpi_x = None
        self.dpi_y = None
        self.stages: list[dict] = []
        self.stage_rows: list[dict] = []
        self.poll_row = None
        self.game_mode_row = None
        self.macro_mode_row = None
        self.battery_row = None
        self._battery_timer = None
        self._build()

    def _build(self) -> None:
        d = self.device
        facts = [f for f in (d.type.capitalize(), f"firmware {d.firmware}", f"serial {d.serial}") if f]
        self.append(Gtk.Label(label=" · ".join(facts), xalign=0, wrap=True, css_classes=["dim-label"]))
        if d.zones:
            self.append(self._build_lighting())
        if d.dpi is not None:
            self.append(self._build_dpi())
        if d.poll_rate is not None:
            self.append(self._build_polling())
        if d.game_mode is not None:
            self.append(self._build_game_mode())
        if d.macro_mode is not None:
            self.append(self._build_macro_mode())
        if d.battery is not None:
            self.append(self._build_battery())
        if not (d.zones or d.dpi is not None or d.poll_rate is not None or d.game_mode is not None
                or d.macro_mode is not None or d.battery is not None):
            self.append(Adw.StatusPage(
                icon_name="preferences-system-symbolic",
                title="Nothing to adjust",
                description="This device has no lighting, DPI or polling rate controls.",
            ))

    def _fail(self, exc: Exception) -> None:
        self.on_error(str(exc))

    # -- lighting ------------------------------------------------------------
    def _build_lighting(self) -> Adw.PreferencesGroup:
        zones = self.device.zones
        group = Adw.PreferencesGroup()
        self.light_exp = Adw.ExpanderRow(title="Lighting")
        self.light_exp.set_expanded(True)
        group.add(self.light_exp)

        self.effect_hint = Adw.ActionRow(
            title="Current effect unknown",
            subtitle="This device has no effect read-back. Choose an effect to set it.",
        )
        self.light_exp.add_row(self.effect_hint)

        if len(zones) > 1:
            self.zone_row = Adw.ComboRow(title="Zone", model=Gtk.StringList.new([z.label for z in zones]))
            self.zone_row.connect("notify::selected", self._on_zone_selected)
            self.light_exp.add_row(self.zone_row)

        self.effect_row = Adw.ComboRow(title="Effect")
        self.effect_row.connect("notify::selected", self._on_effect_selected)
        self.light_exp.add_row(self.effect_row)

        self.color_rows = []
        dialog = Gtk.ColorDialog()
        dialog.set_with_alpha(False)
        for title in COLOR_TITLES:
            row = Adw.ActionRow(title=title)
            button = Gtk.ColorDialogButton(dialog=dialog, valign=Gtk.Align.CENTER)
            button.connect("notify::rgba", self._on_color_changed)
            row.add_suffix(button)
            self.light_exp.add_row(row)
            self.color_rows.append((row, button))

        self.speed_row = Adw.ComboRow(title="Speed")
        self.speed_row.connect("notify::selected", self._on_param_changed)
        self.light_exp.add_row(self.speed_row)

        self.direction_row = Adw.ComboRow(title="Direction")
        self.direction_row.connect("notify::selected", self._on_param_changed)
        self.light_exp.add_row(self.direction_row)

        self.period_row = Adw.ActionRow(title="Ripple period")
        self.period_scale = Gtk.Scale(
            adjustment=Gtk.Adjustment(
                lower=RIPPLE_MIN, upper=RIPPLE_MAX, step_increment=0.05, value=RIPPLE_DEFAULT,
            ),
            orientation=Gtk.Orientation.HORIZONTAL, draw_value=False,
            width_request=170, valign=Gtk.Align.CENTER,
        )
        self.period_scale.connect("value-changed", self._on_param_changed)
        self.period_value = Gtk.Label(label="", width_request=52, xalign=1, css_classes=["dim-label"])
        self.period_row.add_suffix(self.period_scale)
        self.period_row.add_suffix(self.period_value)
        self.light_exp.add_row(self.period_row)

        self.brightness_row = Adw.ActionRow(title="Brightness")
        self.brightness_scale = Gtk.Scale(
            adjustment=Gtk.Adjustment(lower=0, upper=100, step_increment=1, value=100),
            orientation=Gtk.Orientation.HORIZONTAL, draw_value=False,
            width_request=170, valign=Gtk.Align.CENTER,
        )
        self.brightness_scale.connect("value-changed", self._on_brightness_changed)
        self.brightness_value = Gtk.Label(label="", width_request=52, xalign=1, css_classes=["dim-label"])
        self.brightness_row.add_suffix(self.brightness_scale)
        self.brightness_row.add_suffix(self.brightness_value)
        self.light_exp.add_row(self.brightness_row)

        self._select_zone(zones[0])
        return group

    def _current_effect(self):
        zone = self._zone
        index = self.effect_row.get_selected()
        if zone is None or not 0 <= index < len(zone.effects):
            return None
        return zone.effects[index]

    def _lighting_summary(self) -> str:
        zone = self._zone
        if zone is None:
            return ""
        spec = zone.spec(zone.effect)
        name = spec.label if spec else zone.effect
        return f"{zone.label}: {name}" if len(self.device.zones) > 1 else name

    def _select_zone(self, zone: Zone) -> None:
        self._zone = zone
        self._updating = True
        try:
            if self.zone_row is not None:
                self.zone_row.set_selected(self.device.zones.index(zone))
            self.effect_row.set_model(Gtk.StringList.new([e.label for e in zone.effects]))
            match = next((i for i, e in enumerate(zone.effects) if e.id == zone.effect), None)
            self.effect_row.set_selected(match if match is not None else NONE)
        finally:
            self._updating = False
        self._sync_lighting()

    def _sync_lighting(self) -> None:
        """Show the rows the current zone and effect need, with current values."""
        zone = self._zone
        spec = self._current_effect()
        self._updating = True
        try:
            self.light_exp.set_subtitle(self._lighting_summary())
            self.effect_hint.set_visible(not zone.effect_known)
            for i, (row, button) in enumerate(self.color_rows):
                row.set_visible(spec is not None and i < spec.colors)
                button.set_rgba(_rgba(zone.colors[i]))
            speed = spec.speed if spec else ()
            self.speed_row.set_visible(bool(speed))
            if speed:
                self.speed_row.set_model(Gtk.StringList.new([label for _, label in speed]))
                current = next((i for i, (v, _) in enumerate(speed) if v == zone.speed), 0)
                self.speed_row.set_selected(current)
            directions = spec.directions if spec else ()
            self.direction_row.set_visible(bool(directions))
            if directions:
                self.direction_row.set_model(Gtk.StringList.new([label for _, label in directions]))
                current = next((i for i, (v, _) in enumerate(directions) if v == zone.direction), 0)
                self.direction_row.set_selected(current)
            self.period_row.set_visible(bool(spec and spec.period))
            self.period_scale.set_value(zone.period)
            self.period_value.set_text(f"{zone.period:.2f} s")
            has_brightness = zone.brightness is not None
            self.brightness_row.set_visible(has_brightness)
            if has_brightness:
                self.brightness_scale.set_value(zone.brightness)
                self.brightness_value.set_text(f"{zone.brightness:.0f}%")
        finally:
            self._updating = False

    def _on_zone_selected(self, row, _param) -> None:
        if self._updating:
            return
        index = row.get_selected()
        if 0 <= index < len(self.device.zones):
            self._select_zone(self.device.zones[index])

    def _on_effect_selected(self, _row, _param) -> None:
        if self._updating:
            return
        self._sync_lighting()
        self._apply_effect()

    def _on_color_changed(self, _button, _param) -> None:
        if not self._updating:
            self._apply_effect()

    def _on_param_changed(self, *_args) -> None:
        if self._updating:
            return
        self.period_value.set_text(f"{self.period_scale.get_value():.2f} s")
        self._apply_effect()

    def _apply_effect(self) -> None:
        zone, spec = self._zone, self._current_effect()
        if zone is None or spec is None:
            return
        speed = direction = period = None
        if spec.speed:
            index = self.speed_row.get_selected()
            speed = spec.speed[index][0] if 0 <= index < len(spec.speed) else zone.speed
        if spec.directions:
            index = self.direction_row.get_selected()
            direction = spec.directions[index][0] if 0 <= index < len(spec.directions) else zone.direction
        if spec.period:
            period = self.period_scale.get_value()
        colors = [_rgb(button) for _row, button in self.color_rows]
        try:
            zone.apply(spec.id, colors=colors, speed=speed, direction=direction, period=period)
        except RazerError as exc:
            self._fail(exc)
            return
        self.light_exp.set_subtitle(self._lighting_summary())

    def _on_brightness_changed(self, _scale) -> None:
        if self._updating or self._zone is None:
            return
        value = self.brightness_scale.get_value()
        self.brightness_value.set_text(f"{value:.0f}%")
        try:
            self._zone.set_brightness(value)
        except RazerError as exc:
            self._fail(exc)

    # -- DPI -----------------------------------------------------------------
    def _build_dpi(self) -> Adw.PreferencesGroup:
        d = self.device
        upper = d.dpi_max or 16000
        group = Adw.PreferencesGroup()
        self.dpi_exp = Adw.ExpanderRow(title="DPI")
        self.dpi_exp.set_expanded(True)
        group.add(self.dpi_exp)

        def spin_row(title, value):
            row = Adw.SpinRow(title=title)
            row.set_adjustment(Gtk.Adjustment(
                lower=100, upper=upper, step_increment=50, page_increment=200, value=value,
            ))
            row.connect("notify::value", self._on_dpi_changed)
            self.dpi_exp.add_row(row)
            return row

        self.dpi_x = spin_row("DPI X" if d.dpi_xy else "DPI", d.dpi[0])
        if d.dpi_xy:
            self.dpi_y = spin_row("DPI Y", d.dpi[1])

        header = Adw.ActionRow(title="DPI stages", subtitle="Select a stage to switch to it")
        add = Gtk.Button(
            icon_name="list-add-symbolic", css_classes=["flat"],
            valign=Gtk.Align.CENTER, tooltip_text="Add a stage",
        )
        add.connect("clicked", lambda *_: self._add_stage())
        header.add_suffix(add)
        self.dpi_exp.add_row(header)

        self.stages = self.config.stages(d.serial)
        if not self.stages:
            self.stages = [{"x": min(s, upper), "y": min(s, upper)} for s in DEFAULT_STAGES]
            self.config.set_stages(d.serial, self.stages)
        self._rebuild_stages()
        return group

    def _stage_spin(self, value: int) -> Gtk.SpinButton:
        return Gtk.SpinButton(
            adjustment=Gtk.Adjustment(
                lower=100, upper=self.device.dpi_max or 16000, step_increment=50, value=value,
            ),
            numeric=True, valign=Gtk.Align.CENTER, width_request=84,
        )

    def _rebuild_stages(self) -> None:
        for entry in self.stage_rows:
            self.dpi_exp.remove(entry["row"])
        self.stage_rows = []
        leader = None
        for i, stage in enumerate(self.stages):
            row = Adw.ActionRow(title=f"Stage {i + 1}")
            radio = Gtk.CheckButton(valign=Gtk.Align.CENTER)
            if leader is None:
                leader = radio
            else:
                radio.set_group(leader)
            radio.connect("toggled", lambda button, i=i: self._on_stage_toggled(button, i))
            row.add_prefix(radio)
            spin_x = self._stage_spin(stage["x"])
            spin_x.connect("value-changed", lambda _b, i=i: self._on_stage_edited(i))
            row.add_suffix(spin_x)
            spin_y = None
            if self.device.dpi_xy:
                spin_y = self._stage_spin(stage.get("y", stage["x"]))
                spin_y.connect("value-changed", lambda _b, i=i: self._on_stage_edited(i))
                row.add_suffix(spin_y)
            remove = Gtk.Button(
                icon_name="user-trash-symbolic", css_classes=["flat"],
                valign=Gtk.Align.CENTER, tooltip_text="Remove stage",
            )
            remove.connect("clicked", lambda _b, i=i: self._remove_stage(i))
            row.add_suffix(remove)
            self.dpi_exp.add_row(row)
            self.stage_rows.append({"row": row, "radio": radio, "x": spin_x, "y": spin_y})
        self._sync_dpi()

    def _sync_dpi(self) -> None:
        d = self.device
        self._updating = True
        try:
            self.dpi_x.set_value(d.dpi[0])
            if self.dpi_y is not None:
                self.dpi_y.set_value(d.dpi[1])
            self.dpi_exp.set_subtitle(f"{d.dpi[0]} × {d.dpi[1]} DPI" if d.dpi_xy else f"{d.dpi[0]} DPI")
            active = next((i for i, s in enumerate(self.stages) if (s["x"], s.get("y", s["x"])) == d.dpi), None)
            for i, entry in enumerate(self.stage_rows):
                entry["radio"].set_active(i == active)
        finally:
            self._updating = False

    def _set_dpi(self, x: int, y: int | None = None) -> None:
        try:
            self.device.set_dpi(x, y)
        except RazerError as exc:
            self._fail(exc)
            return
        self._sync_dpi()

    def _on_dpi_changed(self, _row, _param) -> None:
        if self._updating:
            return
        y = self.dpi_y.get_value() if self.dpi_y is not None else None
        self._set_dpi(self.dpi_x.get_value(), y)

    def _on_stage_toggled(self, button: Gtk.CheckButton, index: int) -> None:
        if self._updating or not button.get_active():
            return
        stage = self.stages[index]
        self._set_dpi(stage["x"], stage.get("y", stage["x"]))

    def _on_stage_edited(self, index: int) -> None:
        if self._updating:
            return
        entry, stage = self.stage_rows[index], self.stages[index]
        stage["x"] = int(entry["x"].get_value())
        if entry["y"] is not None:
            stage["y"] = int(entry["y"].get_value())
        self.config.set_stages(self.device.serial, self.stages)
        if entry["radio"].get_active():
            self._set_dpi(stage["x"], stage.get("y", stage["x"]))

    def _add_stage(self) -> None:
        d = self.device
        upper = d.dpi_max or 16000
        if self.stages:
            x = min(upper, self.stages[-1]["x"] * 2)
            y = min(upper, self.stages[-1].get("y", x) * 2)
        else:
            x, y = d.dpi
        self.stages.append({"x": x, "y": y})
        self.config.set_stages(d.serial, self.stages)
        self._rebuild_stages()

    def _remove_stage(self, index: int) -> None:
        del self.stages[index]
        self.config.set_stages(self.device.serial, self.stages)
        self._rebuild_stages()

    # -- polling rate --------------------------------------------------------
    def _build_polling(self) -> Adw.PreferencesGroup:
        group = Adw.PreferencesGroup()
        self.poll_exp = Adw.ExpanderRow(title="Polling rate")
        self.poll_exp.set_expanded(True)
        group.add(self.poll_exp)
        self.poll_row = Adw.ComboRow(title="Rate")
        self.poll_row.connect("notify::selected", self._on_poll_changed)
        self.poll_exp.add_row(self.poll_row)
        if not self.device.poll_rates_reported:
            self.poll_exp.add_row(Adw.ActionRow(
                title="Rates not reported by the daemon",
                subtitle="Showing the daemon's defaults. Override them with poll_rates in "
                         "~/.config/lumen-panel/config.json.",
            ))
        self._sync_polling()
        return group

    def _sync_polling(self) -> None:
        d = self.device
        self._updating = True
        try:
            self.poll_row.set_model(Gtk.StringList.new([f"{r} Hz" for r in d.poll_rates]))
            index = d.poll_rates.index(d.poll_rate) if d.poll_rate in d.poll_rates else None
            self.poll_row.set_selected(index if index is not None else NONE)
            self.poll_exp.set_subtitle(f"{d.poll_rate} Hz")
        finally:
            self._updating = False

    def _on_poll_changed(self, row, _param) -> None:
        if self._updating:
            return
        index = row.get_selected()
        if not 0 <= index < len(self.device.poll_rates):
            return
        try:
            self.device.set_poll_rate(self.device.poll_rates[index])
        except RazerError as exc:
            self._fail(exc)
        self.poll_exp.set_subtitle(f"{self.device.poll_rate} Hz")

    # -- game mode -----------------------------------------------------------
    def _build_game_mode(self) -> Adw.PreferencesGroup:
        group = Adw.PreferencesGroup()
        self.game_mode_row = Adw.SwitchRow(
            title="Game mode",
            subtitle="Blocks Alt+Tab and the Super key while on",
        )
        self.game_mode_row.connect("notify::active", self._on_game_mode_changed)
        group.add(self.game_mode_row)
        self._sync_game_mode()
        return group

    def _sync_game_mode(self) -> None:
        self._updating = True
        try:
            self.game_mode_row.set_active(bool(self.device.game_mode))
        finally:
            self._updating = False

    def _on_game_mode_changed(self, row, _param) -> None:
        if self._updating:
            return
        try:
            self.device.set_game_mode(row.get_active())
        except RazerError as exc:
            self._fail(exc)
            self._sync_game_mode()

    # -- macro mode ----------------------------------------------------------
    def _build_macro_mode(self) -> Adw.PreferencesGroup:
        group = Adw.PreferencesGroup()
        self.macro_mode_row = Adw.SwitchRow(
            title="Macro mode",
            subtitle="Lights the macro key LED (M1–M5)",
        )
        self.macro_mode_row.connect("notify::active", self._on_macro_mode_changed)
        group.add(self.macro_mode_row)
        self._sync_macro_mode()
        return group

    def _sync_macro_mode(self) -> None:
        self._updating = True
        try:
            self.macro_mode_row.set_active(bool(self.device.macro_mode))
        finally:
            self._updating = False

    def _on_macro_mode_changed(self, row, _param) -> None:
        if self._updating:
            return
        try:
            self.device.set_macro_mode(row.get_active())
        except RazerError as exc:
            self._fail(exc)
            self._sync_macro_mode()

    # -- battery -------------------------------------------------------------
    BATTERY_TIERS = ((80, "battery-full"), (40, "battery-good"), (15, "battery-low"), (0, "battery-caution"))
    BATTERY_CSS_CLASSES = ("rz-batt-ok", "rz-batt-low", "rz-batt-critical")

    def _build_battery(self) -> Adw.PreferencesGroup:
        group = Adw.PreferencesGroup()
        self.battery_row = Adw.ActionRow(title="Battery")
        self.battery_icon = Gtk.Image(valign=Gtk.Align.CENTER)
        # No css_classes= here: passing classes at construction replaces
        # LevelBar's own horizontal/continuous classes, and the theme only
        # sizes its blocks under .horizontal — the bar collapsed to height 0.
        self.battery_bar = Gtk.LevelBar(
            min_value=0, max_value=100, value=0, width_request=150,
            valign=Gtk.Align.CENTER,
        )
        self.battery_label = Gtk.Label(width_request=64, xalign=1, css_classes=["dim-label"])
        self.battery_row.add_prefix(self.battery_icon)
        self.battery_row.add_suffix(self.battery_bar)
        self.battery_row.add_suffix(self.battery_label)
        group.add(self.battery_row)
        self._sync_battery()
        self._battery_timer = GLib.timeout_add_seconds(60, self._refresh_battery)
        return group

    def _sync_battery(self) -> None:
        d = self.device
        level = d.battery
        known = level is not None and 0 <= level <= 100
        self.battery_bar.set_visible(known)
        tier_class = _battery_tier_class(level if known else None)
        for css_class in self.BATTERY_CSS_CLASSES:
            self.battery_bar.remove_css_class(css_class)
        if known:
            self.battery_bar.set_value(level)
            if tier_class is not None:
                self.battery_bar.add_css_class(tier_class)
        self.battery_label.set_text(f"{level:.0f}%" if known else "unknown")
        subtitle = "Charging" if d.charging else ("On battery" if d.charging is False else "")
        self.battery_row.set_subtitle(subtitle)
        icon = self._battery_icon()
        if icon:
            self.battery_icon.set_from_icon_name(icon)
            self.battery_icon.set_visible(True)
        else:
            self.battery_icon.set_visible(False)

    def _battery_icon(self) -> str | None:
        level = self.device.battery
        base = "battery"
        if level is not None and 0 <= level <= 100:
            base = next((name for floor, name in self.BATTERY_TIERS if level >= floor), "battery-caution")
        elif level is not None and level < 0:
            return "battery-empty-symbolic"
        theme = Gtk.IconTheme.get_for_display(self.get_display())
        candidates = [f"{base}-charging-symbolic" if self.device.charging else f"{base}-symbolic",
                      f"{base}-symbolic", "battery-symbolic"]
        return next((name for name in candidates if theme.has_icon(name)), None)

    def _refresh_battery(self) -> bool:
        """60-second refresh; the timer stops once the page leaves the window."""
        if self.get_root() is None:
            self._battery_timer = None
            return False
        try:
            self.device._refresh_battery()
        except RazerError:
            pass
        self._sync_battery()
        return True

    # -- re-read everything after a profile was applied ----------------------
    def refresh(self) -> None:
        try:
            self.device.refresh()
        except RazerError as exc:
            self._fail(exc)
            return
        zones = self.device.zones
        if zones:
            zone = next((z for z in zones if self._zone and z.id == self._zone.id), zones[0])
            self._select_zone(zone)
        if self.dpi_x is not None:
            self._sync_dpi()
        if self.poll_row is not None:
            self._sync_polling()
        if self.game_mode_row is not None:
            self._sync_game_mode()
        if self.macro_mode_row is not None:
            self._sync_macro_mode()
        if self.battery_row is not None:
            self._sync_battery()
