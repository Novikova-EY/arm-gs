from copy import deepcopy
from decimal import Decimal

from sqlalchemy import select
from werkzeug.exceptions import Forbidden

from app.extensions import db
from app.rational_structure.models import TerritoryInput
from app.rational_structure.services.territory_discount_rate_services import save_territory_discount_rate
from app.rational_structure.services.territory_input_services import (
    TERRITORY_DISCOUNT_RATE_ROW_KEY, TERRITORY_INPUT_SHEETS, TERRITORY_LINKED_ROW_KEYS,
    build_territory_input_context, parse_territory_value, territory_calculated_equipment_row_keys,
)


def save_territory_cell(kind, data, version_id, username, *, prices_only=False):
    if kind != "inputs":
        raise ValueError("Тип ячейки больше не поддерживается.")
    if version_id is None or type(data.get("database_version_id")) is not int or data.get("database_version_id") != version_id:
        raise ValueError("Версия БД изменилась. Обновите страницу.")
    raw = data.get("value")
    if not isinstance(raw, str):
        raise ValueError("Ожидается строковое значение ячейки.")
    field = data.get("field")
    if not isinstance(field, str) or not isinstance(data.get("sheet"), str):
        raise ValueError("Неизвестное поле или вкладка.")
    if kind == "inputs":
        zone_id = data.get("energy_zone_id")
        if type(zone_id) is not int:
            raise ValueError("Выберите энергозону.")
        if zone_id == 0:
            if prices_only and data.get("row_key") == TERRITORY_DISCOUNT_RATE_ROW_KEY:
                raise Forbidden()
            result = save_territory_discount_rate(data, version_id, username)
            return dict(result, row_key=TERRITORY_DISCOUNT_RATE_ROW_KEY,
                        row_label="Ставка дисконтирования", sheet_label=TERRITORY_INPUT_SHEETS["years"],
                        zone_label="ЕЭС России")
        if data.get("row_key") == TERRITORY_DISCOUNT_RATE_ROW_KEY:
            raise ValueError("Ставка дисконтирования задается только на вкладке «ЕЭС России».")
        record = db.session.scalar(select(TerritoryInput).where(
            TerritoryInput.database_version_id == version_id, TerritoryInput.energy_zone_id == zone_id,
        ).with_for_update())
        context = build_territory_input_context(version_id, zone_id, sheet=data.get("sheet", "years"))
        row = next((row for row in context["rows"] if row["key"] == data.get("row_key")), None)
        if prices_only and (field != "value" or not row or not row["price_input"]):
            raise Forbidden()
        if row is None or row["section"]:
            raise ValueError("Ячейка недоступна для редактирования.")
        if field == "value" and not row["price_input"] and row["key"] in TERRITORY_LINKED_ROW_KEYS | territory_calculated_equipment_row_keys():
            raise ValueError("Показатель берется из исходной сводки или рассчитывается автоматически.")
        rows = deepcopy(record.rows if record else [
            {key: row[key] for key in ("number", "label", "unit", "note", "section", "values")}
            for row in context["all_rows"]
        ])
        target = rows[int(row["key"])]
        if field == "note":
            if len(raw) > 2000:
                raise ValueError("Примечание длиннее 2000 символов.")
            value = raw.strip()
            old = target["note"]
            target["note"] = value
        elif field == "value":
            year = data.get("year")
            if type(year) is not int or year not in context["years"]:
                raise ValueError("Год отсутствует в таблице.")
            index = context["years"].index(year)
            value = parse_territory_value(raw)
            old = target["values"][index]
            target["values"][index] = value
        else:
            raise ValueError("Неизвестное поле.")
        if record is None:
            record = TerritoryInput(database_version_id=version_id, energy_zone_id=zone_id,
                                    years=list(context["years"]), source_filename="Исходные данные по территориям.xlsx",
                                    created_by=username)
            db.session.add(record)
        record.rows = rows
    record.modified_by = username
    db.session.commit()
    zone = context["selected_zone"]
    return {
        "value": value if value is not None else "",
        "old_value": old,
        "record_id": record.id,
        "row_key": row["key"],
        "row_label": row["label"],
        "sheet_label": TERRITORY_INPUT_SHEETS[data["sheet"]],
        "zone_label": f"{zone.number}: {zone.name}",
    }
