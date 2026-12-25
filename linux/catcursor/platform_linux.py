"""Linux desktop integration: LayerShellQt Wayland overlay, KDE KWin/X11/evdev pointer tracking, PipeWire volume."""

from __future__ import annotations

import ctypes
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QObject, QPointF, QTimer, Slot
from PySide6.QtGui import QCursor, QGuiApplication, QWindow

from .follower import MouseSample
from .maths import V2


def is_wayland() -> bool:
    plat = QGuiApplication.platformName().lower()
    if plat:
        return "wayland" in plat
    return os.environ.get("XDG_SESSION_TYPE", "").lower() == "wayland" or bool(os.environ.get("WAYLAND_DISPLAY"))


def is_kde() -> bool:
    desk = (os.environ.get("XDG_CURRENT_DESKTOP", "") + " " + os.environ.get("DESKTOP_SESSION", "")).lower()
    return "kde" in desk or "plasma" in desk


class LayerShellHelper:
    """Attaches a per-window zwlr_layer_shell_v1 surface via Fedora's libLayerShellQtInterface.so.6."""

    ANCHOR_NONE = 0
    ANCHOR_TOP = 1
    ANCHOR_BOTTOM = 2
    ANCHOR_LEFT = 4
    ANCHOR_RIGHT = 8
    ANCHOR_ALL = 15

    LAYER_BACKGROUND = 0
    LAYER_BOTTOM = 1
    LAYER_TOP = 2
    LAYER_OVERLAY = 3

    KB_NONE = 0
    KB_EXCLUSIVE = 1
    KB_ON_DEMAND = 2

    _lib: Optional[ctypes.CDLL] = None
    _checked: bool = False

    @classmethod
    def _load(cls) -> Optional[ctypes.CDLL]:
        if cls._checked:
            return cls._lib
        cls._checked = True
        try:
            lib = ctypes.CDLL("libLayerShellQtInterface.so.6")
            lib._ZN12LayerShellQt6Window3getEP7QWindow.argtypes = [ctypes.c_void_p]
            lib._ZN12LayerShellQt6Window3getEP7QWindow.restype = ctypes.c_void_p

            lib._ZN12LayerShellQt6Window8setLayerENS0_5LayerE.argtypes = [ctypes.c_void_p, ctypes.c_int]
            lib._ZN12LayerShellQt6Window8setLayerENS0_5LayerE.restype = None

            lib._ZN12LayerShellQt6Window10setAnchorsE6QFlagsINS0_6AnchorEE.argtypes = [ctypes.c_void_p, ctypes.c_int]
            lib._ZN12LayerShellQt6Window10setAnchorsE6QFlagsINS0_6AnchorEE.restype = None

            lib._ZN12LayerShellQt6Window16setExclusiveZoneEi.argtypes = [ctypes.c_void_p, ctypes.c_int]
            lib._ZN12LayerShellQt6Window16setExclusiveZoneEi.restype = None

            lib._ZN12LayerShellQt6Window24setKeyboardInteractivityENS0_21KeyboardInteractivityE.argtypes = [ctypes.c_void_p, ctypes.c_int]
            lib._ZN12LayerShellQt6Window24setKeyboardInteractivityENS0_21KeyboardInteractivityE.restype = None

            lib._ZN12LayerShellQt6Window17setActivateOnShowEb.argtypes = [ctypes.c_void_p, ctypes.c_bool]
            lib._ZN12LayerShellQt6Window17setActivateOnShowEb.restype = None

            cls._lib = lib
        except Exception:
            cls._lib = None
        return cls._lib

    @classmethod
    def configure_overlay(cls, qwin: Optional[QWindow]) -> bool:
        if qwin is None or not is_wayland():
            return False
        lib = cls._load()
        if lib is None:
            return False
        try:
            import shiboken6
            ptr = shiboken6.getCppPointer(qwin)[0]
            if not ptr:
                return False
            ls_win = lib._ZN12LayerShellQt6Window3getEP7QWindow(ctypes.c_void_p(ptr))
            if not ls_win:
                return False
            lib._ZN12LayerShellQt6Window8setLayerENS0_5LayerE(ctypes.c_void_p(ls_win), cls.LAYER_OVERLAY)
            lib._ZN12LayerShellQt6Window10setAnchorsE6QFlagsINS0_6AnchorEE(ctypes.c_void_p(ls_win), cls.ANCHOR_ALL)
            lib._ZN12LayerShellQt6Window16setExclusiveZoneEi(ctypes.c_void_p(ls_win), -1)
            lib._ZN12LayerShellQt6Window24setKeyboardInteractivityENS0_21KeyboardInteractivityE(ctypes.c_void_p(ls_win), cls.KB_NONE)
            lib._ZN12LayerShellQt6Window17setActivateOnShowEb(ctypes.c_void_p(ls_win), False)
            return True
        except Exception:
            return False


class _KWinCursorReceiver(QObject):
    """DBus endpoint receiving global pointer coordinates from a temporary KWin script."""

    def __init__(self, on_pos, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._on_pos = on_pos

    @Slot(int, int)
    def SetPos(self, x: int, y: int) -> None:
        self._on_pos(float(x), float(y))


class _KWinWaylandBridge:
    """Loads a tiny temporary KWin JS script over Session DBus to track global cursorPos on KDE Plasma Wayland."""

    SERVICE = "org.catcursor.App"
    PATH = "/Cursor"
    SCRIPT_NAME = "catcursor_pointer_bridge"

    def __init__(self, on_pos) -> None:
        self._on_pos = on_pos
        self._receiver: Optional[_KWinCursorReceiver] = None
        self._script_file: Optional[Path] = None
        self._active: bool = False

    @property
    def active(self) -> bool:
        return self._active

    def start(self) -> bool:
        if not is_wayland() or not is_kde():
            return False
        try:
            from PySide6.QtDBus import QDBusConnection, QDBusInterface, QDBusReply

            bus = QDBusConnection.sessionBus()
            if not bus.isConnected():
                return False

            bus.registerService(self.SERVICE)
            self._receiver = _KWinCursorReceiver(self._on_pos)
            bus.registerObject(
                self.PATH,
                self._receiver,
                QDBusConnection.RegisterOption.ExportAllSlots,
            )

            iface = QDBusInterface("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting", bus)
            if not iface.isValid():
                return False

            # Unload stale copy if a previous run crashed
            iface.call("unloadScript", self.SCRIPT_NAME)

            js = (
                "var lastX = -99999, lastY = -99999;\n"
                "function sendPos() {\n"
                "  var p = workspace.cursorPos;\n"
                "  if (!p) return;\n"
                "  var x = Math.round(p.x), y = Math.round(p.y);\n"
                "  if (x !== lastX || y !== lastY) {\n"
                "    lastX = x; lastY = y;\n"
                f'    callDBus("{self.SERVICE}", "{self.PATH}", "", "SetPos", x, y);\n'
                "  }\n"
                "}\n"
                "if (workspace.cursorPosChanged) {\n"
                "  workspace.cursorPosChanged.connect(sendPos);\n"
                "}\n"
                "sendPos();\n"
            )
            fd, tmp_name = tempfile.mkstemp(prefix="catcursor-kwin-", suffix=".js")
            os.close(fd)
            self._script_file = Path(tmp_name)
            self._script_file.write_text(js, encoding="utf-8")

            reply = iface.call("loadScript", str(self._script_file), self.SCRIPT_NAME)
            script_id = reply.arguments()[0] if reply.arguments() else -1
            if isinstance(script_id, int) and script_id >= 0:
                # Start either via /Scripting start() or /Scripting/Script<id> run()
                s_iface = QDBusInterface("org.kde.KWin", f"/Scripting/Script{script_id}", "org.kde.kwin.Script", bus)
                if s_iface.isValid():
                    s_iface.call("run")
                else:
                    iface.call("start")
                self._active = True
                return True
        except Exception:
            pass
        self.stop()
        return False

    def stop(self) -> None:
        self._active = False
        try:
            from PySide6.QtDBus import QDBusConnection, QDBusInterface
            bus = QDBusConnection.sessionBus()
            if bus.isConnected():
                iface = QDBusInterface("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting", bus)
                if iface.isValid():
                    iface.call("unloadScript", self.SCRIPT_NAME)
                bus.unregisterObject(self.PATH)
                bus.unregisterService(self.SERVICE)
        except Exception:
            pass
        if self._script_file is not None:
            try:
                self._script_file.unlink()
            except OSError:
                pass
            self._script_file = None
        self._receiver = None


class _EvdevMouseListener:
    """Optional pointer-only evdev listener (mouse buttons & scroll on Wayland when user is in 'input' group).
    Strictly ignores keyboard devices; never reads keycodes."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self.active = False
        self._left = False
        self._right = False
        self._other = False
        self._left_clicks = 0
        self._right_clicks = 0
        self._other_clicks = 0
        self._scroll = 0.0
        self._rel_dx = 0.0
        self._rel_dy = 0.0

    def start(self) -> bool:
        try:
            import evdev
            from evdev import ecodes
        except Exception:
            return False

        devices = []
        for path in evdev.list_devices():
            try:
                dev = evdev.InputDevice(path)
                caps = dev.capabilities()
                keys = set(caps.get(ecodes.EV_KEY, []))
                rels = set(caps.get(ecodes.EV_REL, []))
                # Only open mouse/touchpad devices with BTN_LEFT and relative/wheel axes — never keyboards
                if ecodes.BTN_LEFT in keys and (ecodes.REL_X in rels or ecodes.REL_WHEEL in rels):
                    devices.append(dev)
                else:
                    dev.close()
            except Exception:
                continue

        if not devices:
            return False

        self.active = True
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, args=(devices,), daemon=True, name="catcursor-evdev")
        self._thread.start()
        return True

    def _loop(self, devices) -> None:
        import select
        from evdev import ecodes

        fd_map = {d.fd: d for d in devices}
        try:
            while not self._stop.is_set():
                r, _, _ = select.select(list(fd_map.keys()), [], [], 0.1)
                for fd in r:
                    dev = fd_map.get(fd)
                    if dev is None:
                        continue
                    try:
                        for ev in dev.read():
                            with self._lock:
                                if ev.type == ecodes.EV_KEY:
                                    down = ev.value != 0
                                    if ev.code == ecodes.BTN_LEFT:
                                        if down and not self._left:
                                            self._left_clicks += 1
                                        self._left = down
                                    elif ev.code == ecodes.BTN_RIGHT:
                                        if down and not self._right:
                                            self._right_clicks += 1
                                        self._right = down
                                    elif ev.code == ecodes.BTN_MIDDLE:
                                        if down and not self._other:
                                            self._other_clicks += 1
                                        self._other = down
                                elif ev.type == ecodes.EV_REL:
                                    if ev.code == ecodes.REL_WHEEL:
                                        self._scroll += ev.value * 6.0
                                    elif ev.code == ecodes.REL_HWHEEL:
                                        self._scroll += ev.value * 4.0
                                    elif ev.code == ecodes.REL_X:
                                        self._rel_dx += ev.value
                                    elif ev.code == ecodes.REL_Y:
                                        self._rel_dy += ev.value
                    except OSError:
                        fd_map.pop(fd, None)
        finally:
            for d in devices:
                try:
                    d.close()
                except Exception:
                    pass

    def drain(self) -> tuple[bool, bool, bool, int, int, int, float, float, float]:
        with self._lock:
            res = (
                self._left, self._right, self._other,
                self._left_clicks, self._right_clicks, self._other_clicks,
                self._scroll, self._rel_dx, self._rel_dy,
            )
            self._left_clicks = 0
            self._right_clicks = 0
            self._other_clicks = 0
            self._scroll = 0.0
            self._rel_dx = 0.0
            self._rel_dy = 0.0
            return res

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=0.5)
            self._thread = None
        self.active = False


class _X11Backend:
    """Global cursor position, buttons, and optional cursor hiding on X11."""

    def __init__(self) -> None:
        self._x11 = None
        self._xfixes = None
        self._dpy = None
        self._root = 0
        self._hidden = False
        self._prev_mask = 0
        self.active = False

    def start(self) -> bool:
        if is_wayland() or not os.environ.get("DISPLAY"):
            return False
        try:
            x11 = ctypes.CDLL("libX11.so.6")
            x11.XOpenDisplay.argtypes = [ctypes.c_char_p]
            x11.XOpenDisplay.restype = ctypes.c_void_p
            x11.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
            x11.XDefaultRootWindow.restype = ctypes.c_ulong
            x11.XQueryPointer.argtypes = [
                ctypes.c_void_p, ctypes.c_ulong,
                ctypes.POINTER(ctypes.c_ulong), ctypes.POINTER(ctypes.c_ulong),
                ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_int),
                ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_int),
                ctypes.POINTER(ctypes.c_uint),
            ]
            x11.XQueryPointer.restype = ctypes.c_int
            x11.XCloseDisplay.argtypes = [ctypes.c_void_p]
            x11.XFlush.argtypes = [ctypes.c_void_p]

            dpy = x11.XOpenDisplay(None)
            if not dpy:
                return False
            self._x11 = x11
            self._dpy = dpy
            self._root = x11.XDefaultRootWindow(dpy)
            try:
                xf = ctypes.CDLL("libXfixes.so.3")
                xf.XFixesHideCursor.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
                xf.XFixesShowCursor.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
                self._xfixes = xf
            except Exception:
                self._xfixes = None
            self.active = True
            return True
        except Exception:
            return False

    def poll(self) -> Optional[tuple[float, float, bool, bool, bool, int, int, int]]:
        if not self.active or not self._dpy:
            return None
        root_ret = ctypes.c_ulong()
        child_ret = ctypes.c_ulong()
        rx = ctypes.c_int()
        ry = ctypes.c_int()
        wx = ctypes.c_int()
        wy = ctypes.c_int()
        mask = ctypes.c_uint()
        ok = self._x11.XQueryPointer(
            self._dpy, self._root,
            ctypes.byref(root_ret), ctypes.byref(child_ret),
            ctypes.byref(rx), ctypes.byref(ry),
            ctypes.byref(wx), ctypes.byref(wy),
            ctypes.byref(mask),
        )
        if not ok:
            return None
        m = mask.value
        # Button1Mask=1<<8, Button2Mask=1<<9, Button3Mask=1<<10
        left = bool(m & (1 << 8))
        other = bool(m & (1 << 9))
        right = bool(m & (1 << 10))
        prev_l = bool(self._prev_mask & (1 << 8))
        prev_o = bool(self._prev_mask & (1 << 9))
        prev_r = bool(self._prev_mask & (1 << 10))
        self._prev_mask = m
        return (
            float(rx.value), float(ry.value),
            left, right, other,
            1 if (left and not prev_l) else 0,
            1 if (right and not prev_r) else 0,
            1 if (other and not prev_o) else 0,
        )

    def set_cursor_hidden(self, hide: bool) -> None:
        if not self.active or not self._xfixes or not self._dpy:
            return
        if hide and not self._hidden:
            self._xfixes.XFixesHideCursor(self._dpy, self._root)
            self._x11.XFlush(self._dpy)
            self._hidden = True
        elif not hide and self._hidden:
            self._xfixes.XFixesShowCursor(self._dpy, self._root)
            self._x11.XFlush(self._dpy)
            self._hidden = False

    def stop(self) -> None:
        self.set_cursor_hidden(False)
        if self._dpy and self._x11:
            try:
                self._x11.XCloseDisplay(self._dpy)
            except Exception:
                pass
        self._dpy = None
        self.active = False


class VolumeMonitor:
    """Polls PipeWire (wpctl) or PulseAudio (pactl) default audio sink volume in a background thread."""

    def __init__(self) -> None:
        self._wpctl = shutil.which("wpctl")
        self._pactl = shutil.which("pactl")
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._last: Optional[float] = None
        self._event: Optional[float] = None

    def start(self) -> None:
        if not self._wpctl and not self._pactl:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True, name="catcursor-vol")
        self._thread.start()

    def _read_volume(self) -> Optional[float]:
        try:
            if self._wpctl:
                out = subprocess.check_output(
                    [self._wpctl, "get-volume", "@DEFAULT_AUDIO_SINK@"],
                    stderr=subprocess.DEVNULL,
                    timeout=0.5,
                    text=True,
                )
                if "MUTED" in out.upper():
                    return 0.0
                m = re.search(r"([0-9]+(?:\.[0-9]+)?)", out)
                if m:
                    return max(0.0, min(1.0, float(m.group(1))))
            elif self._pactl:
                out = subprocess.check_output(
                    [self._pactl, "get-sink-volume", "@DEFAULT_SINK@"],
                    stderr=subprocess.DEVNULL,
                    timeout=0.5,
                    text=True,
                )
                m = re.search(r"(\d+)%", out)
                if m:
                    return max(0.0, min(1.0, int(m.group(1)) / 100.0))
        except Exception:
            pass
        return None

    def _loop(self) -> None:
        self._last = self._read_volume()
        while not self._stop.wait(0.28):
            v = self._read_volume()
            if v is not None:
                with self._lock:
                    if self._last is not None and abs(v - self._last) > 0.004:
                        self._event = v
                    self._last = v

    def pop_event(self) -> Optional[float]:
        with self._lock:
            e = self._event
            self._event = None
            return e

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=0.5)
            self._thread = None


class PointerTracker:
    """Unified Fedora Linux pointer/click/scroll/volume tracker across KDE Wayland, Hyprland, X11, and evdev."""

    def __init__(self) -> None:
        self._x11 = _X11Backend()
        self._kwin = _KWinWaylandBridge(self._on_kwin_pos)
        self._evdev = _EvdevMouseListener()
        self._vol = VolumeMonitor()
        self._hyprctl = shutil.which("hyprctl") if os.environ.get("HYPRLAND_INSTANCE_SIGNATURE") else None
        self._pos_x: float = 400.0
        self._pos_y: float = 400.0
        self._has_kwin_pos: bool = False
        self._screen_h: float = 1080.0
        self._backend_name: str = "Qt"

    @property
    def backend_name(self) -> str:
        return self._backend_name

    @property
    def can_hide_cursor(self) -> bool:
        return self._x11.active

    def _on_kwin_pos(self, x: float, y: float) -> None:
        self._pos_x = x
        self._pos_y = y
        self._has_kwin_pos = True

    def start(self, screen_h: float) -> None:
        self._screen_h = max(1.0, screen_h)
        qp = QCursor.pos()
        self._pos_x, self._pos_y = float(qp.x()), float(qp.y())

        parts: list[str] = []
        if self._x11.start():
            parts.append("X11")
        else:
            if self._kwin.start():
                parts.append("KDE Plasma Wayland (KWin)")
            elif self._hyprctl:
                parts.append("Hyprland Wayland")
            if self._evdev.start():
                parts.append("evdev mouse")
        if not parts:
            parts.append("Wayland (Qt)" if is_wayland() else "Qt")
        self._backend_name = " + ".join(parts)
        self._vol.start()

    def set_cursor_hidden(self, hide: bool) -> None:
        self._x11.set_cursor_hidden(hide)

    def sample(self, screen_x: float, screen_y: float, screen_w: float, screen_h: float) -> MouseSample:
        self._screen_h = max(1.0, screen_h)
        m = MouseSample()
        px, py = self._pos_x, self._pos_y

        if self._x11.active:
            res = self._x11.poll()
            if res is not None:
                px, py, m.left, m.right, m.other, m.left_clicks, m.right_clicks, m.other_clicks = res
                self._pos_x, self._pos_y = px, py
        else:
            if self._hyprctl and not self._has_kwin_pos:
                try:
                    out = subprocess.check_output([self._hyprctl, "cursorpos"], timeout=0.05, text=True)
                    parts = out.strip().split(",")
                    if len(parts) == 2:
                        px, py = float(parts[0].strip()), float(parts[1].strip())
                        self._pos_x, self._pos_y = px, py
                except Exception:
                    pass
            elif not self._has_kwin_pos:
                qp = QCursor.pos()
                if qp.x() != 0 or qp.y() != 0:
                    px, py = float(qp.x()), float(qp.y())
                    self._pos_x, self._pos_y = px, py

            if self._evdev.active:
                l, r, o, lc, rc, oc, sc, rdx, rdy = self._evdev.drain()
                m.left, m.right, m.other = l, r, o
                m.left_clicks, m.right_clicks, m.other_clicks = lc, rc, oc
                m.scroll = sc
                if not self._has_kwin_pos and not self._hyprctl and (rdx != 0.0 or rdy != 0.0):
                    px = max(screen_x, min(screen_x + screen_w, self._pos_x + rdx))
                    py = max(screen_y, min(screen_y + screen_h, self._pos_y + rdy))
                    self._pos_x, self._pos_y = px, py

        # Convert global screen Y-down coordinates into overlay-local Y-up coordinates
        local_x = px - screen_x
        local_y_up = screen_h - (py - screen_y)
        m.p = V2(local_x, local_y_up)
        m.volume = self._vol.pop_event()
        return m

    def stop(self) -> None:
        self._vol.stop()
        self._evdev.stop()
        self._kwin.stop()
        self._x11.stop()
