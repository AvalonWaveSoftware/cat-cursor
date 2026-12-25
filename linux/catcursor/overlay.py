"""Transparent click-through full-screen overlay drawing the cat, hero powers, cursor dot, and yarn."""

from __future__ import annotations

import math
import random
import time
from typing import Optional

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter, QPainterPath, QPen, QRegion
from PySide6.QtWidgets import QWidget

from .effects import draw_effects, qcolor_hex
from .follower import Follower, MouseSample
from .maths import V2, frac
from .model import Model
from .platform_linux import LayerShellHelper, PointerTracker, is_wayland
from .pose import Act
from .powers import Powers
from .renderer import Renderer
from .rig import CANVAS_H, CANVAS_W, ORIGIN_X, ORIGIN_Y, build_rig
from .still import Sticker
from .style import Animal, Power


class YarnBall:
    """A ball of yarn living in overlay coordinates (Y-up)."""

    def __init__(self) -> None:
        self.present: bool = False
        self.x: float = 0.0
        self.y: float = 0.0
        self.vx: float = 0.0
        self.vy: float = 0.0
        self.spin: float = 0.0
        self.r: float = 17.0
        self._last_p: Optional[V2] = None

    @property
    def moving(self) -> bool:
        return self.present and math.hypot(self.vx, self.vy) > 3.0

    def toss(self, p: V2) -> None:
        self.present = True
        self.x, self.y = p.x, p.y
        self.vx = random.uniform(380.0, 620.0) * (1.0 if random.random() < 0.5 else -1.0)
        self.vy = random.uniform(-300.0, 300.0)
        self._last_p = V2(p.x, p.y)

    def remove(self) -> None:
        self.present = False
        self.vx = 0.0
        self.vy = 0.0

    def step(self, dt: float, p: V2, held: bool, screen_w: float, screen_h: float) -> None:
        if not self.present:
            return
        lp = self._last_p if self._last_p is not None else p
        self._last_p = V2(p.x, p.y)
        pvx = (p.x - lp.x) / max(dt, 0.001)
        pvy = (p.y - lp.y) / max(dt, 0.001)

        ox = self.x - p.x
        oy = self.y - p.y
        dd = math.hypot(ox, oy)
        sp = math.hypot(pvx, pvy)
        if dd < self.r + 8.0 and sp > 280.0:
            n = max(dd, 1.0)
            push = min(750.0, sp * 0.5)
            self.vx = ox / n * push * 0.4 + pvx / max(sp, 1.0) * push
            self.vy = oy / n * push * 0.4 + pvy / max(sp, 1.0) * push

        self.x += self.vx * dt
        self.y += self.vy * dt
        self.spin -= self.vx * dt / self.r
        f = math.exp(-1.5 * dt)
        self.vx *= f
        self.vy *= f
        if math.hypot(self.vx, self.vy) < 3.0:
            self.vx = 0.0
            self.vy = 0.0

        r = self.r
        if self.x < r:
            self.x = r
            self.vx = abs(self.vx) * 0.7
        elif self.x > screen_w - r:
            self.x = screen_w - r
            self.vx = -abs(self.vx) * 0.7
        if self.y < r:
            self.y = r
            self.vy = abs(self.vy) * 0.7
        elif self.y > screen_h - r:
            self.y = screen_h - r
            self.vy = -abs(self.vy) * 0.7

    def draw(self, painter: QPainter, screen_h: float) -> None:
        if not self.present:
            return
        cx = self.x
        cy = screen_h - self.y
        r = 16.0
        gold = qcolor_hex("E5B437")
        dark = qcolor_hex("B98A1E")

        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.translate(cx - 32.0, cy - 32.0)

        # Shadow
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 36))
        painter.drawEllipse(QRectF(20.0, 42.0, 34.0, 11.0))

        # Trailing yarn thread
        tail = QPainterPath(QPointF(38.0, 46.0))
        tail.cubicTo(QPointF(48.0, 56.0), QPointF(52.0, 42.0), QPointF(61.0, 49.0))
        painter.setPen(QPen(QColor(255, 255, 255), 4.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(tail)

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(255, 255, 255))
        painter.drawEllipse(QRectF(32.0 - r - 1.8, 32.0 - r - 1.8, 2.0 * r + 3.6, 2.0 * r + 3.6))

        painter.setPen(QPen(gold, 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(tail)

        # Yarn sphere + wrapped threads
        painter.translate(32.0, 32.0)
        painter.rotate(math.degrees(-self.spin))
        clip = QPainterPath()
        clip.addEllipse(QRectF(-r, -r, 2.0 * r, 2.0 * r))
        painter.setClipPath(clip)
        painter.fillPath(clip, gold)
        painter.setPen(QPen(dark, 1.1, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for ang, cnt in ((0.5, 5), (-1.0, 4), (2.2, 4)):
            painter.save()
            painter.rotate(math.degrees(ang))
            for i in range(cnt):
                y = 3.0 + i * 3.2
                q = QPainterPath(QPointF(-r, y - 5.0))
                q.quadTo(QPointF(0.0, y + 7.0), QPointF(r * 0.7, y - 3.0))
                painter.drawPath(q)
            painter.restore()
        painter.restore()


class OverlayWindow(QWidget):
    """Full-screen transparent click-through overlay hosting the animated character."""

    def __init__(self, model: Model) -> None:
        super().__init__(None)
        self.model = model
        self.follower = Follower()
        self.powers = Powers()
        self.yarn = YarnBall()
        self.tracker = PointerTracker()

        self._running = False
        self._last_t = 0.0
        self._last_mouse = MouseSample()
        self._char_img: Optional[QImage] = None
        self._char_rect = QRectF()
        self._spark_img: Optional[QImage] = None
        self._layer_shell_ok = False

        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowTransparentForInput
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setWindowTitle("Cat Cursor Overlay")

        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.timeout.connect(self._tick)

    @property
    def running(self) -> bool:
        return self._running

    def _screen_geom(self) -> tuple[float, float, float, float]:
        scr = QGuiApplication.primaryScreen()
        if scr is None:
            return (0.0, 0.0, 1920.0, 1080.0)
        g = scr.geometry()
        return (float(g.x()), float(g.y()), float(g.width()), float(g.height()))

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        sx, sy, sw, sh = self._screen_geom()
        self.setGeometry(int(sx), int(sy), int(sw), int(sh))

        # Attach per-window LayerShell surface on Wayland before first show
        self.winId()
        if is_wayland():
            self._layer_shell_ok = LayerShellHelper.configure_overlay(self.windowHandle())
            # Empty input mask guarantees Wayland compositors pass all clicks through
            self.setMask(QRegion())

        self.tracker.start(sh)
        m = self.tracker.sample(sx, sy, sw, sh)
        self.follower.jump(V2(m.p.x + 60.0, m.p.y + 30.0))
        self._last_t = time.monotonic()

        self.show()
        self._timer.start(16)

    def stop(self) -> None:
        if not self._running:
            return
        self._running = False
        self._timer.stop()
        self.tracker.stop()
        self.powers.clear()
        self.yarn.remove()
        self.hide()

    def toggle_yarn(self) -> None:
        if self.yarn.present:
            self.yarn.remove()
        else:
            self.yarn.toss(self._last_mouse.p)

    def _tick(self) -> None:
        if not self._running:
            return
        now = time.monotonic()
        dt = max(0.001, min(0.05, now - self._last_t))
        self._last_t = now

        sx, sy, sw, sh = self._screen_geom()
        if self.width() != int(sw) or self.height() != int(sh):
            self.setGeometry(int(sx), int(sy), int(sw), int(sh))

        m = self.tracker.sample(sx, sy, sw, sh)
        self._last_mouse = m

        if self.tracker.can_hide_cursor:
            self.tracker.set_cursor_mode(self.model.set.hide_pointer, self.model.set.show_dot)

        k = self.model.set.size / 100.0
        self.follower.size = k
        self.follower.allow_sleep = self.model.set.naps
        was_x, was_y = self.follower.pos.x, self.follower.pos.y
        self.follower.step(dt, m)
        if self.follower.cue is not None:
            self.model.sound(self.follower.cue)

        s = self.model.current
        a = self.follower.anim
        q = k * self.follower.shrink

        # Step superhero powers
        paw_world = V2(
            self.follower.pos.x + math.cos(a.heading) * 33.0 * q,
            self.follower.pos.y + math.sin(a.heading) * 33.0 * 0.42 * q,
        )
        self.powers.step(
            dt,
            Power.NONE if s.animal is Animal.PICTURE else s.power,
            s, self.follower.pos, q, a.act, self.follower.cue, paw_world,
        )

        # Render character buffer at HiDPI-crisp resolution
        dpr = max(1.0, self.devicePixelRatioF())
        cw = max(8, int(round(CANVAS_W * q * dpr)))
        ch = max(8, int(round(CANVAS_H * q * dpr)))
        if s.animal is Animal.PICTURE:
            img = QImage(cw, ch, QImage.Format.Format_ARGB32_Premultiplied)
            img.fill(Qt.GlobalColor.transparent)
            p = QPainter(img)
            Sticker.draw_live(p, a, s, q * dpr, h_px=float(ch))
            p.end()
        else:
            rf = build_rig(
                a.pose, s,
                heading=a.heading + a.spin,
                eyes=a.eyes,
                spinner=frac(a.time) if a.act is Act.LOADING else -1.0,
                time=a.time,
                wind=a.wind,
            )
            img = Renderer.shared().render_character(rf, cw, ch, q * dpr)
            p = QPainter(img)
            draw_effects(p, a, rf, s, q * dpr, canvas_h_px=float(ch), bones=False)
            p.end()
        img.setDevicePixelRatio(dpr)
        self._char_img = img

        disp_w = CANVAS_W * q
        disp_h = CANVAS_H * q
        ox = self.follower.pos.x - ORIGIN_X * q
        oy_up = self.follower.pos.y - ORIGIN_Y * q
        oy_down = sh - oy_up - disp_h
        self._char_rect = QRectF(ox, oy_down, disp_w, disp_h)

        # Render superhero power sparks if active
        if not self.powers.empty:
            sparks = self.powers.sparks(s, q)
            # Render at half scale for smooth 60fps glow on full screen
            sp_scale = 0.5
            sp_w = max(1, int(round(sw * sp_scale)))
            sp_h = max(1, int(round(sh * sp_scale)))
            self._spark_img = Renderer.shared().render_sparks(sparks, 0.0, 0.0, sw, sh, sp_w, sp_h)
        else:
            self._spark_img = None

        self.yarn.step(dt, m.p, m.left, sw, sh)
        self.update()

        # Adaptive frame pacing to keep idle CPU low
        quiet = (
            self.follower.idle > 1.5
            and math.hypot(self.follower.pos.x - was_x, self.follower.pos.y - was_y) < 0.05
            and not self.yarn.moving
            and self.powers.empty
        )
        want_ms = 66 if (a.act is Act.SLEEP and self.follower.idle > 45.0) else (33 if quiet else 16)
        if self._timer.interval() != want_ms:
            self._timer.setInterval(want_ms)

    def paintEvent(self, event) -> None:
        if not self._running:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.setOpacity(self.model.set.opacity)

        if self._spark_img is not None:
            painter.drawImage(QRectF(0.0, 0.0, float(self.width()), float(self.height())), self._spark_img)

        if self.yarn.present:
            self.yarn.draw(painter, float(self.height()))

        if self._char_img is not None:
            painter.drawImage(self._char_rect.topLeft(), self._char_img)

        if self.model.set.show_dot and self.tracker.uses_software_dot and self.model.set.hide_pointer:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            dx = self._last_mouse.p.x
            dy = float(self.height()) - self._last_mouse.p.y
            painter.setPen(QPen(QColor(255, 255, 255), 1.5))
            painter.setBrush(QColor(64, 64, 64, 240))
            painter.drawEllipse(QPointF(dx, dy), 4.5, 4.5)

        painter.end()
