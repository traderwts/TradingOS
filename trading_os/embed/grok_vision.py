"""Grok Bot vision: 截窗 + 头像指纹切换 / OCR 找最新消息。"""

from __future__ import annotations

import re
from dataclasses import dataclass

import numpy as np

from trading_os.embed.window_mirror import capture_hwnd_bgr

try:
    import cv2

    HAS_CV = True
except ImportError:
    HAS_CV = False

_ocr = None
_OCR_ERR = ""


@dataclass
class OcrHit:
    text: str
    cx: float  # 图内像素
    cy: float
    x0: float
    y0: float
    x1: float
    y1: float
    score: float


def _get_ocr():
    global _ocr, _OCR_ERR
    if _ocr is not None:
        return _ocr
    try:
        from rapidocr_onnxruntime import RapidOCR

        _ocr = RapidOCR()
        return _ocr
    except Exception as e:  # noqa: BLE001
        _OCR_ERR = str(e)
        return None


def ocr_ready() -> tuple[bool, str]:
    eng = _get_ocr()
    if eng is None:
        return False, _OCR_ERR or "RapidOCR 未安装"
    return True, "ok"


def _run_ocr(bgr: np.ndarray) -> list[OcrHit]:
    eng = _get_ocr()
    if eng is None:
        return []
    # RapidOCR 吃 BGR/RGB 均可
    result, _ = eng(bgr)
    hits: list[OcrHit] = []
    if not result:
        return hits
    for item in result:
        # item: [box(4x2), text, score]
        try:
            box, text, score = item[0], str(item[1] or "").strip(), float(item[2])
        except Exception:
            continue
        if not text or score < 0.35:
            continue
        xs = [float(p[0]) for p in box]
        ys = [float(p[1]) for p in box]
        x0, x1 = min(xs), max(xs)
        y0, y1 = min(ys), max(ys)
        hits.append(
            OcrHit(
                text=text,
                cx=(x0 + x1) / 2.0,
                cy=(y0 + y1) / 2.0,
                x0=x0,
                y0=y0,
                x1=x1,
                y1=y1,
                score=score,
            )
        )
    return hits


def _norm(s: str) -> str:
    return re.sub(r"\s+", "", s or "").lower()


def _stem(s: str) -> str:
    """去掉「助手/助理」等后缀，避免互相误匹配。"""
    for suf in ("助手", "助理", "大小姐", "bot"):
        if s.endswith(suf) and len(s) > len(suf):
            return s[: -len(suf)]
    return s


def _name_match(ocr_text: str, name: str) -> bool:
    a, b = _norm(ocr_text), _norm(name)
    if not a or not b:
        return False
    if a == b or a in b or b in a:
        return True
    sa, sb = _stem(a), _stem(b)
    if sa and sb and (sa == sb or sa in sb or sb in sa):
        return True
    return False


def capture_and_ocr(hwnd: int) -> tuple[np.ndarray | None, list[OcrHit], str]:
    bgr = capture_hwnd_bgr(hwnd)
    if bgr is None:
        return None, [], "截窗失败（窗口最小化？）"
    ok, msg = ocr_ready()
    if not ok:
        return bgr, [], f"OCR 不可用：{msg}"
    hits = _run_ocr(bgr)
    if not hits:
        return bgr, [], "OCR 无结果"
    return bgr, hits, "ok"


@dataclass
class AvatarHit:
    cx: float
    cy: float
    r: float
    fp: str  # 感知指纹
    label: str = ""


def _ahash(gray32: np.ndarray) -> str:
    """8×8 average hash → 16 hex chars."""
    small = cv2.resize(gray32, (8, 8), interpolation=cv2.INTER_AREA)
    avg = float(small.mean())
    bits = (small > avg).astype(np.uint8).flatten()
    val = 0
    for b in bits:
        val = (val << 1) | int(b)
    return f"{val:016x}"


def _avatar_score(bgr: np.ndarray, x: float, y: float, r: float) -> float:
    """彩色+纹理越高越像真头像（排除灰按钮）。"""
    h, w = bgr.shape[:2]
    mask = np.zeros((h, w), np.uint8)
    rr = max(int(r * 0.85), 4)
    cv2.circle(mask, (int(x), int(y)), rr, 255, -1)
    pix = bgr[mask > 0]
    if pix.size < 30:
        return -1.0
    std = float(pix.std(axis=0).mean())
    mean = pix.mean(axis=0)
    sat = float(abs(mean.max() - mean.min()))
    return std + sat * 0.35


def find_avatars(bgr: np.ndarray, expect: int = 5) -> list[AvatarHit]:
    """左侧会话头像：圆检测 + 色彩指纹，缩放用相对半径。"""
    if not HAS_CV or bgr is None or bgr.size == 0:
        return []
    h, w = bgr.shape[:2]
    strip_w = max(int(w * 0.30), 80)
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    blur = cv2.GaussianBlur(gray[:, :strip_w], (5, 5), 0)

    min_r = max(int(h * 0.014), 10)
    max_r = max(int(h * 0.055), min_r + 4)
    min_dist = max(int(h * 0.04), 22)

    raw: list[tuple[float, float, float, float]] = []  # score,x,y,r
    for p2 in (18, 24, 30):
        circles = cv2.HoughCircles(
            blur,
            cv2.HOUGH_GRADIENT,
            dp=1.15,
            minDist=min_dist,
            param1=110,
            param2=p2,
            minRadius=min_r,
            maxRadius=max_r,
        )
        if circles is None:
            continue
        for c in circles[0]:
            x, y, r = float(c[0]), float(c[1]), float(c[2])
            if y < h * 0.07 or y > h * 0.88:
                continue
            if x > strip_w * 0.95:
                continue
            sc = _avatar_score(bgr, x, y, r)
            if sc < 28:
                continue
            raw.append((sc, x, y, r))

    # NMS
    raw.sort(reverse=True)
    kept: list[tuple[float, float, float, float]] = []
    for sc, x, y, r in raw:
        if any((x - kx) ** 2 + (y - ky) ** 2 < (max(r, kr) * 1.6) ** 2 for _, kx, ky, kr in kept):
            continue
        kept.append((sc, x, y, r))

    # 只要会话头像规模：去掉过小噪点后按 y,x 排，截前 expect(+容错)
    kept.sort(key=lambda t: (t[2], t[1]))
    # 丢掉顶栏搜索/加号一类（通常更高更靠右且小）
    filtered = [t for t in kept if t[3] >= min_r * 0.9]
    if len(filtered) > expect + 2:
        # 取分数最高的 expect 个再按位置排
        top = sorted(filtered, key=lambda t: t[0], reverse=True)[:expect]
        top.sort(key=lambda t: (t[2], t[1]))
        filtered = top
    else:
        filtered = filtered[: max(expect, len(filtered))]

    out: list[AvatarHit] = []
    for i, (_sc, x, y, r) in enumerate(filtered):
        x0 = max(int(x - r), 0)
        y0 = max(int(y - r), 0)
        x1 = min(int(x + r), w)
        y1 = min(int(y + r), h)
        crop = bgr[y0:y1, x0:x1]
        if crop.size == 0:
            continue
        g = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
        fp = _ahash(g)
        out.append(AvatarHit(cx=x, cy=y, r=r, fp=fp, label=f"头像{i + 1}"))
    return out


def label_avatars_with_ocr(
    avatars: list[AvatarHit],
    hits: list[OcrHit],
    names: list[str],
) -> list[AvatarHit]:
    """把头像右侧近邻 OCR 名贴上去（有则更好读）。"""
    for av in avatars:
        best_name = ""
        best_d = 1e18
        for h in hits:
            if h.cx < av.cx - 5:
                continue
            if abs(h.cy - av.cy) > max(av.r * 2.2, 36):
                continue
            if h.cx - av.cx > 220:
                continue
            for name in names:
                if _name_match(h.text, name):
                    d = (h.cx - av.cx) ** 2 + (h.cy - av.cy) ** 2
                    if d < best_d:
                        best_d = d
                        best_name = name
        if best_name:
            av.label = best_name
        elif not av.label:
            # 任意近邻短文本
            for h in hits:
                if abs(h.cy - av.cy) < 40 and av.cx < h.cx < av.cx + 200:
                    t = h.text.strip()
                    if 2 <= len(t) <= 10:
                        av.label = t
                        break
    return avatars


def find_chats(
    hits: list[OcrHit],
    img_w: int,
    names: list[str],
) -> list[tuple[str, OcrHit]]:
    """OCR 会话名（定序用）。"""
    left_max = img_w * 0.38
    found: list[tuple[str, OcrHit]] = []
    used: set[int] = set()
    for name in names:
        best: OcrHit | None = None
        best_i = -1
        for i, h in enumerate(hits):
            if i in used or h.cx > left_max:
                continue
            if _name_match(h.text, name):
                if best is None or h.score > best.score:
                    best, best_i = h, i
        if best is not None:
            used.add(best_i)
            found.append((name, best))
    found.sort(key=lambda x: (x[1].cy, x[1].cx))
    return found


def find_chat_avatar_targets(
    bgr: np.ndarray,
    hits: list[OcrHit],
    names: list[str],
) -> list[tuple[str, AvatarHit]]:
    """每个会话名 → 其左侧最近头像（图像点选）。"""
    if bgr is None:
        return []
    ih, iw = bgr.shape[:2]
    chats = find_chats(hits, iw, names)
    avatars = find_avatars(bgr, expect=max(len(names) + 2, 5))
    out: list[tuple[str, AvatarHit]] = []
    used_fp: set[str] = set()

    for name, text_hit in chats:
        best: AvatarHit | None = None
        best_d = 1e18
        for av in avatars:
            if av.fp in used_fp:
                continue
            # 头像应在文字左侧或基本同位（置顶大卡）
            if av.cx > text_hit.cx + 30:
                continue
            if abs(av.cy - text_hit.cy) > max(av.r * 3.5, 55):
                continue
            d = (av.cx - text_hit.cx) ** 2 + (av.cy - text_hit.cy) ** 2
            # 偏爱更靠左、更近的
            d += max(0, av.cx - text_hit.cx) * 40
            if d < best_d:
                best_d = d
                best = av
        if best is None:
            # 无圆时：点在文字左侧约 1.2 字高处当头像位
            fake_r = max((text_hit.y1 - text_hit.y0) * 0.9, 16)
            best = AvatarHit(
                cx=max(text_hit.x0 - fake_r * 1.3, fake_r),
                cy=text_hit.cy,
                r=fake_r,
                fp=f"fake-{name}",
                label=name,
            )
        else:
            best.label = name
            used_fp.add(best.fp)
        out.append((name, best))

    # 若 OCR 名太少，纯头像列表补齐
    if len(out) < 2 and len(avatars) >= 2:
        labeled = label_avatars_with_ocr(avatars, hits, names)
        return [(a.label or f"头像{i+1}", a) for i, a in enumerate(labeled)]
    return out


def find_latest_message_hit(
    hits: list[OcrHit],
    img_w: int,
    img_h: int,
) -> OcrHit | None:
    """消息列里、输入框上方、最靠下的一块文字 = 最新消息。"""
    # 输入提示
    input_y = img_h * 0.92
    for h in hits:
        if "发消息" in h.text or h.text.startswith("给"):
            if h.cy > img_h * 0.55:
                input_y = min(input_y, h.y0)

    left, right = img_w * 0.28, img_w * 0.88
    cands: list[OcrHit] = []
    for h in hits:
        if h.cx < left or h.cx > right:
            continue
        if h.cy >= input_y - 8:
            continue
        if h.cy < img_h * 0.12:  # 顶栏
            continue
        # 过滤太短的 UI
        if len(h.text.strip()) < 2:
            continue
        if h.text.strip() in ("复制", "切换", "发送", "Grok", "LIVE"):
            continue
        cands.append(h)
    if not cands:
        return None
    # 最靠下的若干行可能同属一条消息：取最底一行，点击点用该行中心
    cands.sort(key=lambda x: x.cy)
    # 把靠近底部的连续行合成「最新一条」：取 cy 最大的一行作为点击目标
    latest = cands[-1]
    # 若这条太靠上且下面还有更低的，已是 max
    # 优先选靠近输入框的「块」：cy > input_y - 0.35*h
    near = [c for c in cands if c.cy > input_y - img_h * 0.38]
    if near:
        latest = max(near, key=lambda x: x.cy)
    return latest


def img_to_screen(
    hwnd: int,
    ix: float,
    iy: float,
    img_w: int,
    img_h: int,
) -> tuple[int, int]:
    """图内坐标 → 屏幕坐标（随窗口缩放自适应）。"""
    import win32gui

    l, t, r, b = win32gui.GetWindowRect(hwnd)
    sw, sh = max(r - l, 1), max(b - t, 1)
    sx = l + int(ix / max(img_w, 1) * sw)
    sy = t + int(iy / max(img_h, 1) * sh)
    return sx, sy
