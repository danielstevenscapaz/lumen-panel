"""``python -m lumen_panel`` - development entry point (see bin/lumen-panel)."""

from __future__ import annotations

import sys

from . import __version__

USAGE = """\
usage: lumen-panel [options]

  --probe        list devices and capabilities from the daemon, then exit
  --apply-theme  set the lighting of every device to the Omarchy theme's colours
  --mock         run against two simulated devices (no hardware needed)
  --mock-empty   run against a simulated daemon with no devices
  --toggle       show/hide the window of an already running instance
  --version      print the version
  -h, --help     show this help
"""


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if "-h" in args or "--help" in args:
        print(USAGE)
        return 0
    if "--version" in args:
        print(f"lumen-panel {__version__}")
        return 0

    mock = "--mock" in args or "--mock-empty" in args
    if not mock:
        from .setup_check import check_environment, report

        problems = check_environment()
        if problems:
            report(problems)
            return 1
    if "--probe" in args:
        from .probe import run_probe

        return run_probe(mock=mock)
    if "--apply-theme" in args:
        from .theme_lighting import apply_theme_lighting

        return apply_theme_lighting()

    from .app import run

    return run(args, mock=mock)


if __name__ == "__main__":
    sys.exit(main())
