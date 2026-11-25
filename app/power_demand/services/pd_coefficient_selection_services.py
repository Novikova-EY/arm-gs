"""Explicit, transactional application of coefficient snapshots to one period."""
from decimal import Decimal

from sqlalchemy import tuple_
from sqlalchemy.exc import SQLAlchemyError

from app.extensions import db
from app.power_demand.models.coefficient_selection_model import PowerDemandCoefficientSelection as Selection
from app.power_demand.services import demand_parameter_services as parameters
from app.power_demand.services.demand_summary_logging import log_pd_summary_cell_change

SOURCES = frozenset({"gs5", "gs10", "gs10trim", "sample", "manual", "individual"})


def coefficient_value(raw):
    if raw in (None, "", "–"):
        return None
    value = parameters.parse_decimal(raw)
    if value is None or not value.is_finite():
        raise ValueError("Некорректный коэффициент.")
    value = parameters.quantize_coeff_k(value)
    if value is None or abs(value) >= Decimal("1e19"):
        raise ValueError("Коэффициент не помещается в допустимый диапазон.")
    return value


def record_coefficient_origin(model_name, row, parameter_key, origin):
    record = Selection.query.filter_by(
        demand_model_name=model_name, demand_row_id=row.id, parameter_key=parameter_key,
    ).first()
    if record is None:
        record = Selection(demand_model_name=model_name, demand_row_id=row.id, parameter_key=parameter_key)
        db.session.add(record)
    record.source = origin["source"]
    record.period = origin["period"]
    record.base_year = origin["base_year"]
    record.coefficient = getattr(row, parameter_key)
    record.applied_by = parameters._username()


def attach_coefficient_origins(rows, years):
    cells = {}
    for row in rows:
        key = row.get("parameter_key", "")
        if not key.startswith("combined_on_"):
            continue
        row["year_coeff_k_origins"] = [None] * len(years)
        for index, row_id in enumerate(row.get("year_row_ids") or []):
            if row_id is not None and index < len(years):
                cells.setdefault((row.get("demand_model_name"), row_id, "coeff_k_" + key), []).append((row, index))
    if not cells:
        return
    records = Selection.query.filter(tuple_(
        Selection.demand_model_name, Selection.demand_row_id, Selection.parameter_key,
    ).in_(list(cells))).all()
    for record in records:
        for row, index in cells[(record.demand_model_name, record.demand_row_id, record.parameter_key)]:
            stored = row.get("year_coeff_k_stored") or []
            current = coefficient_value(stored[index] if index < len(stored) else None)
            if current == record.coefficient:
                row["year_coeff_k_origins"][index] = {
                    "source": record.source, "period": record.period, "base_year": record.base_year,
                    "value": str(record.coefficient) if record.coefficient is not None else "",
                }


def apply_period_coefficients(data, *, base_year):
    """Persist a single row/period, never committing a partial group of years."""
    model_name = str(data.get("demand_model_name") or "")
    parameter_key = str(data.get("parameter_key") or "")
    period = data.get("period")
    source = data.get("source")
    if period not in ("medium", "long") or source not in SOURCES:
        raise ValueError("Неверный период или источник коэффициента.")
    if data.get("base_year") != base_year:
        raise ValueError("Базовый год изменился. Обновите страницу.")
    if not parameter_key.startswith("coeff_k_combined_on_"):
        raise ValueError("Можно применять только коэффициенты совмещенного потребления.")
    model = parameters._summary_demand_model_class(model_name)
    if parameter_key not in model.__table__.columns:
        raise ValueError("У выбранного объекта нет такого коэффициента.")
    parent_fk = data.get("parent_fk_column")
    parent_id = int(data["parent_id"]) if data.get("parent_id") is not None else None
    parameters._validate_summary_parent_binding(model_name, parent_fk, parent_id)
    pvc = parameters._resolve_perimeter_variant_for_save(data.get("perimeter_variant_code"))
    scope = data.get("summary_log_scope")
    if scope not in ("oes", "fo", "ez"):
        raise ValueError("Не указана сводка.")
    entries = data.get("years")
    if not isinstance(entries, list) or not entries or len(entries) > 100:
        raise ValueError("Загрузите годы выбранного периода.")
    if any(not isinstance(entry, dict) or not {"year", "value", "initial"} <= entry.keys()
           or isinstance(entry["year"], bool) or not isinstance(entry["year"], int) for entry in entries):
        raise ValueError("Неверный формат значений по годам.")
    if not isinstance(data.get("replace_individual", False), bool):
        raise ValueError("Некорректный признак замены индивидуальных коэффициентов.")
    coefficient = coefficient_value(data.get("coefficient"))
    if source != "individual" and coefficient is None:
        raise ValueError("У выбранного источника нет коэффициента.")
    entries = list(entries)
    if source != "individual":
        submitted_years = {entry["year"] for entry in entries}
        # Hidden/unloaded years belong to the same period, not to a separate selection.
        for year, feature in (parameters.get_year_feature_dict() or {}).items():
            year = int(year)
            if year <= base_year or (base_year < year <= base_year + 6) != (period == "medium"):
                continue
            if str(feature).strip().lower().replace(" ", "") != "план" or year in submitted_years:
                continue
            if pvc is not parameters._UNSET and not parameters.perimeter_variant_applies_to_year_code(pvc, year):
                continue
            entries.append({"year": year, "value": coefficient, "individual": False})
    version_id = parameters.get_current_version()
    if version_id is None:
        raise ValueError("Не выбрана версия БД.")
    staged = []
    skipped = []
    seen = set()
    try:
        # A stable lock order also covers concurrent applications from another editor.
        for entry in sorted(entries, key=lambda item: int(item["year"])):
            year = int(entry["year"])
            is_medium = base_year < year <= base_year + 6
            if year in seen or year <= base_year or is_medium != (period == "medium"):
                raise ValueError("Год не относится к выбранному периоду.")
            seen.add(year)
            if not parameters._year_number_has_plan_feature(year):
                raise ValueError("Коэффициенты применяются только к плановым годам.")
            individual = entry.get("individual", False)
            if not isinstance(individual, bool):
                raise ValueError("Некорректный признак индивидуального коэффициента.")
            value = coefficient_value(entry.get("value"))
            if not individual and (source == "individual" or value != coefficient):
                raise ValueError("Значение года не соответствует выбранному источнику.")
            row = parameters.find_demand_row_for_summary_slice_resolving_pvc(
                model, parent_fk_column=parent_fk, parent_id=parent_id, is_hist=False,
                year_n=year, database_version_id=version_id, perimeter_variant_code=pvc, reassign_variant=False,
            )
            if row is not None:
                db.session.refresh(row, with_for_update=True)
            current = getattr(row, parameter_key) if row is not None else None
            if "initial" in entry and current != coefficient_value(entry["initial"]):
                raise ValueError(f"Коэффициент за {year} год изменен другим пользователем. Обновите страницу.")
            origin = None if row is None else Selection.query.filter_by(
                demand_model_name=model_name, demand_row_id=row.id, parameter_key=parameter_key,
            ).first()
            protected = current is not None and (
                origin is None or origin.source == "individual" or origin.coefficient != current
            )
            if protected and not individual and not data.get("replace_individual", False):
                skipped.append(year)
                continue
            staged.append((year, value, "individual" if individual else source))
        for year, value, year_source in staged:
            parameters.save_demand_summary_cell(
                model_name, parameter_key, str(value) if value is not None else "",
                rounding_digits=6, slice_key=str(year), parent_fk_column=parent_fk, parent_id=parent_id,
                perimeter_variant_code=data.get("perimeter_variant_code"), summary_log_scope=scope, commit=False,
                coefficient_origin={"source": year_source, "period": period, "base_year": base_year},
            )
        db.session.commit()
    except (ValueError, TypeError, KeyError, SQLAlchemyError):
        db.session.rollback()
        raise
    if staged:
        log_pd_summary_cell_change(
            parameters._username(), scope, database_version_id=version_id,
            detail_chunks=[
                f"Коэффициенты: {model_name}, {parent_fk}={parent_id}, {parameter_key}",
                f"период={period}, источник={source}, вариант={data.get('perimeter_variant_code') or 'основной'}",
                "; ".join(f"{year}: {value if value is not None else 'пусто'} ({year_source})"
                          for year, value, year_source in staged),
            ],
        )
    return {
        "applied_years": [year for year, _, _ in staged], "skipped_years": skipped,
        "values": [{"year": year, "value": str(value) if value is not None else "", "source": year_source}
                   for year, value, year_source in staged],
    }
