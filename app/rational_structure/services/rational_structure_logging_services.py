import json
from decimal import Decimal

from sqlalchemy import inspect

from app.extensions import db
from app.logs.models.log_model import Log
from app.logs.services.audit_helpers import snapshot_columns, stored_snapshot
from app.logs.services.logging_service import MAX_USERNAME
from app.rational_structure.equipment_types import EQUIPMENT_TYPES
from app.rational_structure.models import EquipmentTechnicalCharacteristic
from app.rational_structure.services.technical_characteristic_columns import BASE_LABELS
from app.rational_structure.services.technical_characteristic_page_services import MATCH_STATUS_LABELS

ENTITY_TYPE = "rational_structure"
CODE_ENTITY_TYPE = "rational_structure_code"
_CONTEXT_FIELDS = {"id", "database_version_id", "equipment_code", "equipment_type", "report_year"}
_FIELD_LABELS = {
    **BASE_LABELS,
    "machine_id": "ID агрегата",
    "pgu_machine_id": "ID составляющей ПГУ",
    "match_status": "Статус сопоставления",
    "match_details": "Подробности сопоставления",
}


def _display(field, value) -> str:
    if value is None or value == "":
        return "не указано"
    if field == "match_status":
        return MATCH_STATUS_LABELS.get(value, value)
    if isinstance(value, Decimal):
        return format(value.normalize(), "f")
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    return str(value)


_MISSING = object()


def _audit_value(value):
    if value is _MISSING:
        return "не указано"
    return json.dumps(value, ensure_ascii=False, default=str)


def _value_changes(before, after, path=""):
    if before == after:
        return
    if isinstance(before, dict) and isinstance(after, dict):
        for key in sorted(before.keys() | after.keys()):
            label = f"{path}.{key}" if path else str(key)
            yield from _value_changes(before.get(key, _MISSING), after.get(key, _MISSING), label)
    elif isinstance(before, list) and isinstance(after, list):
        for index in range(max(len(before), len(after))):
            yield from _value_changes(
                before[index] if index < len(before) else _MISSING,
                after[index] if index < len(after) else _MISSING,
                f"{path}[{index + 1}]",
            )
    else:
        yield f"{path}: {_audit_value(before)} → {_audit_value(after)}"


def queue_rational_change(username, action, *, before, after, version_id, entity_id, context):
    def add_log(details):
        db.session.add(Log(
            username=username[:MAX_USERNAME], action=action,
            details="; ".join(details), entity_type=ENTITY_TYPE,
            entity_id=entity_id, database_version_id=version_id,
        ))

    details = [context]
    size = len(context)
    for change in _value_changes(before, after):
        if len(details) > 1 and size + len(change) > 12_000:
            add_log(details)
            details, size = [context], len(context)
        details.append(change)
        size += len(change) + 2
    if len(details) > 1:
        add_log(details)


def queue_workbook_import(username, workbook, *, data, filename, source_sha256, title):
    previous_data = workbook.data or {}
    previous_source = {"файл": workbook.source_filename, "SHA-256": workbook.source_sha256}
    workbook.data = data
    workbook.source_filename = filename
    workbook.source_sha256 = source_sha256
    db.session.flush()
    for sheet in sorted(previous_data.keys() | data.keys()):
        queue_rational_change(
            username, f"Изменены данные импорта {title}",
            before={"rows": [], **previous_data.get(sheet, {})},
            after={"rows": [], **data.get(sheet, {})},
            version_id=workbook.database_version_id, entity_id=workbook.id,
            context=f"Файл {filename}; лист {sheet}",
        )
    queue_rational_change(
        username, f"Изменен источник импорта {title}",
        before=previous_source, after={"файл": filename, "SHA-256": source_sha256},
        version_id=workbook.database_version_id, entity_id=workbook.id, context=f"Книга {workbook.id}",
    )


def _describe_changes(before, after):
    old_fields, new_fields = before or {}, after or {}
    for field in (old_fields | new_fields):
        if field in _CONTEXT_FIELDS:
            continue
        old, new = old_fields.get(field), new_fields.get(field)
        if old == new:
            continue
        if field == "extra_values":
            old, new = old or {}, new or {}
            for label in sorted(old.keys() | new.keys()):
                if old.get(label) != new.get(label):
                    yield f"{label}: {_display(field, old.get(label))} → {_display(field, new.get(label))}"
        else:
            yield f"{_FIELD_LABELS[field]}: {_display(field, old)} → {_display(field, new)}"


class TechnicalCharacteristicAudit:
    def __init__(self, username: str, source: str):
        self.username = username
        self.source = source
        self.before = {}

    def track(self, row):
        if row not in self.before:
            state = inspect(row)
            self.before[row] = snapshot_columns(state.mapper, row) if state.persistent else None

    def queue_logs(self):
        # Записи журнала и изменения, в том числе в других версиях БД, коммитятся вместе.
        db.session.flush()
        for row, before in self.before.items():
            state = inspect(row)
            after = None if state.deleted or state.transient else snapshot_columns(state.mapper, row)
            if before == after:
                continue
            if after is not None:
                # Типы и точность значений в БД могут отличаться от значений до flush.
                after = stored_snapshot(state.mapper, db.session.connection(), row)
                if before == after:
                    continue
            identity = after if after is not None else before
            details = [f"Источник: {self.source}", f"ID записи={identity['id']}",
                       f"версия БД={identity['database_version_id']}", f"код Техинспекции={identity['equipment_code']}"]
            if isinstance(row, EquipmentTechnicalCharacteristic):
                entity_type = ENTITY_TYPE
                action = "Добавлены" if before is None else "Изменены"
                action += " технические характеристики оборудования"
                details.extend((f"вид={EQUIPMENT_TYPES[identity['equipment_type']]}", f"год={identity['report_year']}"))
            else:
                entity_type = CODE_ENTITY_TYPE
                action = "Добавлена" if before is None else "Удалена" if after is None else "Изменена"
                action += " связь кода Техинспекции"
            details.extend(_describe_changes(before, after))
            db.session.add(Log(
                username=self.username[:MAX_USERNAME], action=action,
                details="; ".join(details), entity_type=entity_type,
                entity_id=identity["id"], database_version_id=identity["database_version_id"],
            ))
