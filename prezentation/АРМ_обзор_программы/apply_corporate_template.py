"""Apply the NTC EES corporate master to a skill-generated, native-object deck."""

from __future__ import annotations

import copy
import json
import os
from io import BytesIO
from pathlib import Path

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE, PP_PLACEHOLDER_TYPE


HERE = Path(__file__).resolve().parent
INPUT = HERE / "input.json"
GENERATED = HERE / "deck.pptx"
TEMPLATE = HERE.parent / "! Шаблон презентации_16х9_НТЦ ЕЭС_2025.pptx"
TEMP = HERE / "deck.corporate.tmp.pptx"
EMU_PER_INCH = 914400


def remove_all_slides(prs: Presentation) -> None:
    slide_ids = prs.slides._sldIdLst
    for slide_id in list(slide_ids):
        prs.part.drop_rel(slide_id.rId)
        slide_ids.remove(slide_id)


def find_placeholder(slide, placeholder_type):
    return next(
        (shape for shape in slide.shapes
         if shape.is_placeholder and shape.placeholder_format.type == placeholder_type),
        None,
    )


def copy_native_shapes(source_slide, target_slide) -> int:
    copied = 0
    for shape in source_slide.shapes:
        if shape.shape_type == MSO_SHAPE_TYPE.PICTURE:
            target_slide.shapes.add_picture(
                BytesIO(shape.image.blob), shape.left, shape.top, shape.width, shape.height,
            )
            copied += 1
            continue
        if (shape.left == 0 and shape.top == 0
                and shape.width == 10 * EMU_PER_INCH
                and shape.height == 5.625 * EMU_PER_INCH):
            # The generated white page fill would cover the original master artwork.
            continue
        element = copy.deepcopy(shape._element)
        for nonvisual in element.xpath(".//p:cNvPr"):
            nonvisual.set("id", str(max((s.shape_id for s in target_slide.shapes), default=1) + 1))
        for run_props in element.xpath(".//a:rPr | .//a:defRPr | .//a:endParaRPr"):
            if run_props.get("lang") == "zh-CN":
                run_props.set("lang", "ru-RU")
        target_slide.shapes._spTree.insert_element_before(element, "p:extLst")
        copied += 1
    return copied


def main() -> None:
    spec = json.loads(INPUT.read_text(encoding="utf-8"))
    generated = Presentation(str(GENERATED))
    corporate = Presentation(str(TEMPLATE))
    if len(generated.slides) != len(spec["slides"]):
        raise ValueError("Состав сгенерированных слайдов не совпадает с input.json")
    if round(corporate.slide_width / EMU_PER_INCH, 3) != 10.0 or round(corporate.slide_height / EMU_PER_INCH, 3) != 5.625:
        raise ValueError("Корпоративный шаблон должен иметь формат 16:9, 10 × 5,625 дюйма")

    remove_all_slides(corporate)
    copied_per_slide = []
    for index, slide_spec in enumerate(spec["slides"]):
        is_cover = index == 0
        layout = corporate.slide_layouts[0 if is_cover else 5]
        target = corporate.slides.add_slide(layout)

        if is_cover:
            target.shapes.title.text = spec["coverTitle"]
            subtitle = find_placeholder(target, PP_PLACEHOLDER_TYPE.SUBTITLE)
            if subtitle is None:
                raise ValueError("На титульном макете не найдено поле подзаголовка")
            subtitle.text = spec["subtitle"]
            detail = target.shapes.add_textbox(
                int(1.04 * EMU_PER_INCH), int(3.46 * EMU_PER_INCH),
                int(7.89 * EMU_PER_INCH), int(0.50 * EMU_PER_INCH),
            )
            paragraph = detail.text_frame.paragraphs[0]
            run = paragraph.add_run()
            run.text = spec["coverDetail"]
            run.font.name = "Century Gothic"
            run.font.size = __import__("pptx").util.Pt(12)
            run.font.color.rgb = __import__("pptx").dml.color.RGBColor(219, 194, 115)
        else:
            title = target.shapes.title
            if title is None:
                raise ValueError(f"На макете слайда {index + 1} не найден заголовок")
            title.text = slide_spec["title"]
            number = find_placeholder(target, PP_PLACEHOLDER_TYPE.SLIDE_NUMBER)
            if number is not None:
                number.text = str(index + 1)

        copied_per_slide.append(copy_native_shapes(generated.slides[index], target))

    corporate.core_properties.title = spec["title"]
    corporate.core_properties.subject = spec["subtitle"]
    corporate.core_properties.author = ""
    corporate.save(str(TEMP))
    os.replace(TEMP, GENERATED)

    print(json.dumps({
        "output": str(GENERATED),
        "slides": len(corporate.slides),
        "native_shapes_copied_from_generator": copied_per_slide,
        "corporate_template": str(TEMPLATE),
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
