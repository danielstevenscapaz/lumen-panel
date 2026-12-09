"""lumen-panel: a GTK4 control panel for Razer devices, backed by openrazer."""

import gi

# Pin the GTK stack before any submodule imports from gi.repository.
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("Gdk", "4.0")
gi.require_version("Pango", "1.0")

__version__ = "0.3.0"
