"""Application wiring: backend selection and the single-instance GTK app."""

from __future__ import annotations

import sys

from gi.repository import Adw, Gio, GLib, Gtk

from .backend import Backend
from .profiles import CONFIG_DIR, Config, ProfileStore
from .theme import apply_theme, watch_text_size_changes, watch_theme_changes

APP_ID = "io.github.danielstevenscapaz.LumenPanel"


def make_backend(mock: bool = False, empty: bool = False) -> Backend:
    if mock:
        from .mock import MockBackend

        return MockBackend([] if empty else None)
    from .dbus import DbusBackend

    return DbusBackend()


class LumenPanelApp(Adw.Application):
    def __init__(self, backend: Backend, profiles: ProfileStore, config: Config):
        flags = Gio.ApplicationFlags.HANDLES_COMMAND_LINE
        if backend.label.startswith("mock"):
            flags |= Gio.ApplicationFlags.NON_UNIQUE  # let mock and real runs coexist
        super().__init__(application_id=APP_ID, flags=flags)
        self.backend = backend
        self.profiles = profiles
        self.config = config
        self.window = None
        self._theme_watcher = None
        self._text_watcher = None
        self.connect("activate", self._on_activate)
        self.connect("command-line", self._on_command_line)

    def _on_activate(self, *_args) -> None:
        if self.window is None:
            from .ui.window import LumenPanelWindow

            apply_theme()
            self._theme_watcher = watch_theme_changes()
            self._text_watcher = watch_text_size_changes()
            self.window = LumenPanelWindow(self, self.backend, self.profiles, self.config)
            startup = self.config.startup_profile
            if startup and startup in self.profiles.list():
                self.window.apply_profile(startup, quiet=True)
        self.window.present()

    def _on_command_line(self, _app, cmdline) -> int:
        if "--toggle" in cmdline.get_arguments()[1:] and self.window is not None:
            self.window.toggle()
        else:
            self._on_activate()
        return 0


def run(args: list[str], mock: bool = False) -> int:
    GLib.set_prgname("lumen-panel")  # proper WM_CLASS for X11 windows and rules
    # Mock runs keep their own store so they never touch real profiles.
    root = CONFIG_DIR / "mock" if mock or "--mock-empty" in args else CONFIG_DIR
    config = Config(root)
    try:
        backend = make_backend(mock, "--mock-empty" in args)
    except GLib.Error as exc:
        print(f"lumen-panel: cannot reach the session bus: {exc.message}", file=sys.stderr)
        return 1
    backend.poll_overrides = config.poll_rate_overrides()
    Gtk.Window.set_default_icon_name(APP_ID)  # window icon on X11 and in panels
    app = LumenPanelApp(backend, ProfileStore(root), config)
    return app.run([sys.argv[0], *args])
