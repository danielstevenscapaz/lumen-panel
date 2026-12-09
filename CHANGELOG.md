# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

UI design pass: revisit the layout, spacing and visual polish of the device pages
and header, without changing what the panel does.

### Changed
- The panel follows Omarchy theme changes live: switching theme re-colours the
  open window immediately, without a restart.
- UI text now uses Omarchy's monospace font (the alias `omarchy font set`
  owns) instead of GTK's interface font.
- Text size follows `omarchy display text size`: the panel is sized from the
  shell's base-size and updates live when it changes.
- Corners follow Hyprland's window rounding exactly, including sharp corners
  when rounding is 0.
- Documented opting the panel into Omarchy's standard window transparency
  via `looknfeel.lua` (see README).
- Hover, selected, pressed and keyboard-focus states now use the Omarchy
  shell's alpha-fill tokens; the selected device row is a translucent fill
  instead of the opaque selection colour.
- Colours are used by role: the battery bar is green/yellow/red by charge
  tier and errors are shown in a red banner, while the accent colour stays
  reserved for primary actions and active controls.
- Sidebar rows for battery devices show the charge percentage beside the
  device name, coloured by tier and refreshed every minute.
- Text on accent and error surfaces now follows the Omarchy app template's
  WCAG accentForeground rule (relative luminance), including banner text.
- Density follows the Omarchy shell's spacing: tighter preference rows and
  group gaps, with controls at the shell's 28px height.

### Fixed
- Battery level bar renders again: passing CSS classes at construction wiped
  LevelBar's orientation class, collapsing the bar to zero height.

## [0.2.1] — 2026-12-09

### Added
- Application icon: a dark tile with three lit slats and light escaping the
  top, installed into the hicolor icon theme and used as the window icon.

### Changed
- Theme-follow hook is installed as `lumen-panel-theme-hook.sh` in both
  `theme-set.d` and `post-boot.d`; it no longer uses the old
  `20-razer-theme-sync` filename.

### Fixed
- Writing a value a device already reports (DPI, polling rate, game/macro mode)
  is skipped, because some devices reject it with "Invalid argument" — this
  showed up as an error when applying a profile.

## [0.2.0] — 2026-12-09

First public release, published as **Lumen Panel**. The project was developed
under the working name `razer-panel`; the rename is only in names and paths, not
in behaviour.

### Added
- `breathMono`, `breathTriple`, `pulsate` and `wheel` lighting effects, offered
  only on zones whose introspected D-Bus interface exposes the matching setter.
- Game mode toggle for keyboards that expose `razer.device.led.gamemode`: read
  on launch, shown as a switch on the device page, and saved into profiles.
- Macro mode toggle for keyboards that expose `razer.device.led.macromode`,
  same behaviour (switch on the device page, saved into profiles).
- Battery status for devices that expose `razer.device.power`: level bar with a
  charge-state-aware battery icon, "Charging" subtitle, unknown levels
  (the daemon reports -1.0) handled, and a 60-second refresh while the device
  page is open. Read-only, so it is not part of profiles.
- BlackWidow Ultimate 2013 support via `razer.device.lighting.bw2013`
  (Static/Pulsate). The interface has no effect getter, so the UI shows an
  explicit "Current effect unknown" hint until an effect is chosen.
- Signature-aware effect discovery: the number of colour pickers follows the
  daemon's actual method arguments (e.g. BlackWidow 2013's argument-less
  `setStatic`), not just the catalogue default.
- Mock Naga Hex V2 and BlackWidow 2013 devices, plus Wheel and Breathing
  (three colours) on the mock Ornata, for hardware-free testing of the new
  effects.

### Changed
- Renamed to Lumen Panel: application ID `io.github.danielstevenscapaz.LumenPanel`,
  binary and package `lumen-panel` / `lumen_panel`, config directory
  `~/.config/lumen-panel/`. Existing profiles are copied over from the old
  `~/.config/razer-panel/` on first run.
- Theme colours button is icon-only and "Save profile" is now "Save", so the
  device title fits the header at the compact window size.
- X11 windows report the `lumen-panel` window class instead of `__main__.py`.
- Relicensed under MIT, with a trademark disclaimer.

### Fixed
- Mock runs (`--mock`) no longer write DPI stages into the real configuration
  directory.
- The hardware test no longer writes profiles into the real configuration
  directory, and restores the device state it found.

## [0.1.0] — 2026-12-08

Initial release.

### Core
- D-Bus backend built entirely from live introspection of the openrazer daemon
  (`org.razer`, with `org.zuwwark0s.openrazer` as fallback): devices, zones,
  effects, brightness, DPI and polling are all derived from what the daemon
  actually exposes, never from per-model assumptions.
- Mockable transport: `MockBackend` simulates two devices (a DeathAdder
  Chroma-style mouse and an Ornata V2-style keyboard) over the same method
  signatures, so the UI runs without hardware (`--mock`, `--mock-empty`).
- Pre-flight check (`setup_check.py`) that prints the exact pacman/usermod
  commands when openrazer-daemon, the driver or the `openrazer`/`plugdev` group
  are missing, and stops without changing anything.

### Panel UI (GTK4 + libadwaita)
- Sidebar device list with type icons and hot-plug watching
  (`device_added`/`device_removed`/`NameOwnerChanged`).
- Collapsible Lighting / DPI / Polling sections, shown only when the device
  supports them.
- Per-zone effects with 1–3 colour pickers, speed/direction/ripple-period
  controls and brightness; immediate apply with errors surfaced as toasts.
- DPI stages (editable, stored app-side) with radio selection and separate X/Y
  where supported; polling dropdown from daemon-reported rates with a
  `poll_rates` config override and a note when rates are not reported.
- Profiles: save/apply/rename/delete, Apply-on-startup toggle, single-instance
  `--toggle` show/hide behaviour.

### Theming
- CSS generated from the active Omarchy theme (`colors.toml`), Hyprland's live
  `decoration:rounding`, and the GTK interface font; Adw colour scheme forced to
  the theme's mode.

### Theme-follow lighting
- Theme colours button in the header; effect-aware (colour-based effects keep
  their effect and take the theme colours, colour-less effects switch to static).
- `lumen-panel --apply-theme` headless mode.
- Omarchy `theme-set.d` hook that waits for the daemon after login and applies
  theme colours on every theme change and boot.

### Tooling
- `--probe`: dump devices and capabilities from the live daemon.
- `tests/drive.py` (`make test`): drives the real UI end to end and verifies
  device listing, setting a static colour, DPI stages and profile save/apply
  against the live daemon.
- `make install` → `~/.local/bin/lumen-panel` (+ `olumen-panel` symlink) and a
  `.desktop` entry; `python -m lumen_panel` for development.
