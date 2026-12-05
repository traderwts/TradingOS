# -*- coding: utf-8 -*-
"""桌宠：aboutme-pets 精灵帧。

- walk/：仅侧身跑姿；约每 30 秒走一次才位移
- acts/：原地小动作（哈欠/伸懒腰/玩魔方…），呆着时轮换
- wave/：悬停 / 点击挥手
"""

from __future__ import annotations

import math
import random
import time
from pathlib import Path

from PyQt5.QtCore import Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QCursor, QPainter, QPixmap, QTransform
from PyQt5.QtWidgets import QWidget

from trading_os.paths import ROOT

MASCOT_ROOT = ROOT / "assets" / "mascots"

# 走路间隔（秒）
WALK_EVERY_SEC = (28.0, 36.0)


def _load_seq(folder: Path) -> list[QPixmap]:
    if not folder.is_dir():
        return []
    frames: list[QPixmap] = []
    for p in sorted(folder.glob("*.png")):
        pix = QPixmap(str(p))
        if not pix.isNull():
            frames.append(pix)
    return frames


def _load_acts(folder: Path) -> dict[str, list[QPixmap]]:
    root = folder / "acts"
    out: dict[str, list[QPixmap]] = {}
    if not root.is_dir():
        return out
    for sub in sorted(root.iterdir()):
        if not sub.is_dir():
            continue
        frames = _load_seq(sub)
        if frames:
            out[sub.name] = frames
    return out


class MascotSprite(QWidget):
    """全窗桌宠：在主窗口屏幕上随机跑动，少走动，多原地表演。"""

    activated = pyqtSignal(str)
    hide_all_requested = pyqtSignal()  # 右键：隐藏全部桌宠

    def __init__(
        self,
        name: str,
        folder: Path,
        *,
        module_id: str,
        parent: QWidget | None = None,
        display_h: int = 100,
        default_facing: int = -1,  # 素材多为朝左
    ):
        super().__init__(parent)
        self.name = name
        self.module_id = module_id
        self._default_facing = 1 if default_facing >= 0 else -1
        self.setCursor(QCursor(Qt.PointingHandCursor))
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        # 不用 setToolTip：tooltip 弹出/收起会假 leave/enter，叠在 resize 上就会闪屏

        self._walk = _load_seq(folder / "walk")
        self._wave = _load_seq(folder / "wave")
        self._acts = _load_acts(folder)
        # 旧 idle/ 兜底
        legacy_idle = _load_seq(folder / "idle")
        if legacy_idle and "breathe" not in self._acts:
            self._acts["breathe"] = legacy_idle
        if not self._walk and legacy_idle:
            self._walk = list(legacy_idle)
        if not self._wave and legacy_idle:
            self._wave = list(legacy_idle)
        if not self._acts and legacy_idle:
            self._acts = {"breathe": legacy_idle}
        if not self._acts and self._walk:
            self._acts = {"breathe": list(self._walk)}

        self._act_names = list(self._acts.keys())
        self._act_key = self._act_names[0] if self._act_names else ""
        self._act_frames = list(self._acts.get(self._act_key, []))

        self._display_h = display_h
        self._facing = self._default_facing
        self._frame_i = 0
        self._mode = "idle"  # walk | idle | wave
        self._wave_ticks = 0
        self._hovering = False
        self._act_loops_left = 1

        self._x = 80.0
        self._y = 200.0
        self._vx = 0.0
        self._vy = 0.0
        self._tx = self._x
        self._ty = self._y

        self._next_walk_at = time.monotonic() + random.uniform(*WALK_EVERY_SEC)
        self._cache: dict[tuple, QPixmap] = {}

        self._anim = QTimer(self)
        # 素材元数据 fps:12（约 83ms/帧）；再高只会把同一套帧播成「光速」
        self._anim.setInterval(83)
        self._anim.timeout.connect(self._tick_anim)
        self._anim.start()

        self._move = QTimer(self)
        self._move.setInterval(16)
        self._move.timeout.connect(self._tick_move)
        self._move.start()

        self._plan = QTimer(self)
        self._plan.setInterval(800)
        self._plan.timeout.connect(self._plan_next)
        self._plan.start()

        self.setMouseTracking(True)
        self._lock_fixed_size()
        self._pick_idle_act(force=True)

    def _frames(self) -> list[QPixmap]:
        if self._mode == "wave" and self._wave:
            return self._wave
        if self._mode == "walk" and self._walk:
            return self._walk
        return self._act_frames or self._wave or self._walk

    def _scaled(self, pix: QPixmap, facing: int) -> QPixmap:
        key = (self._mode, self._act_key if self._mode == "idle" else "", id(pix), facing)
        hit = self._cache.get(key)
        if hit is not None:
            return hit
        out = pix.scaledToHeight(self._display_h, Qt.SmoothTransformation)
        need_flip = facing != self._default_facing
        if need_flip:
            out = out.transformed(QTransform().scale(-1, 1))
        if len(self._cache) > 600:
            self._cache.clear()
        self._cache[key] = out
        return out

    def _current_pix(self) -> QPixmap:
        frames = self._frames()
        if not frames:
            return QPixmap()
        pix = frames[self._frame_i % len(frames)]
        return self._scaled(pix, self._facing)

    def _iter_all_frames(self):
        yield from self._walk
        yield from self._wave
        for frames in self._acts.values():
            yield from frames

    def _lock_fixed_size(self) -> None:
        """固定控件尺寸：按帧改宽高会把鼠标甩出 hitbox → leave/enter 死循环闪屏。"""
        max_w = 64
        for raw in self._iter_all_frames():
            if raw.isNull():
                continue
            w = max(1, int(round(raw.width() * (self._display_h / max(raw.height(), 1)))))
            if w > max_w:
                max_w = w
        self.setFixedSize(max_w, self._display_h)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        pix = self._current_pix()
        if not pix.isNull():
            x = (self.width() - pix.width()) // 2
            y = self.height() - pix.height()
            p.drawPixmap(x, y, pix)

    def _arena(self) -> QWidget | None:
        return self.parentWidget()

    def _bounds(self) -> tuple[float, float, float, float]:
        """整窗可走范围（避开标题栏按钮一带）。"""
        host = self._arena()
        if host is None:
            return 8, 40, 400, 300
        margin = 10
        top_pad = 40  # 标题栏/关闭按钮附近留空
        min_x = float(margin)
        max_x = float(max(host.width() - self.width() - margin, margin))
        min_y = float(top_pad)
        max_y = float(max(host.height() - self.height() - margin, min_y))
        return min_x, min_y, max_x, max_y

    def _apply_pos(self) -> None:
        nx, ny = int(self._x), int(self._y)
        if self.x() != nx or self.y() != ny:
            self.move(nx, ny)

    def _pick_idle_act(self, force: bool = False) -> None:
        if not self._act_names:
            return
        choices = self._act_names
        if len(choices) > 1 and not force:
            choices = [k for k in choices if k != self._act_key] or choices
        key = random.choice(choices)
        self._act_key = key
        self._act_frames = list(self._acts[key])
        self._frame_i = 0
        # 多数动作播 1 遍；呼吸/漂浮可多循环一会
        if key in ("breathe", "float", "hum"):
            self._act_loops_left = random.randint(2, 4)
        else:
            self._act_loops_left = 1
        self._mode = "idle"
        self._vx = self._vy = 0.0
        self._tx, self._ty = self._x, self._y
        self.update()

    def _start_wave(self, *, ticks: int | None = None) -> None:
        if self._mode != "wave":
            self._frame_i = 0
        self._mode = "wave"
        self._vx = self._vy = 0.0
        self._tx, self._ty = self._x, self._y
        n = max(len(self._wave), 12)
        self._wave_ticks = ticks if ticks is not None else n
        self.update()

    def _start_walk(self) -> None:
        min_x, min_y, max_x, max_y = self._bounds()
        # 多半直接整窗乱逛；偶尔短距挪一下
        if random.random() < 0.35:
            self._tx = random.uniform(min_x, max_x)
            self._ty = max(min_y, min(max_y, self._y + random.uniform(-48, 48)))
        else:
            self._tx = random.uniform(min_x, max_x)
            self._ty = random.uniform(min_y, max_y)
        self._mode = "walk"
        self._frame_i = 0
        self.update()

    def _plan_next(self) -> None:
        if self._hovering or self._mode == "wave":
            return
        now = time.monotonic()
        # 到点才走路；其他时候只换原地动作
        if self._mode != "walk" and now >= self._next_walk_at:
            self._start_walk()
            self._next_walk_at = now + random.uniform(*WALK_EVERY_SEC)
            return
        if self._mode == "idle" and self._act_loops_left <= 0:
            self._pick_idle_act()

    def _tick_anim(self) -> None:
        frames = self._frames()
        n = max(len(frames), 1)
        prev = self._frame_i
        self._frame_i = (self._frame_i + 1) % n

        if self._mode == "wave":
            if self._hovering:
                self._wave_ticks = max(self._wave_ticks, n)
            else:
                self._wave_ticks -= 1
                if self._wave_ticks <= 0:
                    self._pick_idle_act(force=True)
        elif self._mode == "idle":
            # 播完一整圈减一次循环
            if self._frame_i == 0 and prev == n - 1:
                self._act_loops_left -= 1
                if self._act_loops_left <= 0:
                    self._pick_idle_act()

        self.update()

    def _tick_move(self) -> None:
        # 仅 walk 位移；其余原地（勿每帧 move，否则拖着整窗闪）
        if self._hovering or self._mode != "walk":
            self._vx = 0.0
            self._vy = 0.0
            return

        min_x, min_y, max_x, max_y = self._bounds()
        dx = self._tx - self._x
        dy = self._ty - self._y
        dist = math.hypot(dx, dy)

        if dist < 8:
            self._vx = self._vy = 0.0
            self._x, self._y = self._tx, self._ty
            self._apply_pos()
            self._next_walk_at = time.monotonic() + random.uniform(*WALK_EVERY_SEC)
            self._pick_idle_act(force=True)
            return

        desired = min(2.2, 0.55 + dist * 0.032)
        ux, uy = dx / dist, dy / dist
        ux += random.uniform(-0.06, 0.06)
        uy += random.uniform(-0.04, 0.04)
        nrm = math.hypot(ux, uy) or 1.0
        ux, uy = ux / nrm, uy / nrm
        tvx, tvy = ux * desired, uy * desired

        blend = 0.1
        self._vx += (tvx - self._vx) * blend
        self._vy += (tvy - self._vy) * blend

        self._x += self._vx
        self._y += self._vy

        bounced = False
        if self._x < min_x:
            self._x = min_x
            self._vx = abs(self._vx)
            bounced = True
        elif self._x > max_x:
            self._x = max_x
            self._vx = -abs(self._vx)
            bounced = True
        if self._y < min_y:
            self._y = min_y
            self._vy = abs(self._vy)
            bounced = True
        elif self._y > max_y:
            self._y = max_y
            self._vy = -abs(self._vy)
            bounced = True
        if bounced:
            self._tx = max(min_x, min(max_x, self._x + self._vx * 40))
            self._ty = max(min_y, min(max_y, self._y + self._vy * 40))

        if abs(self._vx) > 0.1:
            self._facing = 1 if self._vx > 0 else -1
        self._apply_pos()

    def enterEvent(self, event) -> None:  # noqa: N802
        if not self._hovering:
            self._hovering = True
            self._start_wave()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        # 光标其实还在控件内时（常见于子控件/合成层抖动）忽略假 leave
        if self.rect().contains(self.mapFromGlobal(QCursor.pos())):
            return
        self._hovering = False
        if self._mode == "wave":
            self._wave_ticks = max(8, min(self._wave_ticks, max(len(self._wave), 12)))
        else:
            self._pick_idle_act(force=True)
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.RightButton:
            self.hide_all_requested.emit()
            return
        if event.button() != Qt.LeftButton:
            return
        self._start_wave(ticks=max(len(self._wave), 18))
        QTimer.singleShot(520, lambda: self.activated.emit(self.module_id))

    def set_paused(self, paused: bool) -> None:
        """隐藏时停表，避免后台空转。"""
        if paused:
            self._anim.stop()
            self._move.stop()
            self._plan.stop()
            self.hide()
        else:
            self.show()
            self.raise_()
            self._anim.start()
            self._move.start()
            self._plan.start()

    def place_random(self) -> None:
        min_x, min_y, max_x, max_y = self._bounds()
        if max_x <= min_x or max_y <= min_y:
            return
        self._x = random.uniform(min_x, max_x)
        self._y = random.uniform(min_y, max_y)
        self._tx, self._ty = self._x, self._y
        self._apply_pos()
        self.raise_()
        self.show()
        self._next_walk_at = time.monotonic() + random.uniform(8.0, 18.0)
        self._pick_idle_act(force=True)


def attach_pet_mascots(host: QWidget, on_go) -> list[MascotSprite]:
    """挂在主窗口画面上：Grok + DeepSeek 娘全屏随机跑。"""
    specs = [
        ("Grok娘", MASCOT_ROOT / "grok", "agents", 102),
        ("DeepSeek娘", MASCOT_ROOT / "dsh", "fundamentals", 102),
    ]
    out: list[MascotSprite] = []
    for name, folder, mid, h in specs:
        if not (folder / "walk").is_dir():
            continue
        if not any((folder / "walk").glob("*.png")):
            continue
        m = MascotSprite(
            name,
            folder,
            module_id=mid,
            parent=host,
            display_h=h,
            default_facing=-1,
        )
        m.activated.connect(on_go)
        m.place_random()
        if out:
            m._x = min(m._bounds()[2], out[0]._x + 160)
            m._apply_pos()
        m.raise_()
        out.append(m)
    return out


def attach_grok_mascot(host: QWidget, on_go) -> MascotSprite | None:
    pets = attach_pet_mascots(host, on_go)
    return pets[0] if pets else None
