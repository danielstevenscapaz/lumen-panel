"""Main window: device sidebar, device controls, profile menu."""

from __future__ import annotations

import sys
from datetime import datetime

from gi.repository import Adw, GLib, Gtk, Pango

from ..backend import Device, RazerError
from ..theme_lighting import apply_to_all
from .device_page import DevicePage, _battery_tier_class

ICONS = {
    "mouse": "input-mouse-symbolic",
    "keyboard": "input-keyboard-symbolic",
    "keypad": "input-keyboard-symbolic",
    "headset": "audio-headset-symbolic",
    "mousepad": "input-touchpad-symbolic",
    "tablet": "input-tablet-symbolic",
    "accessory": "input-gaming-symbolic",
}
TYPE_LABELS = {
    "mouse": "Mouse",
    "keyboard": "Keyboard",
    "keypad": "Keypad",
    "headset": "Headset",
    "mousepad": "Mousepad",
    "tablet": "Tablet",
    "accessory": "Accessory",
}


def device_icon(device_type: str) -> str:
    return ICONS.get(device_type, "input-gaming-symbolic")


class LumenPanelWindow(Adw.ApplicationWindow):
    def __init__(self, app, backend, profiles, config):
        super().__init__(application=app, title="Lumen Panel")
        self.backend = backend
        self.profiles = profiles
        self.config = config
        self.devices: list[Device] = []
        self.pages: dict[str, DevicePage] = {}
        self.rows: list[Gtk.ListBoxRow] = []
        self.battery_labels: dict[str, Gtk.Label] = {}
        self.selected: str | None = None
        self.last_profile: str | None = config.startup_profile
        self._filling = False
        self._updating_profiles = False
        self._banner_timeout = 0
        self.set_default_size(720, 520)
        self.set_size_request(660, 440)
        self._build()
        self._refresh_profiles()
        self.reload()
        backend.watch(self.reload)
        GLib.timeout_add_seconds(60, self._refresh_sidebar_batteries)

    # -- layout --------------------------------------------------------------
    def _build(self) -> None:
        self.toasts = Adw.ToastOverlay()
        self.split = Adw.NavigationSplitView(min_sidebar_width=230, max_sidebar_width=300)
        self.toasts.set_child(self.split)
        self.set_content(self.toasts)

        # sidebar: the connected devices
        self.device_list = Gtk.ListBox(
            selection_mode=Gtk.SelectionMode.SINGLE, css_classes=["rz-device-list"],
        )
        self.device_list.connect("row-selected", self._on_device_selected)
        scroller = Gtk.ScrolledWindow(
            hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True, child=self.device_list,
        )
        self.sidebar_empty = Gtk.Label(
            label="No devices", css_classes=["dim-label"], margin_top=24, margin_bottom=12,
        )
        sidebar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, css_classes=["rz-sidebar"])
        sidebar.append(scroller)
        sidebar.append(self.sidebar_empty)
        side_bar = Adw.HeaderBar()
        side_bar.set_title_widget(Gtk.Label(label="Devices", css_classes=["heading"]))
        side_toolbar = Adw.ToolbarView(content=sidebar)
        side_toolbar.add_top_bar(side_bar)
        self.split.set_sidebar(Adw.NavigationPage(title="Devices", child=side_toolbar))

        # content: either the controls of a device or an explanation
        self.stack = Gtk.Stack()
        self.status_page = Adw.StatusPage(icon_name="input-gaming-symbolic")
        self.stack.add_named(self.status_page, "empty")
        self.device_scroller = Gtk.ScrolledWindow(
            hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True,
        )
        self.stack.add_named(self.device_scroller, "device")
        self.title_label = Gtk.Label(
            label="Lumen Panel", css_classes=["heading"], ellipsize=Pango.EllipsizeMode.END,
        )
        self.header = Adw.HeaderBar()
        self.header.set_title_widget(self.title_label)
        self.header.pack_end(self._save_button())
        self.header.pack_end(self._profile_button())
        self.header.pack_end(self._theme_button())
        # Errors use a banner, not a toast: Adw.Toast takes no CSS classes,
        # so only a real widget can carry the semantic red error colour.
        self.error_banner = Adw.Banner(css_classes=["rz-banner-error"])
        self.error_banner.set_revealed(False)
        content_toolbar = Adw.ToolbarView(content=self.stack, css_classes=["rz-content"])
        content_toolbar.add_top_bar(self.header)
        content_toolbar.add_top_bar(self.error_banner)
        self.content_page = Adw.NavigationPage(title="Lumen Panel", child=content_toolbar)
        self.split.set_content(self.content_page)

    def _theme_button(self) -> Gtk.Button:
        button = Gtk.Button(
            icon_name="preferences-color-symbolic", css_classes=["flat"],
            valign=Gtk.Align.CENTER,
            tooltip_text="Theme colours — set the lighting of every device "
                         "to the Omarchy theme's colours",
        )
        button.connect("clicked", lambda *_: self.apply_theme_colours())
        return button

    def apply_theme_colours(self) -> None:
        notes = apply_to_all(self.backend)
        for page in self.pages.values():
            page.refresh()
        if notes:
            self.toast(f"Theme colours: {notes[0]}")
        else:
            self.toast("Lighting now follows the Omarchy theme")

    def _save_button(self) -> Gtk.Button:
        button = Gtk.Button(
            label="Save", css_classes=["suggested-action"],
            tooltip_text="Save lighting, DPI and polling rate of all devices as a profile",
        )
        button.connect("clicked", lambda *_: self._ask_name(
            "Save profile", "Stores the current lighting, DPI and polling rate of every "
            "connected device.", "", "Save", self._save_profile,
        ))
        return button

    def _profile_button(self) -> Gtk.MenuButton:
        box = Gtk.Box(spacing=6)
        box.append(Gtk.Image(icon_name="folder-symbolic"))
        box.append(Gtk.Label(label="Profiles"))
        box.append(Gtk.Image(icon_name="pan-down-symbolic"))
        self.profile_menu = Gtk.MenuButton(
            child=box, css_classes=["flat"], tooltip_text="Apply, rename or delete profiles",
        )
        self.profile_menu.set_popover(self._build_profile_popover())
        return self.profile_menu

    def _build_profile_popover(self) -> Gtk.Popover:
        popover = Gtk.Popover()
        box = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL, spacing=6,
            margin_top=10, margin_bottom=10, margin_start=10, margin_end=10,
        )
        box.append(Gtk.Label(label="Profiles", xalign=0, css_classes=["heading"]))
        self.profile_list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        box.append(self.profile_list)
        self.profile_hint = Gtk.Label(label="No profiles saved yet.", xalign=0, css_classes=["dim-label"])
        box.append(self.profile_hint)
        box.append(Gtk.Separator(margin_top=4, margin_bottom=4))
        self.startup_check = Gtk.CheckButton(label="Apply on startup")
        self.startup_check.connect("toggled", self._on_startup_toggled)
        box.append(self.startup_check)
        save = Gtk.Button(label="Save current state…", css_classes=["flat"])
        save.connect("clicked", lambda *_: self._ask_name(
            "Save profile", "Stores the current lighting, DPI and polling rate of every "
            "connected device.", "", "Save", self._save_profile,
        ))
        box.append(save)
        popover.set_child(box)
        return popover

    def _refresh_profiles(self) -> None:
        names = self.profiles.list()
        self._updating_profiles = True
        try:
            for child in list(self.profile_list):
                self.profile_list.remove(child)
            for name in names:
                row = Gtk.Box(spacing=2)
                apply = Gtk.Button(css_classes=["flat"], hexpand=True)
                apply.set_child(Gtk.Label(label=name, xalign=0, ellipsize=Pango.EllipsizeMode.END))
                apply.connect("clicked", lambda _b, n=name: self.apply_profile(n))
                row.append(apply)
                if name == self.config.startup_profile:
                    row.append(Gtk.Label(label="startup", css_classes=["dim-label"]))
                for icon, tip, action in (
                    ("document-edit-symbolic", "Rename", self._rename_profile),
                    ("user-trash-symbolic", "Delete", self._delete_profile),
                ):
                    button = Gtk.Button(icon_name=icon, css_classes=["flat"], tooltip_text=tip)
                    button.connect("clicked", lambda _b, n=name, f=action: f(n))
                    row.append(button)
                self.profile_list.append(row)
            self.profile_hint.set_visible(not names)
            self.startup_check.set_active(self.config.startup_profile in names)
        finally:
            self._updating_profiles = False

    # -- devices -------------------------------------------------------------
    def reload(self) -> None:
        status = self.backend.status()
        self.devices = self.backend.devices() if status.ok else []
        self.pages = {}
        self._fill_sidebar(status)

    def _fill_sidebar(self, status) -> None:
        self._filling = True
        target = None
        try:
            self.device_list.remove_all()
            self.rows = []
            self.battery_labels = {}
            for device in self.devices:
                row = Adw.ActionRow(
                    title=device.name,
                    subtitle=TYPE_LABELS.get(device.type, device.type.capitalize()),
                )
                row.add_prefix(Gtk.Image(icon_name=device_icon(device.type), pixel_size=24))
                if device.battery is not None:
                    # Hidden until a known level is read; refreshed below.
                    label = Gtk.Label()
                    row.add_suffix(label)
                    self.battery_labels[device.serial] = label
                    self._update_battery_label(device)
                row.set_name(device.serial)
                self.device_list.append(row)
                self.rows.append(row)
            self.sidebar_empty.set_visible(not self.devices)
            if any(d.serial == self.selected for d in self.devices):
                target = self.selected
            elif self.devices:
                target = self.devices[0].serial
            for row in self.rows:
                if row.get_name() == target:
                    self.device_list.select_row(row)
                    break
        finally:
            self._filling = False
        device = next((d for d in self.devices if d.serial == target), None)
        if device is not None:
            self.selected = target
            self._show_device(device)
        else:
            self.selected = None
            self.status_page.set_title(status.message)
            self.status_page.set_description(status.detail)
            self.stack.set_visible_child_name("empty")
            self.title_label.set_label("Lumen Panel")
            self.content_page.set_title("Lumen Panel")

    def _update_battery_label(self, device: Device) -> None:
        label = self.battery_labels.get(device.serial)
        if label is None:
            return
        level = device.battery
        known = level is not None and 0 <= level <= 100
        label.set_visible(known)
        if not known:
            return
        label.set_text(f"{level:.0f}%")
        for css_class in ("rz-batt-ok", "rz-batt-low", "rz-batt-critical"):
            label.remove_css_class(css_class)
        tier_class = _battery_tier_class(level)
        if tier_class is not None:
            label.add_css_class(tier_class)

    def _refresh_sidebar_batteries(self) -> bool:
        """Refresh sidebar charge percentages; the device page has its own timer.

        Battery level has no change signal in the daemon, so this polls
        once a minute — but only while the window is showing.
        """
        if self.is_visible():
            for device in self.devices:
                if device.battery is None:
                    continue
                try:
                    device._refresh_battery()
                except RazerError:
                    pass
                self._update_battery_label(device)
        return GLib.SOURCE_CONTINUE

    def _on_device_selected(self, _listbox, row) -> None:
        if self._filling or row is None:
            return
        device = next((d for d in self.devices if d.serial == row.get_name()), None)
        if device is not None:
            self.selected = device.serial
            self._show_device(device)

    def _show_device(self, device: Device) -> None:
        page = self.pages.get(device.serial)
        if page is None:
            page = DevicePage(device, self.config, self.on_error)
            self.pages[device.serial] = page
        self.device_scroller.set_child(page)
        self.stack.set_visible_child_name("device")
        self.title_label.set_label(device.name)
        self.content_page.set_title(device.name)

    # -- profiles ------------------------------------------------------------
    def _save_profile(self, name: str) -> None:
        data = {
            "version": 1,
            "saved_at": datetime.now().isoformat(timespec="seconds"),
            "devices": [device.snapshot() for device in self.devices],
        }
        self.profiles.save(name, data)
        self._refresh_profiles()
        self.toast(f"Saved profile “{name}”")

    def apply_profile(self, name: str, quiet: bool = False) -> None:
        data = self.profiles.load(name)
        if data is None:
            if not quiet:
                self.toast(f"Profile “{name}” could not be read")
            return
        notes, applied = [], 0
        for snap in data.get("devices", []):
            device = self._match(snap)
            if device is None:
                notes.append(f"{snap.get('name', 'a device')} is not connected")
                continue
            notes += device.restore(snap)
            applied += 1
        for page in self.pages.values():
            page.refresh()
        self.last_profile = name
        if self.config.startup_profile is not None and self.config.startup_profile != name:
            self.config.startup_profile = name
            self.config.save()
        self._refresh_profiles()
        self.profile_menu.get_popover().popdown()
        for note in notes:
            print(f"lumen-panel: {note}", file=sys.stderr)
        if quiet:
            return
        summary = f"Applied “{name}” to {applied} device{'s' if applied != 1 else ''}"
        if notes:
            summary += f" · {notes[0]}"
        self.toast(summary)

    def _match(self, snap: dict) -> Device | None:
        return (next((d for d in self.devices if d.serial == snap.get("serial")), None)
                or next((d for d in self.devices if d.name == snap.get("name")), None))

    def _rename_profile(self, name: str) -> None:
        def done(new: str) -> None:
            if new == name:
                return
            self.profiles.rename(name, new)
            if self.config.startup_profile == name:
                self.config.startup_profile = new
                self.config.save()
            if self.last_profile == name:
                self.last_profile = new
            self._refresh_profiles()
            self.toast(f"Renamed to “{new}”")

        self._ask_name("Rename profile", "", name, "Rename", done)

    def _delete_profile(self, name: str) -> None:
        dialog = Adw.AlertDialog(
            heading=f"Delete “{name}”?",
            body="The profile is removed. Device settings are not changed.",
        )
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("delete", "Delete")
        dialog.set_response_appearance("delete", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_default_response("cancel")
        dialog.set_close_response("cancel")

        def responded(_dialog, response: str) -> None:
            if response != "delete":
                return
            self.profiles.delete(name)
            if self.config.startup_profile == name:
                self.config.startup_profile = None
                self.config.save()
            self._refresh_profiles()
            self.toast(f"Deleted “{name}”")

        dialog.connect("response", responded)
        dialog.present(self)

    def _on_startup_toggled(self, button: Gtk.CheckButton) -> None:
        if self._updating_profiles:
            return
        if button.get_active():
            name = self.last_profile if self.last_profile in self.profiles.list() else None
            name = name or next(iter(self.profiles.list()), None)
            if name is None:
                self._updating_profiles = True
                button.set_active(False)
                self._updating_profiles = False
                self.toast("Save a profile first")
                return
            self.config.startup_profile = name
        else:
            self.config.startup_profile = None
        self.config.save()
        self._refresh_profiles()

    def _ask_name(self, title: str, body: str, initial: str, confirm: str, callback) -> None:
        entry = Gtk.Entry(text=initial, activates_default=True, margin_top=6)
        dialog = Adw.AlertDialog(heading=title, body=body)
        dialog.set_extra_child(entry)
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("ok", confirm)
        dialog.set_response_appearance("ok", Adw.ResponseAppearance.SUGGESTED)
        dialog.set_default_response("ok")
        dialog.set_close_response("cancel")

        def responded(_dialog, response: str) -> None:
            name = entry.get_text().strip()
            if response == "ok" and name:
                callback(name)

        dialog.connect("response", responded)
        dialog.present(self)

    # -- feedback and window control -----------------------------------------
    def toast(self, message: str) -> None:
        toast = Adw.Toast.new(message)
        toast.set_timeout(4)
        self.toasts.add_toast(toast)

    def on_error(self, message: str) -> None:
        print(f"lumen-panel: {message}", file=sys.stderr)
        self.error_banner.set_title(message)
        self.error_banner.set_revealed(True)
        if self._banner_timeout:
            GLib.source_remove(self._banner_timeout)
        self._banner_timeout = GLib.timeout_add_seconds(4, self._hide_error_banner)

    def _hide_error_banner(self) -> bool:
        self._banner_timeout = 0
        self.error_banner.set_revealed(False)
        return GLib.SOURCE_REMOVE

    def toggle(self) -> None:
        if self.is_visible() and self.is_active():
            self.set_visible(False)
        else:
            self.present()
