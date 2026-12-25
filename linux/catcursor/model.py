"""Application state, settings & custom styles persistence, and XDG autostart."""

from __future__ import annotations

import json
import os
import shutil
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from PySide6.QtCore import QObject, QTimer, Signal

from .pose import Act
from .sounds import Sounds
from .still import Store
from .style import BUILTINS, Animal, Style


@dataclass
class Settings:
    selected: str = "midnight"
    enabled: bool = True
    hide_pointer: bool = True
    show_dot: bool = True
    hide_typing: bool = True
    naps: bool = True
    sounds: bool = True
    size: float = 72.0
    opacity: float = 1.0
    sound_volume: float = 0.5

    def to_json(self) -> dict:
        return {
            "selected": self.selected,
            "enabled": self.enabled,
            "hidePointer": self.hide_pointer,
            "showDot": self.show_dot,
            "hideTyping": self.hide_typing,
            "naps": self.naps,
            "sounds": self.sounds,
            "size": self.size,
            "opacity": self.opacity,
            "soundVolume": self.sound_volume,
        }

    @classmethod
    def from_json(cls, d: dict) -> Settings:
        s = cls(
            selected=str(d.get("selected", "midnight")),
            enabled=bool(d.get("enabled", True)),
            hide_pointer=bool(d.get("hidePointer", False)),
            show_dot=bool(d.get("showDot", True)),
            hide_typing=bool(d.get("hideTyping", True)),
            naps=bool(d.get("naps", True)),
            sounds=bool(d.get("sounds", True)),
            size=float(d.get("size", 72.0)),
            opacity=float(d.get("opacity", 1.0)),
            sound_volume=float(d.get("soundVolume", 0.5)),
        )
        s.size = max(36.0, min(150.0, s.size))
        s.opacity = max(0.3, min(1.0, s.opacity))
        s.sound_volume = max(0.05, min(1.0, s.sound_volume))
        return s


def _atomic_write_json(path: Path, data) -> None:
    tmp = path.with_suffix(path.suffix + ".new")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    os.replace(tmp, path)


class Model(QObject):
    changed = Signal()          # active style or style list changed (any edit)
    promoted = Signal()         # built-in style was copied into a new custom style
    structure_changed = Signal() # style selected, added, removed, or layout-affecting field changed
    toggled = Signal(bool)      # cursor enabled/disabled
    settings_changed = Signal() # cursor settings changed

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self.set: Settings = Settings()
        self.custom: list[Style] = []
        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.timeout.connect(self.save)
        self._load()
        self._current: Style = self._find()

    def _load(self) -> None:
        folder = Store.folder()
        sp = folder / "settings.json"
        if sp.is_file():
            try:
                self.set = Settings.from_json(json.loads(sp.read_text(encoding="utf-8")))
            except Exception:
                pass
        lp = folder / "styles.json"
        if lp.is_file():
            try:
                raw = json.loads(lp.read_text(encoding="utf-8"))
                if isinstance(raw, list):
                    self.custom = [Style.from_json(x) for x in raw if isinstance(x, dict)]
            except Exception:
                self.custom.clear()
                try:
                    shutil.copy2(lp, folder / f"styles-unreadable-{int(time.time())}.json")
                except OSError:
                    pass

    def _find(self) -> Style:
        for s in self.custom:
            if s.id == self.set.selected:
                return s
        for s in BUILTINS:
            if s.id == self.set.selected:
                return s
        return BUILTINS[0]

    @property
    def current(self) -> Style:
        return self._current

    @property
    def all_styles(self) -> list[Style]:
        return list(BUILTINS) + list(self.custom)

    def _touch(self, structural: bool = True) -> None:
        self._current = self._find()
        self.save_soon()
        self.changed.emit()
        if structural:
            self.structure_changed.emit()

    def select(self, style_id: str) -> None:
        self.set.selected = style_id
        self._touch(structural=True)

    def edit(self, fn: Callable[[Style], None], structural: bool = False) -> None:
        old = self._current
        s = old.copy()
        fn(s)
        if s.cache_key == old.cache_key:
            return
        promoted = False
        if s.is_builtin:
            s.id = str(uuid.uuid4()).upper()
            if s.name == old.name:
                s.name = f"My {old.name}"
            self.custom.append(s)
            self.set.selected = s.id
            promoted = True
        else:
            for i, item in enumerate(self.custom):
                if item.id == s.id:
                    self.custom[i] = s
                    break
            else:
                return
        # Check whether visibility-affecting fields changed
        vis_changed = (
            s.animal is not old.animal
            or s.pattern is not old.pattern
            or s.accessory is not old.accessory
            or s.power is not old.power
        )
        self._touch(structural=(structural or vis_changed))
        if promoted and not (structural or vis_changed):
            self.promoted.emit()

    def add(self, s: Style) -> None:
        self.custom.append(s)
        self.select(s.id)

    def duplicate(self) -> None:
        s = self._current.copy()
        s.id = str(uuid.uuid4()).upper()
        s.name = "My " + s.name.replace("My ", "")
        self.add(s)

    def remove(self, s: Style) -> None:
        self.custom = [x for x in self.custom if x.id != s.id]
        if self.set.selected == s.id:
            self.set.selected = "midnight"
        self._touch(structural=True)

    def use_picture(self, file_path: str) -> None:
        src = Path(file_path)
        if not src.is_file():
            return
        name = str(uuid.uuid4()).upper() + src.suffix.lower()
        shutil.copy2(src, Store.folder() / name)

        def _apply(st: Style) -> None:
            st.animal = Animal.PICTURE
            st.image_file = name

        self.edit(_apply)

    def toggle(self, enabled: bool) -> None:
        if self.set.enabled == enabled:
            return
        self.set.enabled = enabled
        self.save_soon()
        self.toggled.emit(enabled)
        self.settings_changed.emit()

    def update_setting(self, attr: str, value) -> None:
        if getattr(self.set, attr) == value:
            return
        setattr(self.set, attr, value)
        self.save_soon()
        self.settings_changed.emit()

    def sound(self, act: Act) -> None:
        if self.set.sounds:
            Sounds.shared().play(act, self.current.animal, self.set.sound_volume)

    def save_soon(self) -> None:
        self._save_timer.start(400)

    def save(self) -> None:
        try:
            folder = Store.folder()
            _atomic_write_json(folder / "settings.json", self.set.to_json())
            _atomic_write_json(folder / "styles.json", [s.to_json() for s in self.custom])
        except OSError:
            pass

    @staticmethod
    def _autostart_path() -> Path:
        cfg = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
        return cfg / "autostart" / "cat-cursor.desktop"

    @property
    def at_login(self) -> bool:
        return self._autostart_path().is_file()

    @at_login.setter
    def at_login(self, enabled: bool) -> None:
        p = self._autostart_path()
        if enabled:
            p.parent.mkdir(parents=True, exist_ok=True)
            exe = shutil.which("cat-cursor") or "/usr/bin/cat-cursor"
            p.write_text(
                "[Desktop Entry]\n"
                "Type=Application\n"
                "Name=Cat Cursor\n"
                "Comment=An animated character that chases your mouse pointer\n"
                f"Exec={exe} --background\n"
                "Icon=cat-cursor\n"
                "Terminal=false\n"
                "X-GNOME-Autostart-enabled=true\n",
                encoding="utf-8",
            )
        else:
            try:
                p.unlink()
            except FileNotFoundError:
                pass
