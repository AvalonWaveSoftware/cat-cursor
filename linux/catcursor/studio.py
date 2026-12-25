"""Customize Studio window — live 3D preview, all 16 reactions, full style & cursor editor, gallery."""

from __future__ import annotations

import math
import time
from typing import Callable, Optional

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QColorDialog,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .effects import draw_effects, qcolor_hex
from .maths import V2, frac, wrap_angle
from .model import Model
from .pose import ACT_LIST, Act, Animator
from .powers import Powers
from .renderer import Renderer
from .rig import CANVAS_H, CANVAS_W, build_rig
from .still import Sticker, Still, Thumbs
from .style import (
    ACCESSORY_LIST,
    ANIMAL_LIST,
    BUILTINS,
    PATTERN_LIST,
    POWER_LIST,
    Accessory,
    Animal,
    Pattern,
    Power,
    Style,
)

GOLD = "#E5B437"
PAGE = "#E8E8E8"
CARD = "#F5F5F3"

STUDIO_QSS = f"""
QMainWindow, QWidget#StudioRoot {{
    background-color: {PAGE};
    color: #181818;
    font-family: "Noto Sans", "DejaVu Sans", sans-serif;
    font-size: 12.5px;
}}
QFrame#PanelCard {{
    background-color: {CARD};
    border-radius: 14px;
}}
QPushButton.pill {{
    background-color: {CARD};
    color: #111111;
    border: none;
    border-radius: 14px;
    padding: 5px 12px;
    min-height: 18px;
    font-size: 12px;
    font-weight: 500;
}}
QPushButton.pill:hover {{
    background-color: #DCDCD8;
}}
QPushButton.pill:checked, QPushButton.pill[active="true"] {{
    background-color: {GOLD};
    font-weight: 600;
}}
QPushButton.pill:disabled {{
    color: #888888;
}}
QPushButton.tabBtn {{
    background-color: #DADAD6;
    color: #222222;
    border: none;
    border-radius: 8px;
    padding: 5px 12px;
    font-weight: 600;
}}
QPushButton.tabBtn:checked {{
    background-color: {CARD};
    color: #111111;
}}
QPushButton.galleryCard {{
    background-color: {CARD};
    border: 2px solid transparent;
    border-radius: 12px;
    padding: 4px;
    outline: none;
}}
QPushButton.galleryCard[selected="true"] {{
    background-color: rgba(229, 180, 55, 115);
    border: 2px solid {GOLD};
}}
QPushButton:focus {{
    outline: none;
}}
QLineEdit, QComboBox {{
    background-color: #FFFFFF;
    color: #111111;
    border: 1px solid #D0D0CC;
    border-radius: 6px;
    padding: 4px 7px;
}}
QScrollArea {{
    border: none;
    background: transparent;
}}
QSlider::groove:horizontal {{
    height: 4px;
    background: #D0D0CC;
    border-radius: 2px;
}}
QSlider::handle:horizontal {{
    background: {GOLD};
    border: 1px solid #B98A1E;
    width: 14px;
    height: 14px;
    margin: -5px 0;
    border-radius: 7px;
}}
QSlider::sub-page:horizontal {{
    background: {GOLD};
    border-radius: 2px;
}}
"""


class StageWidget(QWidget):
    """Interactive 3D character preview stage with drag-to-rotate and live superhero powers."""

    def __init__(self, model: Model, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.model = model
        self.anim = Animator()
        self.act = Act.IDLE
        self.bones = False
        self._cue: Optional[Act] = None
        self.powers = Powers()
        self._last_t = time.monotonic()
        self._drag_x: Optional[float] = None

        self.setMinimumSize(380, 310)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(326)
        self.setCursor(Qt.CursorShape.OpenHandCursor)

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(16)

    def play(self, a: Act) -> None:
        self.act = a
        self._cue = a
        self.anim.play(a, restart=True)

    def mousePressEvent(self, e) -> None:
        if e.button() == Qt.MouseButton.LeftButton:
            self._drag_x = e.position().x()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, e) -> None:
        if self._drag_x is not None:
            dx = e.position().x() - self._drag_x
            self._drag_x = e.position().x()
            self.anim.heading = wrap_angle(self.anim.heading + dx * 0.014)

    def mouseReleaseEvent(self, e) -> None:
        self._drag_x = None
        self.setCursor(Qt.CursorShape.OpenHandCursor)

    def _tick(self) -> None:
        if not self.isVisible():
            return
        now = time.monotonic()
        dt = max(0.001, min(0.05, now - self._last_t))
        self._last_t = now

        self.anim.gait = 2.7 if self.act is Act.RUN else 1.5
        if self.anim.finished:
            self.anim.play(self.act, restart=True)
        self.anim.step(dt)

        s = self.model.current
        stage_w = 436.0
        k = stage_w / CANVAS_W
        h = self.anim.heading
        v = 420.0 if self.anim.act is Act.RUN else 0.0
        feet = V2(120.0 * k, 58.0 * k)
        paw = V2(feet.x + math.cos(h) * 33.0 * k, feet.y + math.sin(h) * 14.0 * k)
        drift = V2(-math.cos(h) * v * k, -math.sin(h) * v * 0.42 * k)
        self.powers.step(
            dt,
            Power.NONE if s.animal is Animal.PICTURE else s.power,
            s, feet, k, self.anim.act, self._cue, paw, drift=drift,
        )
        self._cue = None
        self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        w, h = float(self.width()), float(self.height())
        # Ground plinth oval
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 14))
        p.drawEllipse(QRectF(w * 0.5 - 150.0, h * 0.5 + 11.0, 300.0, 126.0))

        # Character frame centered at (w/2, h/2 - 20)
        stage_w, stage_h = 436.0, 400.0
        ox = (w - stage_w) * 0.5
        oy = (h - stage_h) * 0.5 - 20.0
        s = self.model.current
        k = stage_w / CANVAS_W

        if not self.powers.empty:
            sp = self.powers.sparks(s, k)
            sp_img = Renderer.shared().render_sparks(sp, 0.0, 0.0, stage_w, stage_h, int(stage_w), int(stage_h))
            p.drawImage(QPointF(ox, oy), sp_img)

        # Render at 1x logical pixels (436x400) for crisp 60fps preview
        iw, ih = int(stage_w), int(stage_h)
        if s.animal is Animal.PICTURE:
            img = QImage(iw, ih, QImage.Format.Format_ARGB32_Premultiplied)
            img.fill(Qt.GlobalColor.transparent)
            ip = QPainter(img)
            Sticker.draw_live(ip, self.anim, s, k, h_px=float(ih))
            ip.end()
        else:
            rf = build_rig(
                self.anim.pose, s,
                heading=self.anim.heading + self.anim.spin,
                eyes=self.anim.eyes,
                spinner=frac(self.anim.time) if self.anim.act is Act.LOADING else -1.0,
                time=self.anim.time,
                wind=self.anim.wind,
            )
            img = Renderer.shared().render_character(rf, iw, ih, k)
            ip = QPainter(img)
            draw_effects(ip, self.anim, rf, s, k, canvas_h_px=float(ih), bones=self.bones)
            ip.end()

        p.drawImage(QPointF(ox, oy), img)
        p.end()


class ColorSwatchButton(QPushButton):
    def __init__(self, hex_col: str, on_pick: Callable[[str], None], parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._hex = hex_col
        self._on_pick = on_pick
        self.setFixedSize(44, 22)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clicked.connect(self._pick)
        self.set_hex(hex_col)

    def set_hex(self, hex_col: str) -> None:
        self._hex = hex_col.lstrip("#").upper()
        self.setStyleSheet(
            f"background-color: #{self._hex}; border: 1.5px solid #BDBDB8; border-radius: 6px;"
        )

    def _pick(self) -> None:
        col = QColorDialog.getColor(qcolor_hex(self._hex), self, "Pick colour")
        if col.isValid():
            h = f"{col.red():02X}{col.green():02X}{col.blue():02X}"
            self.set_hex(h)
            self._on_pick(h)


class StudioWindow(QMainWindow):
    def __init__(self, model: Model, backend_label: str = "Linux", can_hide_cursor: bool = False, initial_tab: int = 0) -> None:
        super().__init__()
        self.model = model
        self._backend_label = backend_label
        self._can_hide_cursor = can_hide_cursor
        self._rebuilding = False

        self.setWindowTitle("Cat Cursor")
        self.resize(940, 730)
        self.setMinimumSize(860, 690)
        self.setStyleSheet(STUDIO_QSS)

        root = QWidget()
        root.setObjectName("StudioRoot")
        self.setCentralWidget(root)
        main_v = QVBoxLayout(root)
        main_v.setContentsMargins(20, 14, 20, 14)
        main_v.setSpacing(10)

        # Header
        hdr = QHBoxLayout()
        hdr.setSpacing(10)
        self._header_icon = QLabel()
        self._header_icon.setFixedSize(32, 32)
        title = QLabel("Cat Cursor")
        title.setStyleSheet("font-size: 17px; font-weight: 700;")
        hdr.addWidget(self._header_icon)
        hdr.addWidget(title)
        hdr.addStretch(1)
        self._power_btn = QPushButton()
        self._power_btn.setCheckable(True)
        self._power_btn.setProperty("class", "pill")
        self._power_btn.clicked.connect(self._on_power_toggle)
        hdr.addWidget(self._power_btn)
        main_v.addLayout(hdr)

        # Center split: Stage + Actions on left, Style/Cursor editor on right
        mid = QHBoxLayout()
        mid.setSpacing(18)

        left = QVBoxLayout()
        left.setSpacing(10)
        self.stage = StageWidget(model)
        left.addWidget(self.stage)

        stage_bar = QHBoxLayout()
        stage_bar.addStretch(1)
        drag_lbl = QLabel("Drag to turn")
        drag_lbl.setStyleSheet("color: #666666; font-size: 11px;")
        stage_bar.addWidget(drag_lbl)
        self._bones_btn = QPushButton("Show bones")
        self._bones_btn.setCheckable(True)
        self._bones_btn.setProperty("class", "pill")
        self._bones_btn.clicked.connect(self._toggle_bones)
        stage_bar.addWidget(self._bones_btn)
        left.addLayout(stage_bar)

        # Reaction buttons grid (4 columns x 4 rows)
        acts_grid = QGridLayout()
        acts_grid.setSpacing(6)
        self._act_buttons: dict[Act, QPushButton] = {}
        for i, act in enumerate(ACT_LIST):
            b = QPushButton(act.label)
            b.setCheckable(True)
            b.setProperty("class", "pill")
            b.clicked.connect(lambda checked, a=act: self._play_act(a))
            self._act_buttons[act] = b
            acts_grid.addWidget(b, i // 4, i % 4)
        self._act_buttons[Act.IDLE].setChecked(True)
        left.addLayout(acts_grid)
        left.addStretch(1)
        mid.addLayout(left, 1)

        # Right panel (310px)
        right = QVBoxLayout()
        right.setSpacing(10)

        tab_row = QHBoxLayout()
        tab_row.setSpacing(6)
        self._tab_style = QPushButton("Style")
        self._tab_cursor = QPushButton("Cursor")
        for b in (self._tab_style, self._tab_cursor):
            b.setCheckable(True)
            b.setProperty("class", "tabBtn")
        tab_group = QButtonGroup(self)
        tab_group.setExclusive(True)
        tab_group.addButton(self._tab_style, 0)
        tab_group.addButton(self._tab_cursor, 1)
        tab_row.addWidget(self._tab_style)
        tab_row.addWidget(self._tab_cursor)
        right.addLayout(tab_row)

        card = QFrame()
        card.setObjectName("PanelCard")
        card.setFixedWidth(310)
        card_v = QVBoxLayout(card)
        card_v.setContentsMargins(0, 0, 0, 0)

        self._stack = QStackedWidget()
        self._style_scroll = QScrollArea()
        self._style_scroll.setWidgetResizable(True)
        self._style_container = QWidget()
        self._style_scroll.setWidget(self._style_container)

        self._cursor_scroll = QScrollArea()
        self._cursor_scroll.setWidgetResizable(True)
        self._cursor_container = QWidget()
        self._cursor_scroll.setWidget(self._cursor_container)

        self._stack.addWidget(self._style_scroll)
        self._stack.addWidget(self._cursor_scroll)
        card_v.addWidget(self._stack)
        right.addWidget(card, 1)

        self._tab_style.clicked.connect(lambda: self._stack.setCurrentIndex(0))
        self._tab_cursor.clicked.connect(lambda: self._stack.setCurrentIndex(1))
        if initial_tab == 1:
            self._tab_cursor.setChecked(True)
            self._stack.setCurrentIndex(1)
        else:
            self._tab_style.setChecked(True)
            self._stack.setCurrentIndex(0)

        mid.addLayout(right)
        main_v.addLayout(mid, 1)

        # Bottom Styles Gallery
        gal_hdr = QHBoxLayout()
        gal_lbl = QLabel("Styles")
        gal_lbl.setStyleSheet("font-size: 13px; font-weight: 700;")
        gal_hdr.addWidget(gal_lbl)
        gal_hdr.addStretch(1)

        self._btn_delete = QPushButton("Delete")
        self._btn_delete.setProperty("class", "pill")
        self._btn_delete.clicked.connect(self._ask_delete)
        gal_hdr.addWidget(self._btn_delete)

        btn_copy = QPushButton("Copy this style")
        btn_copy.setProperty("class", "pill")
        btn_copy.clicked.connect(self.model.duplicate)
        gal_hdr.addWidget(btn_copy)

        btn_surprise = QPushButton("Surprise me")
        btn_surprise.setProperty("class", "pill")
        btn_surprise.clicked.connect(lambda: self.model.add(Style.random_style()))
        gal_hdr.addWidget(btn_surprise)
        main_v.addLayout(gal_hdr)

        self._gal_scroll = QScrollArea()
        self._gal_scroll.setWidgetResizable(True)
        self._gal_scroll.setFixedHeight(124)
        self._gal_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._gal_inner = QWidget()
        self._gal_layout = QHBoxLayout(self._gal_inner)
        self._gal_layout.setContentsMargins(0, 4, 0, 8)
        self._gal_layout.setSpacing(8)
        self._gal_scroll.setWidget(self._gal_inner)
        main_v.addWidget(self._gal_scroll)

        self._build_cursor_tab()
        self.model.changed.connect(self._refresh_all)
        self.model.settings_changed.connect(self._sync_header_and_cursor)
        self._refresh_all()

    def _on_power_toggle(self) -> None:
        self.model.toggle(self._power_btn.isChecked())

    def _toggle_bones(self) -> None:
        self.stage.bones = self._bones_btn.isChecked()

    def _play_act(self, a: Act) -> None:
        for act, btn in self._act_buttons.items():
            btn.setChecked(act is a)
        self.stage.play(a)
        self.model.sound(a)

    def _ask_delete(self) -> None:
        s = self.model.current
        if s.is_builtin:
            return
        res = QMessageBox.question(
            self,
            "Delete style",
            f'Delete “{s.name}”? You cannot get it back.',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
        )
        if res == QMessageBox.StandardButton.Yes:
            self.model.remove(s)

    def _sync_header_and_cursor(self) -> None:
        on = self.model.set.enabled
        self._power_btn.setChecked(on)
        self._power_btn.setText("On" if on else "Off")
        self._power_btn.setProperty("active", on)
        self._power_btn.style().unpolish(self._power_btn)
        self._power_btn.style().polish(self._power_btn)

        if hasattr(self, "_chk_sounds"):
            self._chk_sounds.blockSignals(True)
            self._chk_sounds.setChecked(self.model.set.sounds)
            self._chk_sounds.blockSignals(False)
            self._sld_vol.setEnabled(self.model.set.sounds)

    def _refresh_all(self) -> None:
        s = self.model.current
        head_img = Still.head(s, 64)
        self._header_icon.setPixmap(QPixmap.fromImage(head_img).scaled(32, 32, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        self.setWindowIcon(QIcon(QPixmap.fromImage(Still.app_icon(s, 128))))

        self._bones_btn.setEnabled(s.animal is not Animal.PICTURE)
        if s.animal is Animal.PICTURE:
            self.stage.bones = False
            self._bones_btn.setChecked(False)
        self._btn_delete.setVisible(not s.is_builtin)

        self._sync_header_and_cursor()
        self._rebuild_style_tab()
        self._rebuild_gallery()

    def _rebuild_style_tab(self) -> None:
        self._rebuilding = True
        s = self.model.current
        pic = s.animal is Animal.PICTURE

        old = self._style_scroll.takeWidget()
        if old is not None:
            old.deleteLater()

        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(14, 14, 14, 14)
        v.setSpacing(8)

        def section(txt: str) -> None:
            lbl = QLabel(txt)
            lbl.setStyleSheet("font-size: 12px; font-weight: 700; margin-top: 6px;")
            v.addWidget(lbl)

        def add_row(label: str, widget: QWidget) -> None:
            h = QHBoxLayout()
            lbl = QLabel(label)
            lbl.setFixedWidth(96)
            h.addWidget(lbl)
            h.addWidget(widget, 1)
            v.addLayout(h)

        def add_color(label: str, attr: str) -> None:
            h = QHBoxLayout()
            h.addWidget(QLabel(label))
            h.addStretch(1)
            sw = ColorSwatchButton(getattr(s, attr), lambda hx, a=attr: self.model.edit(lambda st: setattr(st, a, hx)))
            h.addWidget(sw)
            v.addLayout(h)

        def add_slider(label: str, attr: str, lo: float, hi: float) -> None:
            sl = QSlider(Qt.Orientation.Horizontal)
            sl.setRange(0, 100)
            val = getattr(s, attr)
            sl.setValue(int(round((val - lo) / (hi - lo) * 100)))
            sl.valueChanged.connect(
                lambda iv, a=attr, l=lo, h_=hi: self.model.edit(lambda st: setattr(st, a, l + (h_ - l) * iv / 100.0))
            )
            add_row(label, sl)

        # Name
        name_ed = QLineEdit(s.name)
        name_ed.editingFinished.connect(lambda: self.model.edit(lambda st: setattr(st, "name", name_ed.text().strip() or st.name)))
        add_row("Name", name_ed)
        if s.is_builtin:
            note = QLabel("Change anything to start your own copy.")
            note.setStyleSheet("color: #666666; font-size: 11px;")
            v.addWidget(note)

        # Character
        char_cb = QComboBox()
        for a in ANIMAL_LIST:
            char_cb.addItem(a.label, a)
        char_cb.setCurrentIndex(ANIMAL_LIST.index(s.animal))

        def _on_animal(idx: int) -> None:
            new_a = ANIMAL_LIST[idx]
            def _apply(st: Style) -> None:
                old_a = st.animal
                if st.word == old_a.word:
                    st.word = new_a.word
                st.animal = new_a
                if new_a is Animal.FOX:
                    st.fluff = 2.4
                elif old_a is Animal.FOX:
                    st.fluff = 1.0
            self.model.edit(_apply)

        char_cb.currentIndexChanged.connect(_on_animal)
        add_row("Character", char_cb)

        if pic:
            emoji_ed = QLineEdit(s.emoji)
            emoji_ed.setMaxLength(4)
            emoji_ed.editingFinished.connect(
                lambda: self.model.edit(lambda st: (setattr(st, "emoji", emoji_ed.text().strip() or "🐸"), setattr(st, "image_file", None)))
            )
            add_row("Emoji", emoji_ed)
            pic_btn = QPushButton("Use my own picture…")
            pic_btn.setProperty("class", "pill")
            pic_btn.clicked.connect(self._pick_picture)
            v.addWidget(pic_btn)
        else:
            section("Coat")
            pat_cb = QComboBox()
            for pt in PATTERN_LIST:
                pat_cb.addItem(pt.label, pt)
            pat_cb.setCurrentIndex(PATTERN_LIST.index(s.pattern))
            pat_cb.currentIndexChanged.connect(lambda idx: self.model.edit(lambda st: setattr(st, "pattern", PATTERN_LIST[idx])))
            add_row("Pattern", pat_cb)

            add_color("Main colour", "fur")
            if s.pattern is not Pattern.SOLID or s.animal is Animal.BEAR:
                add_color("Second colour", "fur2")
            add_color("Inside of ears", "inner")

            section("Face")
            add_color("Eyes", "eye")
            add_color("Pupils", "pupil")
            add_slider("Eye size", "eye_size", 0.6, 1.4)
            add_slider("Pupil size", "pupil_size", 0.3, 0.95)
            if s.animal in (Animal.CAT, Animal.BUNNY, Animal.BEAR):
                nose_chk = QCheckBox("Nose")
                nose_chk.setChecked(s.nose)
                nose_chk.toggled.connect(lambda on: self.model.edit(lambda st: setattr(st, "nose", on)))
                v.addWidget(nose_chk)

            section("Shape")
            add_slider("Body", "chub", 0.8, 1.35)
            add_slider("Head", "head", 0.8, 1.25)
            add_slider("Ears", "ears", 0.5, 1.5)
            add_slider("Tail", "tail", 0.4, 1.3)
            if s.animal not in (Animal.BUNNY, Animal.BEAR):
                add_slider("Tail fluff", "fluff", 0.8, 3.0)

            section("Extras")
            acc_cb = QComboBox()
            for ac in ACCESSORY_LIST:
                acc_cb.addItem(ac.label, ac)
            acc_cb.setCurrentIndex(ACCESSORY_LIST.index(s.accessory))
            acc_cb.currentIndexChanged.connect(lambda idx: self.model.edit(lambda st: setattr(st, "accessory", ACCESSORY_LIST[idx])))
            add_row("Wearing", acc_cb)

            if s.accessory is not Accessory.NONE or s.pattern.value >= 6:
                add_color("Its colour", "accessory_color")

            pow_cb = QComboBox()
            for pw in POWER_LIST:
                pow_cb.addItem(pw.label, pw)
            pow_cb.setCurrentIndex(POWER_LIST.index(s.power))
            pow_cb.currentIndexChanged.connect(lambda idx: self.model.edit(lambda st: setattr(st, "power", POWER_LIST[idx])))
            add_row("Power", pow_cb)

        section("Sticker")
        add_color("Edge colour", "outline")
        add_slider("Edge width", "outline_width", 0.0, 2.0)

        word_ed = QLineEdit(s.word)
        word_ed.setMaxLength(10)
        word_ed.editingFinished.connect(lambda: self.model.edit(lambda st: setattr(st, "word", word_ed.text()[:10])))
        add_row("Says", word_ed)
        add_color("Hearts and stars" if s.power is Power.NONE else "Power colour", "accent")

        v.addStretch(1)
        self._style_scroll.setWidget(w)
        self._rebuilding = False

    def _pick_picture(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Pick a picture (PNG with transparent background looks best)",
            "",
            "Pictures (*.png *.jpg *.jpeg *.gif *.webp *.bmp)",
        )
        if path:
            self.model.use_picture(path)

    def _build_cursor_tab(self) -> None:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(14, 14, 14, 14)
        v.setSpacing(10)

        def add_slider(label: str, init_val: float, lo: float, hi: float, on_val: Callable[[float], None]) -> QSlider:
            h = QHBoxLayout()
            lbl = QLabel(label)
            lbl.setFixedWidth(68)
            sl = QSlider(Qt.Orientation.Horizontal)
            sl.setRange(0, 100)
            sl.setValue(int(round((init_val - lo) / (hi - lo) * 100)))
            sl.valueChanged.connect(lambda iv: on_val(lo + (hi - lo) * iv / 100.0))
            h.addWidget(lbl)
            h.addWidget(sl, 1)
            v.addLayout(h)
            return sl

        add_slider("Size", self.model.set.size, 36.0, 150.0, lambda x: self.model.update_setting("size", x))
        add_slider("Opacity", self.model.set.opacity, 0.3, 1.0, lambda x: self.model.update_setting("opacity", x))

        def sep() -> None:
            line = QFrame()
            line.setFrameShape(QFrame.Shape.HLine)
            line.setStyleSheet("color: #DCDCD8;")
            v.addWidget(line)

        sep()
        chk_hide = QCheckBox("Hide the normal arrow")
        chk_hide.setChecked(self.model.set.hide_pointer)
        chk_hide.setEnabled(self._can_hide_cursor)
        v.addWidget(chk_hide)

        chk_dot = QCheckBox("Show a dot where you click")
        chk_dot.setChecked(self.model.set.show_dot)
        chk_dot.setEnabled(self._can_hide_cursor and self.model.set.hide_pointer)
        chk_dot.toggled.connect(lambda on: self.model.update_setting("show_dot", on))
        v.addWidget(chk_dot)

        def _toggle_hide(on: bool) -> None:
            self.model.update_setting("hide_pointer", on)
            chk_dot.setEnabled(self._can_hide_cursor and on)

        chk_hide.toggled.connect(_toggle_hide)

        chk_naps = QCheckBox("Nap when I'm away")
        chk_naps.setChecked(self.model.set.naps)
        chk_naps.toggled.connect(lambda on: self.model.update_setting("naps", on))
        v.addWidget(chk_naps)

        sep()
        self._chk_sounds = QCheckBox("Sound effects")
        self._chk_sounds.setChecked(self.model.set.sounds)

        def _toggle_snd(on: bool) -> None:
            self.model.update_setting("sounds", on)
            self._sld_vol.setEnabled(on)
            if on:
                self.model.sound(Act.MEOW)

        self._chk_sounds.toggled.connect(_toggle_snd)
        v.addWidget(self._chk_sounds)

        self._sld_vol = add_slider(
            "Volume", self.model.set.sound_volume, 0.05, 1.0,
            lambda x: self.model.update_setting("sound_volume", x),
        )
        self._sld_vol.sliderReleased.connect(lambda: self.model.sound(Act.MEOW))
        self._sld_vol.setEnabled(self.model.set.sounds)

        sep()
        chk_login = QCheckBox("Open when I log in")
        chk_login.setChecked(self.model.at_login)
        chk_login.toggled.connect(lambda on: setattr(self.model, "at_login", on))
        v.addWidget(chk_login)

        sep()
        hdr = QLabel("What it reacts to")
        hdr.setStyleSheet("font-weight: 700;")
        v.addWidget(hdr)

        guide = QLabel(
            "Click: taps with a paw\n"
            "Right click: taps with the other paw\n"
            "Drag: pulls with both paws\n"
            "Scroll: rolls up\n"
            "Volume keys: talks\n"
            "Gentle shake: purrs\n"
            "Hard shake: gets dizzy\n"
            "An app opening: waits with you\n"
            "Left alone: sits, then sleeps"
        )
        guide.setStyleSheet("color: #555555; font-size: 11.5px;")
        guide.setWordWrap(True)
        v.addWidget(guide)

        backend = QLabel(f"Linux session: {self._backend_label}")
        backend.setStyleSheet("color: #666666; font-size: 11px; margin-top: 4px;")
        backend.setWordWrap(True)
        v.addWidget(backend)

        v.addStretch(1)
        self._cursor_scroll.setWidget(w)

    def _rebuild_gallery(self) -> None:
        while self._gal_layout.count():
            item = self._gal_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        ordered = list(reversed(self.model.custom)) + list(BUILTINS)
        sel_id = self.model.current.id
        selected_btn: Optional[QPushButton] = None
        for s in ordered:
            btn = QPushButton()
            btn.setProperty("class", "galleryCard")
            is_sel = s.id == sel_id
            btn.setProperty("selected", "true" if is_sel else "false")
            btn.setFixedSize(88, 102)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)

            bv = QVBoxLayout(btn)
            bv.setContentsMargins(4, 4, 4, 4)
            bv.setSpacing(2)

            pic = QLabel()
            pic.setAlignment(Qt.AlignmentFlag.AlignCenter)
            pic.setPixmap(Thumbs.pixmap(s).scaled(72, 72, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
            bv.addWidget(pic)

            lbl = QLabel(s.name)
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl.setStyleSheet(f"font-size: 11px; font-weight: {'700' if is_sel else '400'}; background: transparent;")
            bv.addWidget(lbl)

            btn.clicked.connect(lambda checked=False, sid=s.id: self.model.select(sid))
            self._gal_layout.addWidget(btn)
            if is_sel:
                selected_btn = btn
        self._gal_layout.addStretch(1)
        if selected_btn is not None:
            QTimer.singleShot(0, lambda b=selected_btn: self._gal_scroll.ensureWidgetVisible(b, 40, 0))
