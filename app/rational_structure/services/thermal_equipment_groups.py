import re


_THERMAL_PRESSURE_GROUP = re.compile(r"^ТЭЦ\s*(?:<|-|–)\s*(90|130)\s*ата$", re.IGNORECASE)
_RECONSTRUCTED_BLOCK_GROUP = re.compile(r"^(Блоки\s+\d+)Т\s*\(рек\)$", re.IGNORECASE)
_THERMAL_FUEL_LABELS = {"gas": "газ", "coal": "уголь"}


def thermal_machine_is_beyond_sipr_horizon(
    expected_year, exploitation_year, current_year, sipr_end,
):
    if sipr_end is None or (
        current_year is not None
        and exploitation_year is not None
        and exploitation_year <= current_year
    ):
        return False
    commissioning_year = expected_year if expected_year is not None else exploitation_year
    return commissioning_year is not None and commissioning_year > sipr_end


def thermal_fuel_category(fuel_code):
    return {"GAZ": "gas", "ISK_GAZ": "gas", "UGOL": "coal"}.get(fuel_code)


def thermal_equipment_group_label(name):
    label = re.sub(r"\s*\([Рр]\)\s*$", "", (name or "").strip())
    pressure_match = _THERMAL_PRESSURE_GROUP.fullmatch(label)
    if pressure_match:
        return f"ТЭЦ-{pressure_match.group(1)} ата"
    block_match = _RECONSTRUCTED_BLOCK_GROUP.fullmatch(label)
    if block_match:
        return f"{block_match.group(1)}К"
    return label


def thermal_equipment_row_label(name, fuel_category):
    label = thermal_equipment_group_label(name)
    fuel_label = _THERMAL_FUEL_LABELS.get(fuel_category)
    if fuel_label is None or label.casefold().endswith(fuel_label):
        return label
    return f"{label} ({fuel_label})"
