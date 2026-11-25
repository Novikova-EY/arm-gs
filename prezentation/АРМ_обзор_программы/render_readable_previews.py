"""Render wrap-aware PNG previews with Windows Century Gothic fonts."""

from __future__ import annotations

import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


HERE = Path(__file__).resolve().parent
INPUT = HERE / "input.json"
WIDTH = 960
HEIGHT = 540
PX_PER_INCH = WIDTH / 10
FONT_REGULAR = Path(r"C:\Windows\Fonts\GOTHIC.TTF")
FONT_BOLD = Path(r"C:\Windows\Fonts\GOTHICB.TTF")


def load_font(size_pt: float, bold: bool) -> ImageFont.FreeTypeFont:
    font_path = FONT_BOLD if bold else FONT_REGULAR
    pixel_size = max(7, round(size_pt * PX_PER_INCH / 72))
    return ImageFont.truetype(str(font_path), pixel_size)


def color(value: str | None, default: str = "#242424") -> tuple[int, int, int]:
    value = value or default
    value = value.removeprefix("#")
    return tuple(int(value[i:i + 2], 16) for i in (0, 2, 4))


def wrap_to_pixel_width(draw: ImageDraw.ImageDraw, value: str, font: ImageFont.FreeTypeFont, max_width: int) -> list[str]:
    lines: list[str] = []
    for paragraph in value.splitlines() or [value]:
        words = paragraph.split()
        line = ""
        for word in words:
            candidate = f"{line} {word}".strip()
            if line and draw.textlength(candidate, font=font) > max_width:
                lines.append(line)
                line = word
            else:
                line = candidate
        lines.append(line)
    return lines or [""]


def draw_text(draw: ImageDraw.ImageDraw, element: dict, scale: float) -> None:
    style = element.get("style") or {}
    size_pt = float(style.get("fontSize") or 12)
    bold = bool(style.get("bold"))
    x = round(float(element["x"]) * scale)
    y = round(float(element["y"]) * scale)
    box_width = round(float(element["w"]) * scale)
    box_height = round(float(element["h"]) * scale)
    content = str(element.get("content", ""))
    font = load_font(size_pt, bold)
    lines = wrap_to_pixel_width(draw, content, font, max(box_width, 1))
    line_height = max(font.size * 1.15, 1)

    if len(lines) * line_height > box_height and style.get("fit") == "shrink":
        size_pt *= max(0.72, box_height / (len(lines) * line_height))
        font = load_font(size_pt, bold)
        lines = wrap_to_pixel_width(draw, content, font, max(box_width, 1))
        line_height = max(font.size * 1.15, 1)

    total_height = len(lines) * line_height
    valign = str(style.get("valign", "mid")).lower()
    if valign in ("mid", "middle"):
        y += max(0, round((box_height - total_height) / 2))
    elif valign in ("bottom", "b"):
        y += max(0, round(box_height - total_height))

    align = str(style.get("align", "left")).lower()
    fill = color(style.get("color"))
    for line in lines:
        line_width = draw.textlength(line, font=font)
        line_x = x
        if align == "center":
            line_x += round((box_width - line_width) / 2)
        elif align == "right":
            line_x += round(box_width - line_width)
        draw.text((line_x, y), line, font=font, fill=fill)
        y += line_height


def draw_shape(draw: ImageDraw.ImageDraw, element: dict, scale: float) -> None:
    x = round(float(element["x"]) * scale)
    y = round(float(element["y"]) * scale)
    width = round(float(element["w"]) * scale)
    height = round(float(element["h"]) * scale)
    style = element.get("style") or {}
    if element.get("shape") == "line":
        stroke = max(1, round(float(style.get("strokeWidth", 0.75)) * scale / 72))
        shade = color(style.get("line") or style.get("fill"), "#8A8A8A")
        draw.line((x, y, x + width, y + height), fill=shade, width=stroke)
        return

    fill = color(style.get("fill"), "#FFFFFF")
    outline = color(style.get("line") or style.get("fill"), "#FFFFFF")
    stroke = max(1, round(float(style.get("strokeWidth", 0.5)) * scale / 72))
    draw.rectangle((x, y, x + width, y + height), fill=fill, outline=outline, width=stroke)


def draw_corporate_header(draw: ImageDraw.ImageDraw, title: str, page: int) -> None:
    scale = PX_PER_INCH
    gold = color("#AF985D")
    title_font = load_font(20, False)
    x = round(1.0 * scale)
    y = round(0.10 * scale)
    max_width = round(8.15 * scale)
    lines = wrap_to_pixel_width(draw, title, title_font, max_width)
    if len(lines) > 1:
        title_font = load_font(17, False)
        lines = wrap_to_pixel_width(draw, title, title_font, max_width)
    draw.text((x, y), lines[0], font=title_font, fill=gold)
    number_font = load_font(12, False)
    draw.text((round(9.36 * scale), y), str(page), font=number_font, fill=gold)


def main() -> None:
    spec = json.loads(INPUT.read_text(encoding="utf-8"))
    scale = PX_PER_INCH
    for index, slide in enumerate(spec["slides"], start=1):
        image = Image.new("RGB", (WIDTH, HEIGHT), color("#FFFFFF"))
        draw = ImageDraw.Draw(image)
        if index == 1:
            draw_text(draw, {
                "x": 0.35, "y": 1.37, "w": 7.59, "h": 2.17,
                "content": spec["coverTitle"],
                "style": {"fontSize": 24, "fontFace": "Century Gothic", "color": "#003B8A", "fit": "shrink"},
            }, scale)
            draw_text(draw, {
                "x": 0.80, "y": 4.39, "w": 8.83, "h": 0.91,
                "content": spec["subtitle"],
                "style": {"fontSize": 14, "fontFace": "Century Gothic", "color": "#003B8A", "bold": True, "fit": "shrink"},
            }, scale)
        else:
            draw_corporate_header(draw, slide["title"], index)
        for element in sorted(slide["elements"], key=lambda item: item.get("zIndex", 0)):
            if element["type"] == "shape":
                draw_shape(draw, element, scale)
            elif element["type"] == "text":
                draw_text(draw, element, scale)
            elif element["type"] == "image":
                source = Image.open(HERE / element["path"]).convert("RGB")
                size = (round(element["w"] * scale), round(element["h"] * scale))
                source = source.resize(size, Image.Resampling.LANCZOS)
                image.paste(source, (round(element["x"] * scale), round(element["y"] * scale)))
        image.save(HERE / f"preview-slide-{index:02d}.png")
    print(f"Rendered {len(spec['slides'])} readable slide previews")


if __name__ == "__main__":
    main()
