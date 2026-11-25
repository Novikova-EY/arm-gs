from app.logs.services.logging_service import log_to_db


def log_territory_cell_change(username, *, version_id, zone_label, sheet_label, row_label,
                              field, old_value, new_value, year=None, row_key=None, record_id=None):
    old_text = "" if old_value is None else str(old_value)
    new_text = "" if new_value is None else str(new_value)
    if old_text == new_text:
        return

    details = f"Версия БД {version_id}"
    if record_id is not None:
        details += f"; запись {record_id}"
    details += f"; энергозона {zone_label}; вкладка {sheet_label}; показатель {row_label}"
    if row_key is not None:
        details += f" (строка {row_key})"
    details += f"; поле {field}"
    if year is not None:
        details += f"; год {year}"
    details += f": {old_text} -> {new_text}"
    log_to_db(username, "Изменена ячейка исходных данных по территориям",
              details, entity_type="rational_structure")
