from __future__ import annotations

import struct
import sys
from pathlib import Path
from PySide6.QtCore import QBuffer, QIODevice, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import QApplication

ASSETS_DIR = Path(__file__).resolve().parent / "assets"
ASSETS_DIR.mkdir(parents=True, exist_ok=True)


def _make_modern_t_path(
    cx: float, cy: float, w: float, h: float, thick: float, rad: float
) -> QPainterPath:
    """几何精绘现代圆角 T 字标（横梁与竖干一体融合）。"""
    top_y = cy - h / 2.0
    left_x = cx - w / 2.0
    bar = QPainterPath()
    bar.addRoundedRect(QRectF(left_x, top_y, w, thick), rad, rad)
    stem = QPainterPath()
    stem.addRoundedRect(QRectF(cx - thick / 2.0, top_y, thick, h), rad, rad)
    return bar.united(stem)


def render_icon(size: int = 512) -> QPixmap:
    """镂空三模型额度环 + 紫晶 T（无实体底板，100% 透出桌面壁纸）。"""
    pix = QPixmap(size, size)
    pix.fill(Qt.transparent)

    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing, True)
    p.setRenderHint(QPainter.SmoothPixmapTransform, True)

    s = float(size)
    # 小尺寸（如 16/32 托盘与小图标）略微加粗线条以保证高锐利度
    small_boost = 1.12 if size <= 32 else 1.0
    rr = s * 0.395
    ring_rect = QRectF(s * 0.5 - rr, s * 0.5 - rr, rr * 2, rr * 2)
    stroke = s * 0.084 * small_boost

    # 三段式镂空额度弧：Gemini 晴空蓝 · Claude 暖橘 · ChatGPT 樱花粉
    arcs = [
        (86, -86, "#38bdf8", "#0284c7"),
        (-34, -86, "#fb923c", "#ea580c"),
        (-154, -86, "#f472b6", "#db2777"),
    ]
    p.setBrush(Qt.NoBrush)

    # 柔和悬浮微投影（提升在浅色壁纸上的立体可读性）
    if size >= 32:
        shadow_rect = ring_rect.translated(0, s * 0.018)
        for start_deg, span_deg, _, _ in arcs:
            p.setPen(
                QPen(
                    QColor(15, 12, 32, 46),
                    stroke * 1.04,
                    Qt.SolidLine,
                    Qt.RoundCap,
                )
            )
            p.drawArc(shadow_rect, start_deg * 16, span_deg * 16)

    for start_deg, span_deg, c1, c2 in arcs:
        ag = QLinearGradient(ring_rect.topLeft(), ring_rect.bottomRight())
        ag.setColorAt(0.0, QColor(c1))
        ag.setColorAt(1.0, QColor(c2))
        p.setPen(QPen(ag, stroke, Qt.SolidLine, Qt.RoundCap))
        p.drawArc(ring_rect, start_deg * 16, span_deg * 16)

    # 中心镂空悬空大 T（梦幻鸢尾紫渐变 + 极细亮银描边，深浅壁纸皆醒目）
    t_path = _make_modern_t_path(
        s * 0.50,
        s * 0.525,
        s * 0.36 * small_boost,
        s * 0.38 * small_boost,
        s * 0.095 * small_boost,
        s * 0.028,
    )
    if size >= 32:
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(15, 10, 35, 60))
        p.drawPath(t_path.translated(0, s * 0.020))

    tg = QLinearGradient(s * 0.32, s * 0.32, s * 0.68, s * 0.74)
    tg.setColorAt(0.0, QColor("#a78bfa"))
    tg.setColorAt(0.5, QColor("#7c3aed"))
    tg.setColorAt(1.0, QColor("#4c1d95"))
    p.fillPath(t_path, tg)

    if size >= 48:
        p.setPen(QPen(QColor(255, 255, 255, 155), s * 0.010))
        p.setBrush(Qt.NoBrush)
        p.drawPath(t_path)

    p.end()
    return pix


def save_multi_size_ico(ico_path: Path, sizes: list[int]) -> None:
    """将多分辨率 PNG 帧按标准 Windows ICO 规范打包（纯标准库，无外部依赖）。"""
    png_frames: list[tuple[int, bytes]] = []
    for sz in sizes:
        pix = render_icon(sz)
        buf = QBuffer()
        buf.open(QIODevice.WriteOnly)
        pix.save(buf, "PNG")
        png_frames.append((sz, bytes(buf.data())))

    header = struct.pack("<HHH", 0, 1, len(png_frames))
    entries = bytearray()
    offset = 6 + 16 * len(png_frames)
    body = bytearray()
    for sz, data in png_frames:
        dim = 0 if sz >= 256 else sz
        entries += struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(data), offset)
        body += data
        offset += len(data)
    ico_path.write_bytes(header + entries + body)


def main() -> None:
    app = QApplication(sys.argv)
    png_path = ASSETS_DIR / "app_icon.png"
    ico_path = ASSETS_DIR / "app_icon.ico"

    pix512 = render_icon(512)
    pix512.save(str(png_path), "PNG")
    save_multi_size_ico(ico_path, [256, 128, 64, 48, 32, 16])

    print("Generated:", png_path, "and", ico_path)
    app.quit()


if __name__ == "__main__":
    main()
