"""运行时绘制紧凑象棋棋盘图片。"""

from __future__ import annotations

import io
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .engine import RED, XiangqiGame

WIDTH = 620
HEIGHT = 720
BOARD_LEFT = 90
BOARD_TOP = 82
CELL = 55

FONT_CANDIDATES = (
    Path("/usr/share/fonts/opentype/noto/NotoSerifCJK-Bold.ttc"),
    Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"),
    Path("C:/Windows/Fonts/msyhbd.ttc"),
    Path("C:/Windows/Fonts/msyh.ttc"),
)


@lru_cache(maxsize=8)
def _font(size: int) -> ImageFont.FreeTypeFont:
    for path in FONT_CANDIDATES:
        if path.is_file():
            return ImageFont.truetype(str(path), size)
    return ImageFont.load_default()


def _center_text(
    draw: ImageDraw.ImageDraw,
    xy: tuple[float, float],
    text: str,
    font: ImageFont.FreeTypeFont,
    fill: str,
) -> None:
    box = draw.textbbox((0, 0), text, font=font)
    width = box[2] - box[0]
    height = box[3] - box[1]
    draw.text(
        (xy[0] - width / 2, xy[1] - height / 2 - box[1]),
        text,
        font=font,
        fill=fill,
    )


def render_board(game: XiangqiGame, heading: str | None = None) -> bytes:
    image = Image.new("RGB", (WIDTH, HEIGHT), "#172437")
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((24, 24, WIDTH - 24, HEIGHT - 24), 22, fill="#d9b878")
    draw.rounded_rectangle((43, 54, WIDTH - 43, HEIGHT - 54), 12, fill="#e7ca91")

    title = heading or f"楚河象棋 · 第 {game.move_number} 回合"
    _center_text(draw, (WIDTH / 2, 39), title, _font(24), "#f7e5ba")

    left = BOARD_LEFT
    top = BOARD_TOP
    right = left + CELL * 8
    bottom = top + CELL * 9
    line_color = "#6b4b2d"
    draw.rectangle((left, top, right, bottom), outline=line_color, width=3)

    for x in range(1, 8):
        px = left + x * CELL
        draw.line((px, top, px, top + CELL * 4), fill=line_color, width=2)
        draw.line((px, top + CELL * 5, px, bottom), fill=line_color, width=2)
    for y in range(1, 9):
        py = top + y * CELL
        draw.line((left, py, right, py), fill=line_color, width=2)

    draw.line((left + 3 * CELL, top, left + 5 * CELL, top + 2 * CELL), fill=line_color, width=2)
    draw.line((left + 5 * CELL, top, left + 3 * CELL, top + 2 * CELL), fill=line_color, width=2)
    draw.line(
        (left + 3 * CELL, bottom - 2 * CELL, left + 5 * CELL, bottom), fill=line_color, width=2
    )
    draw.line(
        (left + 5 * CELL, bottom - 2 * CELL, left + 3 * CELL, bottom), fill=line_color, width=2
    )

    river_y = top + CELL * 4 + CELL // 2
    _center_text(draw, (left + CELL * 2, river_y), "楚 河", _font(27), "#8b5d2d")
    _center_text(draw, (left + CELL * 6, river_y), "汉 界", _font(27), "#8b5d2d")

    number_font = _font(18)
    for index in range(9):
        px = left + index * CELL
        _center_text(draw, (px, top - 25), str(index + 1), number_font, "#5b3d21")
        _center_text(draw, (px, bottom + 25), str(index + 1), number_font, "#5b3d21")
    for index in range(10):
        py = top + index * CELL
        _center_text(draw, (left - 34, py), str(index + 1), number_font, "#5b3d21")

    piece_font = _font(22)
    radius = 21
    for y, row in enumerate(game.board):
        for x, piece in enumerate(row):
            if not piece:
                continue
            px = left + x * CELL
            py = top + y * CELL
            color = "#a92f2b" if piece.color == RED else "#1f2732"
            border = "#7d211f" if piece.color == RED else "#111820"
            draw.ellipse(
                (px - radius, py - radius, px + radius, py + radius),
                fill="#f4dfb4",
                outline=border,
                width=3,
            )
            draw.ellipse(
                (px - radius + 4, py - radius + 4, px + radius - 4, py + radius - 4),
                outline="#c99f66",
                width=1,
            )
            _center_text(draw, (px, py), piece.label, piece_font, color)

    turn_color = "#b52e27" if game.turn == RED else "#202936"
    turn_text = f"轮到 {game.turn_name}"
    if game.is_in_check(game.turn):
        turn_text += " · 将军"
    draw.rounded_rectangle((130, 651, WIDTH - 130, 689), 18, fill="#f0d9a7")
    _center_text(draw, (WIDTH / 2, 670), turn_text, _font(21), turn_color)

    output = io.BytesIO()
    image.save(output, "PNG", optimize=True)
    return output.getvalue()
