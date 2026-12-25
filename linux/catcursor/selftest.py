"""Automated logic, rendering, and Studio UI tests."""

from __future__ import annotations

import math
import os
import tempfile
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QTimer
from PySide6.QtGui import QImage

from .follower import Follower, MouseSample
from .maths import V2
from .model import Model
from .pose import ACT_LIST, Act
from .powers import Powers
from .renderer import Renderer
from .rig import CANVAS_H, CANVAS_W, build_rig
from .still import Still
from .style import BUILTINS, Animal, Power, Style


def _nonzero_pixels(img: QImage) -> int:
    img = img.convertToFormat(QImage.Format.Format_ARGB32)
    b = img.constBits()
    # Count pixels with alpha > 16
    mv = memoryview(b)
    return sum(1 for i in range(3, len(mv), 4) if mv[i] > 16)


def run_logic_tests() -> bool:
    ok = True

    def check(name: str, cond: bool, detail: str = "") -> None:
        nonlocal ok
        if cond:
            print(f"  PASS  {name}")
        else:
            ok = False
            print(f"  FAIL  {name}" + (f" — {detail}" if detail else ""))

    # 1. All 18 built-in characters render non-empty images
    rendered_ok = True
    for s in BUILTINS:
        img = Still.image(s, act=Act.IDLE, t=0.2, scale=0.6)
        if img.isNull() or _nonzero_pixels(img) < 50:
            rendered_ok = False
            check(f"render builtin {s.id}", False, "empty image")
    check(f"all {len(BUILTINS)} built-in characters render", rendered_ok)

    # 2. All 16 acts step cleanly and render
    acts_ok = True
    for act in ACT_LIST:
        img = Still.image(BUILTINS[0], act=act, t=0.25, scale=0.5)
        if img.isNull() or _nonzero_pixels(img) < 30:
            acts_ok = False
            check(f"render act {act.value}", False)
    check(f"all {len(ACT_LIST)} animation acts render", acts_ok)

    # 3. Follower state machine reactions
    f = Follower()
    f.jump(V2(200.0, 200.0))
    dt = 1.0 / 60.0

    # Walk/Run chase
    for i in range(45):
        f.step(dt, MouseSample(p=V2(200.0 + i * 14.0, 200.0)))
    check("chases moving pointer", f.pos.x > 500.0 and f.anim.act in (Act.WALK, Act.RUN), f"pos={f.pos.x:.1f} act={f.anim.act}")

    # Left click -> LEFT_PAW
    f.step(dt, MouseSample(p=V2(f.pos.x + 20.0, f.pos.y), left=True, left_clicks=1))
    check("left click triggers paw tap", f.anim.act is Act.LEFT_PAW and f.cue is Act.LEFT_PAW)

    # Drag (hold left button and move > 6px) -> DRAG
    drag_p = V2(f.pos.x + 20.0, f.pos.y)
    for i in range(1, 10):
        f.step(dt, MouseSample(p=V2(drag_p.x + i * 4.0, drag_p.y), left=True))
    check("drag triggers drag animation", f.anim.act is Act.DRAG, f"act={f.anim.act}")

    # Release and right click -> RIGHT_PAW
    for _ in range(35):
        f.step(dt, MouseSample(p=V2(f.pos.x, f.pos.y)))
    f.step(dt, MouseSample(p=V2(f.pos.x, f.pos.y), right=True, right_clicks=1))
    check("right click triggers right paw tap", f.anim.act is Act.RIGHT_PAW and f.cue is Act.RIGHT_PAW)

    # Release and middle/other click -> BOTH_PAWS
    for _ in range(35):
        f.step(dt, MouseSample(p=V2(f.pos.x, f.pos.y)))
    f.step(dt, MouseSample(p=V2(f.pos.x, f.pos.y), other=True, other_clicks=1))
    check("middle click triggers both paws", f.anim.act is Act.BOTH_PAWS and f.cue is Act.BOTH_PAWS)

    # Release and scroll -> ROLL
    for _ in range(35):
        f.step(dt, MouseSample(p=V2(f.pos.x, f.pos.y)))
    f.step(dt, MouseSample(p=V2(f.pos.x, f.pos.y), scroll=6.0))
    check("scroll triggers roll", f.anim.act is Act.ROLL)

    # Busy (opening an app) -> LOADING (mouse stationary while waiting for app)
    still_p = V2(f.pos.x, f.pos.y)
    for _ in range(90):
        f.step(dt, MouseSample(p=still_p))
    for _ in range(10):
        f.step(dt, MouseSample(p=still_p, busy=True))
    check("opening an app triggers loading spinner", f.anim.act is Act.LOADING, f"act={f.anim.act}")

    # Volume change -> MEOW
    f.step(dt, MouseSample(p=V2(f.pos.x, f.pos.y), volume=0.75))
    check("volume change triggers meow", f.anim.act is Act.MEOW and f.cue is Act.MEOW)

    # Hard shake -> FALL
    f2 = Follower()
    f2.jump(V2(400.0, 400.0))
    hit_fall = False
    for i in range(60):
        x = 400.0 + (90.0 if (i // 3) % 2 == 0 else -90.0)
        f2.step(dt, MouseSample(p=V2(x, 400.0)))
        if f2.anim.act is Act.FALL:
            hit_fall = True
            break
    check("hard shake triggers dizzy fall", hit_fall)

    # Gentle shake -> PURR
    f3 = Follower()
    f3.jump(V2(400.0, 400.0))
    hit_purr = False
    for i in range(180):
        x = 400.0 + 26.0 * math.sin(i * 0.45)
        f3.step(dt, MouseSample(p=V2(x, 400.0)))
        if f3.anim.act is Act.PURR:
            hit_purr = True
            break
    check("gentle shake triggers purr", hit_purr)

    # Idle -> Sit -> Sleep
    f4 = Follower()
    f4.jump(V2(300.0, 300.0))
    saw_sit = False
    saw_sleep = False
    for _ in range(500):
        f4.step(0.1, MouseSample(p=V2(300.0, 300.0)))
        if f4.anim.act is Act.SIT:
            saw_sit = True
        if f4.anim.act is Act.SLEEP:
            saw_sleep = True
    check("idle transitions to sit and sleep", saw_sit and saw_sleep)

    # 4. All 6 superhero powers generate and render sparks
    heroes = [s for s in BUILTINS if s.power is not Power.NONE]
    powers_ok = True
    for s in heroes:
        pw = Powers()
        for i in range(25):
            feet = V2(60.0 + i * 12.0, 100.0)
            pw.step(dt, s.power, s, feet, 0.9, Act.RUN, Act.LEFT_PAW if i == 10 else None, V2(feet.x + 25.0, feet.y))
        sp = pw.sparks(s, 0.9)
        img = Renderer.shared().render_sparks(sp, 0.0, 0.0, 400.0, 220.0, 200, 110)
        if len(sp) == 0 or _nonzero_pixels(img) < 10:
            powers_ok = False
            check(f"hero power {s.id}", False)
    check(f"all {len(heroes)} superhero powers render sparks", powers_ok)

    # 5. Settings & custom style persistence
    old_env = os.environ.get("CATCURSOR_DIR")
    with tempfile.TemporaryDirectory(prefix="catcursor-test-") as td:
        os.environ["CATCURSOR_DIR"] = td
        try:
            m1 = Model()
            m1.edit(lambda st: setattr(st, "fur", "123456"))
            m1.update_setting("size", 96.0)
            m1.save()
            m2 = Model()
            check(
                "settings and custom styles persist across restart",
                len(m2.custom) == 1 and m2.current.fur == "123456" and abs(m2.set.size - 96.0) < 0.1,
            )
            m2.remove(m2.current)
            check("delete custom style falls back to Midnight", len(m2.custom) == 0 and m2.current.id == "midnight")
        finally:
            if old_env is None:
                os.environ.pop("CATCURSOR_DIR", None)
            else:
                os.environ["CATCURSOR_DIR"] = old_env

    # 6. App icon & head icon render cleanly
    icon_img = Still.app_icon(BUILTINS[0], 128)
    head_img = Still.head(BUILTINS[0], 64)
    check("app icon and tray head render", _nonzero_pixels(icon_img) > 4000 and _nonzero_pixels(head_img) > 500)

    # 7. Wayland XCursor + Plasma 6 scalable SVG cursor theme generator
    from .cursor_hide import BLANK_THEME, DOT_THEME, build_xcursor_bytes, install_cursor_themes
    dot_cur = build_xcursor_bytes(dot=True)
    blank_cur = build_xcursor_bytes(dot=False)
    check(
        "Wayland XCursor dot and blank binaries are valid",
        dot_cur[:4] == b"Xcur" and blank_cur[:4] == b"Xcur" and len(dot_cur) == len(blank_cur) and dot_cur != blank_cur,
    )
    old_icons = os.environ.get("CATCURSOR_ICONS_DIR")
    with tempfile.TemporaryDirectory(prefix="catcursor-icons-") as td:
        os.environ["CATCURSOR_ICONS_DIR"] = td
        try:
            install_cursor_themes("breeze_cursors")
            ok_themes = all(
                (Path(td) / name / "cursors" / "default").is_file()
                and (Path(td) / name / "cursors_scalable" / "default" / "default.svg").is_file()
                and (Path(td) / name / "cursors_scalable" / "default" / "metadata.json").is_file()
                for name in (DOT_THEME, BLANK_THEME)
            )
            check("cursor themes include both XCursor and Plasma 6 SVG", ok_themes)
        finally:
            if old_icons is None:
                os.environ.pop("CATCURSOR_ICONS_DIR", None)
            else:
                os.environ["CATCURSOR_ICONS_DIR"] = old_icons

    # 8. Native Wayland ext_idle_notifier_v1 symbols exported from _catshader.so
    sh_lib = Renderer.shared()._lib
    has_idle_syms = all(
        hasattr(sh_lib, sym)
        for sym in ("wl_idle_start", "wl_idle_is_active", "wl_idle_version", "wl_idle_poll", "wl_idle_stop")
    )
    check("native Wayland ext_idle_notifier_v1 symbols present", has_idle_syms)

    print("ALL LOGIC TESTS PASSED" if ok else "SOME LOGIC TESTS FAILED")
    return ok


def run_studio_test(out_dir: str) -> bool:
    from .studio import StudioWindow

    Path(out_dir).mkdir(parents=True, exist_ok=True)
    old_env = os.environ.get("CATCURSOR_DIR")
    with tempfile.TemporaryDirectory(prefix="catcursor-studio-") as td:
        os.environ["CATCURSOR_DIR"] = td
        try:
            m = Model()
            win = StudioWindow(m, backend_label="Test", can_hide_cursor=True)
            win.show()
            QCoreApplication.processEvents()
            # Exercise style switch, surprise me, hero switch, cursor tab
            m.select("voltpaw")
            QCoreApplication.processEvents()
            win._tab_cursor.click()
            QCoreApplication.processEvents()
            win._tab_style.click()
            QCoreApplication.processEvents()
            pix = win.grab()
            shot = Path(out_dir) / "studio-test.png"
            pix.save(str(shot), "PNG")
            win.close()
            QCoreApplication.processEvents()
            ok = shot.is_file() and shot.stat().st_size > 5000
            print(f"Studio test: {'PASS' if ok else 'FAIL'} ({shot})")
            return ok
        finally:
            if old_env is None:
                os.environ.pop("CATCURSOR_DIR", None)
            else:
                os.environ["CATCURSOR_DIR"] = old_env
