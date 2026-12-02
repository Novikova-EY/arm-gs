import re


EQUIPMENT_GROUP_FAMILIES = {
    "блоки150к": "блоки150",
    "блоки150трек": "блоки150",
    "блоки200к": "блоки200",
    "блоки200трек": "блоки200",
    "блоки300к": "блоки300",
    "блоки300трек": "блоки300",
    "тэц130ата": "тэц130",
    "тэц130атар": "тэц130",
    "гпакэс": "гтукэс",
    "гтукэс": "гтукэс",
    "гпатэц": "гтутэц",
    "гтутэц": "гтутэц",
}

EQUIPMENT_GROUP_DISPLAY_LABELS = {
    "блоки150": "Блоки 150К",
    "блоки200": "Блоки 200К",
    "блоки300": "Блоки 300К",
    "тэц<90": "ТЭЦ<90 ата",
    "тэц130": "ТЭЦ-130 ата",
    "гтукэс": "ГТУ-КЭС",
    "гтутэц": "ГТУ-ТЭЦ",
}

LCOE_EQUIPMENT_GROUP_DISPLAY_LABELS = {
    **EQUIPMENT_GROUP_DISPLAY_LABELS,
    "тэц<=90": "ТЭЦ<=90 ата",
}


def equipment_group_family(label):
    compact_label = re.sub(r"\s+", "", (label or "").casefold().replace("\u0451", "е"))
    if compact_label in {"тэц<90ата", "тэц<90ата(р)"}:
        return "тэц<90"
    return EQUIPMENT_GROUP_FAMILIES.get(re.sub(r"[^0-9a-zа-я]+", "", compact_label))


def lcoe_equipment_group_family(label):
    normalized_label = re.sub(r"[^0-9a-zа-я]+", "", (label or "").casefold().replace("\u0451", "е"))
    if normalized_label in {"тэц90ата", "тэц90атар"}:
        return "тэц<=90"
    if normalized_label in {"тэц130ата", "тэц130атар"}:
        return None
    return equipment_group_family(label)
