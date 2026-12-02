"""Classification of an equipment group's main fuel by its largest fuel input."""

MAIN_FUEL_FIELDS = ("gaz", "isk_gaz", "mazut", "torf", "slan", "proch", "ugol")


def main_fuel(params):
    if params is None:
        return None
    present = [
        (field, value)
        for field in MAIN_FUEL_FIELDS
        if (value := getattr(params, field, None)) is not None and value > 0
    ]
    return max(present, key=lambda item: item[1])[0].upper() if present else None
