"""Pre-flight check: is openrazer installed and usable by this user?

Nothing is installed or changed here.  When something is missing the panel
prints exactly what to install and which group to join, then stops.
"""

from __future__ import annotations

import grp
import importlib.util
import os
import shutil
import subprocess
import sys
from pathlib import Path

DAEMON_PACKAGES = ("openrazer-daemon", "openrazer-daemon-git")
DRIVER_PACKAGES = ("openrazer-driver-dkms", "openrazer-driver", "openrazer-driver-git")
GROUPS = ("openrazer", "plugdev")  # Arch uses "openrazer", Debian/Ubuntu "plugdev"


def _pacman_installed(packages) -> bool | None:
    """True/False when pacman can answer, None when it cannot."""
    if not shutil.which("pacman"):
        return None
    for package in packages:
        if subprocess.run(["pacman", "-Qq", package], capture_output=True).returncode == 0:
            return True
    return False


def _group_names() -> set[str]:
    gids = set(os.getgroups()) | {os.getgid()}
    return {g.gr_name for g in grp.getgrall() if g.gr_gid in gids}


def _group_exists(name: str) -> bool:
    try:
        grp.getgrnam(name)
        return True
    except KeyError:
        return False


def check_environment() -> list[str]:
    """Return one line per missing prerequisite; empty when all is in place."""
    problems = []

    daemon = _pacman_installed(DAEMON_PACKAGES)
    if daemon is None:
        daemon = bool(shutil.which("openrazer-daemon") or importlib.util.find_spec("openrazer_daemon"))
    if not daemon:
        problems.append("openrazer-daemon is not installed  ->  sudo pacman -S openrazer-daemon")

    driver = _pacman_installed(DRIVER_PACKAGES)
    if driver is None:
        driver = Path("/sys/module/razeraccessory").exists()
    if not driver:
        problems.append(
            "the openrazer kernel driver is not installed  ->  sudo pacman -S openrazer-driver-dkms"
            "   (or openrazer-driver when your kernel ships the Razer modules)"
        )

    if not _group_names() & set(GROUPS):
        group = next((g for g in GROUPS if _group_exists(g)), GROUPS[0])
        problems.append(
            f"your user is not in the '{group}' group  ->  sudo usermod -aG {group} $USER"
            "   (then log out and back in)"
        )
    return problems


def report(problems: list[str]) -> None:
    print("openrazer is not set up for this user:\n", file=sys.stderr)
    for line in problems:
        print(f"  * {line}", file=sys.stderr)
    print("\nNothing was installed or changed.", file=sys.stderr)
