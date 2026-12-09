"""Profiles and app settings, stored as JSON under ~/.config/lumen-panel/.

    profiles/<slug>.json   one named profile: the full state of every device
    config.json            DPI stages per device, startup profile, poll-rate overrides
"""

from __future__ import annotations

import json
import os
import re
import shutil
from pathlib import Path

CONFIG_DIR = Path(os.environ.get("XDG_CONFIG_HOME", "~/.config")).expanduser() / "lumen-panel"
LEGACY_DIR = CONFIG_DIR.parent / "razer-panel"


def migrate_legacy_config() -> None:
    """Carry profiles and DPI stages over from the panel's pre-rename name.

    The old directory is left in place, so nothing is lost if the user wants
    to go back; this only runs once, when the new directory does not exist.
    """
    if CONFIG_DIR.exists() or not LEGACY_DIR.is_dir():
        return
    try:
        shutil.copytree(LEGACY_DIR, CONFIG_DIR)
    except OSError:
        pass  # a broken copy is not worth refusing to start over


migrate_legacy_config()


def slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9._-]+", "-", name.strip().lower()).strip("-")
    return slug or "profile"


def _read(path: Path):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return None


def _write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n")
    tmp.replace(path)


class ProfileStore:
    def __init__(self, root: Path = CONFIG_DIR):
        self.dir = Path(root) / "profiles"

    def _path(self, name: str) -> Path:
        return self.dir / f"{slugify(name)}.json"

    def list(self) -> list[str]:
        names = []
        for path in sorted(self.dir.glob("*.json")):
            data = _read(path)
            if isinstance(data, dict):
                names.append(str(data.get("name") or path.stem))
        return names

    def load(self, name: str) -> dict | None:
        data = _read(self._path(name))
        return data if isinstance(data, dict) else None

    def save(self, name: str, data: dict) -> None:
        _write(self._path(name), {**data, "name": name})

    def delete(self, name: str) -> None:
        self._path(name).unlink(missing_ok=True)

    def rename(self, old: str, new: str) -> None:
        data = self.load(old)
        if data is None:
            return
        self.save(new, data)
        if self._path(old) != self._path(new):
            self.delete(old)


class Config:
    def __init__(self, root: Path = CONFIG_DIR):
        self.path = Path(root) / "config.json"
        data = _read(self.path)
        self.data: dict = data if isinstance(data, dict) else {}

    def save(self) -> None:
        _write(self.path, self.data)

    @property
    def startup_profile(self) -> str | None:
        return self.data.get("startup_profile")

    @startup_profile.setter
    def startup_profile(self, name: str | None) -> None:
        if name is None:
            self.data.pop("startup_profile", None)
        else:
            self.data["startup_profile"] = name

    def stages(self, serial: str) -> list[dict]:
        stages = self.data.get("stages", {}).get(serial)
        return [dict(s) for s in stages] if isinstance(stages, list) else []

    def set_stages(self, serial: str, stages: list[dict]) -> None:
        self.data.setdefault("stages", {})[serial] = stages
        self.save()

    def poll_rate_overrides(self) -> dict:
        overrides = self.data.get("poll_rates")
        return overrides if isinstance(overrides, dict) else {}
