# Lumen Panel

A native GTK4 control panel for Razer devices on Omarchy (Arch + Hyprland + Wayland).
It talks only to the openrazer daemon over the session bus and adjusts its look to
the active Omarchy theme.

![Lumen Panel](docs/screenshot.png)

<sub>Screenshot from the built-in simulated devices (`--mock`); no hardware required to try it.</sub>

> **Not affiliated with Razer or Omarchy.** This is an unofficial community
> project, not made, endorsed or supported by Razer Inc. or the Omarchy project.
> "Razer" is a trademark or registered trademark of Razer Inc., used here only to
> identify the hardware this application works with. No Razer logos, artwork or
> code are included.

## Features

- **Device list** — every device the openrazer daemon recognizes (mouse, keyboard,
  headset, keypad, mousemat, laptop, accessory), with type icons and hot-plug
  detection. Controls are offered per device based on what the daemon actually
  supports, which is discovered at runtime via D-Bus introspection — nothing is
  hard-coded per model.
- **Lighting** — per device and per lighting zone (backlight, logo, scroll wheel,
  left/right, underglow, charging, …): effect selection (including breathing
  mono/triple, pulsate and wheel where the daemon exposes them) with 1–3 GTK
  colour pickers as the effect requires, speed/direction/period where relevant,
  and a brightness slider.
- **Theme colours** — one click sets every device's lighting to the Omarchy
  theme's palette (accent colour, with the theme's cyan as the second colour of
  dual-colour effects). Zones already on a colour-based effect keep it; zones on
  colour-less effects (spectrum, wave) switch to static.
- **DPI** — separate X/Y rows when the device supports it, editable DPI stages
  with a radio selector (stages are stored app-side in `config.json`).
- **Polling rate** — dropdown from the rates the daemon reports, falling back to
  the daemon defaults `[125, 500, 1000]` when it does not (override per device
  with `poll_rates` in `config.json`).
- **Game mode** — on/off switch for keyboards that have it; it blocks Alt+Tab
  and the Super key while on, and is included in profiles like every other
  setting.
- **Macro mode** — on/off switch for keyboards with a macro key LED (M1–M5),
  also included in profiles.
- **Battery** — for wireless devices: a level bar with a charge-state-aware
  battery icon and a "Charging" subtitle; unknown levels are handled, and the
  row refreshes every 60 seconds while the page is open.
- **Profiles** — save the complete state of all devices (lighting, DPI, polling)
  as named JSON profiles, apply with one click, rename, delete, and an optional
  *Apply on startup* toggle (applies the chosen profile whenever the panel is
  started).
- **Single instance** — `lumen-panel --toggle` shows/hides the window of an
  already running instance.
- **Empty states** — clean explanation when the daemon is not running or no
  devices are connected; it never crashes without hardware.

## Requirements

The panel checks these on launch and, if something is missing, prints the exact
command to run and exits without changing anything:

- `openrazer-daemon` (`sudo pacman -S openrazer-daemon`)
- the openrazer kernel driver (`openrazer-driver-dkms`, or `openrazer-driver`
  when the kernel ships the Razer modules — Omarchy's kernel does)
- membership in the `openrazer` group (`plugdev` on Debian/Ubuntu):
  `sudo usermod -aG openrazer $USER`, then log out and back in

Run `lumen-panel --probe` to see exactly what the daemon reports about your
devices at any time.

## Install

```bash
make install     # ~/.local/bin/lumen-panel, a .desktop entry and the app icon
```

No systemd units, no root. `make uninstall` removes all of it.

Useful targets: `make probe` / `make mock` / `make test` / `make test-hw` / `make hook`.

`make hook` installs the theme-follow hook for both theme changes and login
(`omarchy hook install theme-set` and `post-boot`).

## Theme following

- The **Theme colours** button in the header applies the current theme's colours
  on demand.
- `lumen-panel --apply-theme` does the same without a window.
- `make hook` installs `lumen-panel-theme-hook.sh` into the `theme-set.d` and
  `post-boot.d` hook directories, so the lighting follows the theme on every
  theme change and at login, waiting quietly for the daemon first. If you used
  an earlier version under the old hook filename, remove that file (for example
  `20-razer-theme-sync`) after installing.
- For Omarchy's standard window transparency, opt the panel in in
  `~/.config/hypr/looknfeel.lua`:
  `o.transparent_window("io\\.github\\.danielstevenscapaz\\.LumenPanel")`.
  The default opacity is 0.985 active / 0.96 inactive, and Appearance >
  Windows > Window Opacity toggles it along with the other opted-in windows.

## Command line

```
lumen-panel                  open the panel (single instance)
lumen-panel --toggle         show/hide the running instance's window
lumen-panel --probe          list devices and capabilities from the daemon, then exit
lumen-panel --apply-theme    set every device's lighting to the theme's colours
lumen-panel --mock           run against simulated devices (no hardware)
lumen-panel --mock-empty     simulated daemon with no devices (empty-state testing)
lumen-panel --version        print the version
```

For development, `python -m lumen_panel` (from the project root) works the same
way; the installed launcher is generated from `bin/lumen-panel.in`.

## Files

| Path | Contents |
|------|----------|
| `~/.config/lumen-panel/profiles/<slug>.json` | one named profile: full state of every device |
| `~/.config/lumen-panel/config.json` | DPI stages per device, `startup_profile`, `poll_rates` overrides |

On first run, profiles and DPI stages are copied over from the earlier
`~/.config/razer-panel/` directory if it exists.

Device settings themselves persist across reboots through the openrazer daemon's
own `~/.config/openrazer/persistence.conf`, which it rewrites on a 10-second
autosave timer.

## Device compatibility

Anything the openrazer daemon supports is handled generically. Deliberate gaps:

- per-key lighting and custom matrix frames (`setKeyRow`) are not edited
- the Kraken and addressable-RGB (`lighting.channel`) interfaces are skipped —
  those devices list, but with no lighting section
- the macro LED's own effect (static/blinking) is not shown

The BlackWidow Ultimate 2013 is supported through its `bw2013` interface
(Static/Pulsate). That interface has no effect getter, so the panel shows
"Current effect unknown" until you pick an effect; profiles saved afterwards
remember it.

## Tests

```bash
make test        # headless: model, mock daemon, profiles (no hardware, no display)
make test-hw     # drives the real UI against real devices, then restores them
```

`make test-hw` changes lighting and DPI on connected devices, so it keeps its
profiles and screenshots in a temporary directory and restores the state it
found. It is a manual check, not something to run in CI.

## Layout

```
data/icons/hicolor/scalable/apps/  application icon (SVG, hicolor theme)
lumen_panel/
├── backend.py          transport-independent model: Backend, Device, Zone
├── dbus.py             the real daemon on the session bus (org.razer)
├── mock.py             in-memory daemon for UI work without hardware
├── effects.py          effect catalogue and argument shapes
├── profiles.py         profile store, app config, config migration
├── setup_check.py      pre-flight package/group check
├── theme.py            Omarchy palette, Hyprland rounding, font and text size → CSS
├── theme_lighting.py   lighting that follows the theme
├── probe.py            --probe implementation
├── app.py              single-instance GTK application
└── ui/
    ├── window.py       sidebar, header bar, profile menu
    └── device_page.py  lighting / DPI / polling / modes / battery per device
```

## License

MIT — see [LICENSE](LICENSE).
