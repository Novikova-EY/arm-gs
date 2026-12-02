# -*- coding: utf-8 -*-
"""Ручная плановая выработка СНЭЭ и ТЭС, ГЭС, ГАЭС всех ОЭС.

СЭС и ВЭС считаются со страницы «Выработка ВИЭ» / карточки станции
и ручным вводом не подменяются.
"""
from __future__ import annotations

import logging
from decimal import Decimal, InvalidOperation

_logger = logging.getLogger(__name__)
from typing import Any

from sqlalchemy.exc import ProgrammingError, OperationalError

from app.common.services.database_version_filter import (
    filter_by_db_version,
    get_current_db_version_id,
)
from app.common.services.help_services import parse_decimal_from_display
from app.common.services.tranzaction_services import _commit_with_retry
from app.energy_balance.models.ee_balance_manual_generation_value_model import (
    EeBalanceManualGenerationValue,
)
from app.energy_balance.services.ee_balance_generation_services import (
    GENERATION_TES_KEY,
    classify_ee_balance_generation_years,
)
from app.energy_balance.services.power_balance_page_services import (
    GROUP_OES,
    get_power_balance_sheet,
    get_power_balance_sheets,
)
from app.extensions import db

__all__ = [
    "MANUAL_PLAN_GENERATION_KEYS",
    "current_ee_balance_generation_years",
    "is_manual_plan_generation_row_key",
    "overlay_manual_generation_inputs",
    "load_ee_balance_manual_generation_inputs",
    "mark_manual_plan_generation_rows",
    "update_ee_balance_manual_generation_value",
]

MANUAL_PLAN_GENERATION_KEYS = frozenset()
READ_ONLY_GENERATION_KEYS = frozenset(
    {
        "generation_aes",
        "generation_ges",
        "generation_gaes",
        "generation_snee",
        "generation_ses_ves",
        "generation_ses",
        "generation_ves",
    }
)
_OES_MANUAL_GENERATION_KEYS = frozenset({GENERATION_TES_KEY})

_tables_ready = False
URAL_WITHOUT_TYUMEN_SLUG = "ural-without-tyumen"
SEVERO_ZAPAD_CENTER_SLUG = "severo-zapad-center"
SEVERO_ZAPAD_SLUG = "severo-zapad"


def _norm_label(raw: Any) -> str:
    return " ".join(str(raw or "").split()).casefold().replace("\u0451", "е")


def is_manual_plan_generation_row_key(key: Any, label: Any = None) -> bool:
    raw = str(key or "").strip()
    if raw in READ_ONLY_GENERATION_KEYS:
        return False
    if raw in MANUAL_PLAN_GENERATION_KEYS:
        return True
    if raw.startswith(("installed_", "available_", "chiim_")):
        return False
    return False


def _is_ural_tyumen_energy_system_sheet(sheet: dict[str, Any]) -> bool:
    if sheet.get("tyumen_energy_system"):
        return True
    if sheet.get("group") != "res":
        return False
    name = _norm_label(
        sheet.get("sheet_name") or (sheet.get("territory") or {}).get("name")
    )
    if not all(token in name for token in ("тюмен", "ханты", "ямало")):
        return False
    parent_slug = str(sheet.get("parent_slug") or "").strip()
    parent = get_power_balance_sheet(parent_slug) if parent_slug else None
    return bool(parent) and parent.get("group") == GROUP_OES and "урал" in _norm_label(
        parent.get("sheet_name")
    )


def _is_severo_zapad_sheet(sheet: dict[str, Any] | None) -> bool:
    if not sheet:
        return False
    if sheet.get("severo_zapad_child") or str(
        sheet.get("parent_slug") or ""
    ).strip() == SEVERO_ZAPAD_SLUG:
        return True
    parent_slug = str(sheet.get("parent_slug") or "").strip()
    parent = get_power_balance_sheet(parent_slug) if parent_slug else None
    parent_name = _norm_label(
        (parent or {}).get("sheet_name") or (parent or {}).get("title")
    )
    return "северо" in parent_name and "запад" in parent_name


def _is_requested_tites_energy_unit_sheet(sheet: dict[str, Any] | None) -> bool:
    if not sheet or sheet.get("group") != "eu":
        return False
    territory = sheet.get("territory") or {}
    if territory.get("kind") != "eu":
        return False
    name = _norm_label(sheet.get("sheet_name") or territory.get("name"))
    return ("чаун" in name and "билибин" in name) or "сахалин" in name


def _is_manual_plan_generation_row_for_sheet(
    slug: Any, key: Any, label: Any = None, *, sheet: dict[str, Any] | None = None
) -> bool:
    row_key = str(key or "").strip()
    if is_manual_plan_generation_row_key(row_key, label):
        return True
    if row_key not in _OES_MANUAL_GENERATION_KEYS:
        return False
    if sheet and sheet.get("manual_generation_enabled"):
        return True
    sheet_slug = str(slug or "").strip()
    if sheet_slug in {URAL_WITHOUT_TYUMEN_SLUG, SEVERO_ZAPAD_CENTER_SLUG}:
        return True
    if sheet is None:
        sheet = get_power_balance_sheet(sheet_slug)
    return bool(sheet) and (
        sheet.get("group") == GROUP_OES
        or sheet.get("layout") == "oes_vostok"
        or _is_ural_tyumen_energy_system_sheet(sheet)
        or _is_severo_zapad_sheet(sheet)
        or _is_requested_tites_energy_unit_sheet(sheet)
    )


def current_ee_balance_generation_years(years: list[int]) -> list[int]:
    """Возвращает только годы с признаком «текущий» из запрошенного периода."""
    from app.common.services.get_services.years.year_feature_services import (
        get_year_feature_dict,
    )

    try:
        features = get_year_feature_dict() or {}
    except Exception:
        _logger.exception("ee balance manual generation: current year lookup failed")
        return []
    current_years: list[int] = []
    for year in years:
        year_int = int(year)
        feature = features.get(year_int, features.get(str(year_int)))
        if _norm_label(feature).startswith("текущий"):
            current_years.append(year_int)
    return current_years


def overlay_manual_generation_inputs(
    generation_inputs: dict[str, dict[str, dict[int, Any]]] | None,
    manual_inputs: dict[str, dict[str, dict[int, Decimal]]] | None,
    *,
    sheets: list[dict[str, Any]],
    plan_years: list[int],
    current_years: list[int] | None = None,
) -> dict[str, dict[str, dict[int, Any]]]:
    """Ручные значения ТЭС перекрывают источник в текущем и плановых годах."""
    result = generation_inputs if generation_inputs is not None else {}
    plan_set = {int(year) for year in plan_years}
    current_set = {int(year) for year in (current_years or [])}
    editable_set = plan_set | current_set
    sheets_by_slug = {sheet["slug"]: sheet for sheet in sheets}
    for slug, sheet in sheets_by_slug.items():
        rows = result.get(slug, {})
        for row_key in _OES_MANUAL_GENERATION_KEYS:
            if not _is_manual_plan_generation_row_for_sheet(slug, row_key, sheet=sheet):
                continue
            if row_key in rows:
                stored_years = (manual_inputs or {}).get(slug, {}).get(row_key, {})
                rows[row_key] = {
                    year: amount
                    for year, amount in rows[row_key].items()
                    if int(year) not in plan_set
                    and not (
                        int(year) in current_set
                        and int(year) in stored_years
                    )
                }
    for slug, rows in (manual_inputs or {}).items():
        if slug not in sheets_by_slug:
            continue
        dest_sheet = result.setdefault(slug, {})
        for row_key, year_map in (rows or {}).items():
            if not _is_manual_plan_generation_row_for_sheet(
                slug, row_key, sheet=sheets_by_slug[slug]
            ):
                continue
            dest_row = dest_sheet.setdefault(row_key, {})
            for year, amount in (year_map or {}).items():
                if int(year) in editable_set:
                    dest_row[int(year)] = amount
    return result


def _ensure_tables() -> None:
    global _tables_ready
    if _tables_ready:
        return
    try:
        bind = db.session.get_bind()
        EeBalanceManualGenerationValue.__table__.create(bind, checkfirst=True)
        _tables_ready = True
    except Exception:
        _logger.exception("ee balance manual generation: table ensure failed")
        pass


def _version_id() -> int | None:
    try:
        raw = get_current_db_version_id()
    except Exception:
        _logger.exception("ee balance manual generation: db version id lookup failed")
        return None
    if raw is None:
        return None
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


def _value_query():
    return filter_by_db_version(
        EeBalanceManualGenerationValue.query, EeBalanceManualGenerationValue
    )


def load_ee_balance_manual_generation_inputs(
    years: list[int],
    sheets: list[dict[str, Any]] | None = None,
) -> dict[str, dict[str, dict[int, Decimal]]]:
    """{sheet_slug: {row_key: {year: value}}} для ручной выработки СНЭЭ и ОЭС."""
    if not years:
        return {}
    _ensure_tables()
    wanted_years = {int(year) for year in years}
    try:
        rows = _value_query().all()
    except (ProgrammingError, OperationalError):
        db.session.rollback()
        return {}
    except Exception:
        _logger.exception("ee balance manual generation: manual values query failed")
        return {}

    if sheets is None:
        sheets = get_power_balance_sheets()
    sheets_by_slug = {sheet["slug"]: sheet for sheet in sheets}
    sheet_by_manual_source_slug = {
        str(sheet["manual_generation_source_slug"]): sheet
        for sheet in sheets
        if sheet.get("manual_generation_source_slug")
    }

    inputs: dict[str, dict[str, dict[int, Decimal]]] = {}
    for row in rows:
        source_slug = str(row.sheet_slug or "")
        row_key = str(row.row_key or "")
        sheet = sheets_by_slug.get(source_slug) or sheet_by_manual_source_slug.get(source_slug)
        if sheet is None:
            continue
        destination_slug = str(sheet["slug"])
        if not _is_manual_plan_generation_row_for_sheet(
            destination_slug, row_key, sheet=sheet
        ):
            continue
        if row.year_number is None or row.value_mln_kvtch is None:
            continue
        try:
            year = int(row.year_number)
        except (TypeError, ValueError):
            continue
        if year not in wanted_years:
            continue
        inputs.setdefault(destination_slug, {}).setdefault(row_key, {})[year] = Decimal(
            str(row.value_mln_kvtch)
        )
    return inputs


def mark_manual_plan_generation_rows(
    tables: dict[str, dict[str, Any]],
    years: list[int] | None,
) -> None:
    """Поля ввода выработки ТЭС в текущем и плановых годах без формулы строки."""
    if not tables or not years:
        return
    try:
        _fact_current, plan_years = classify_ee_balance_generation_years(list(years))
        current_years = current_ee_balance_generation_years(list(years))
    except Exception:
        _logger.exception("ee balance manual generation: generation year classification failed")
        plan_years, current_years = [], []
    editable_years = sorted({int(year) for year in plan_years} | set(current_years))
    if not editable_years:
        return
    for slug, payload in tables.items():
        if (payload.get("sheet") or {}).get("manual_generation_source_slug"):
            continue
        for row in payload.get("rows") or []:
            if row.get("formula"):
                continue
            if not _is_manual_plan_generation_row_for_sheet(
                slug, row.get("key"), row.get("label"), sheet=payload["sheet"]
            ):
                continue
            row["editable_values"] = True
            row["editable_years"] = list(editable_years)
            row["value_save_kind"] = "generation"
            if row.get("key") in _OES_MANUAL_GENERATION_KEYS:
                row.pop("formula_tooltip", None)


def update_ee_balance_manual_generation_value(
    slug: str,
    row_key: str,
    year: int,
    raw_value: Any,
    *,
    user: Any = None,
    sheet_name: str | None = None,
) -> dict[str, Any]:
    slug = str(slug or "").strip()
    if not slug:
        raise ValueError("Не указан лист баланса")
    key = str(row_key or "").strip()
    if key in READ_ONLY_GENERATION_KEYS:
        raise ValueError("Выработка АЭС, ГЭС, ГАЭС, СНЭЭ, СЭС и ВЭС берется со страниц выработки и не редактируется в балансе")
    if not _is_manual_plan_generation_row_for_sheet(slug, key):
        raise ValueError("Ручной ввод в балансе доступен только для выработки ТЭС на листах ОЭС")
    try:
        year_int = int(year)
    except (TypeError, ValueError) as exc:
        raise ValueError("Неверный год") from exc
    _fact_current, plan_years = classify_ee_balance_generation_years([year_int])
    current_years = current_ee_balance_generation_years([year_int])
    if year_int not in set(plan_years) | set(current_years):
        raise ValueError("Ручной ввод доступен только для текущего или планового года")
    try:
        parsed = parse_decimal_from_display(raw_value)
    except InvalidOperation as exc:
        raise ValueError("Неверное число") from exc

    _ensure_tables()
    version_id = _version_id()
    existing = (
        _value_query()
        .filter(
            EeBalanceManualGenerationValue.sheet_slug == slug,
            EeBalanceManualGenerationValue.row_key == key,
            EeBalanceManualGenerationValue.year_number == year_int,
        )
        .one_or_none()
    )
    previous_value = None if existing is None else existing.value_mln_kvtch
    if parsed is None:
        if existing is not None:
            db.session.delete(existing)
            _commit_with_retry()
            _log_manual_generation_change(
                user, sheet_name, slug, key, year_int, previous_value, None
            )
        return {"year": year_int, "row_key": key, "value": None}
    if existing is None:
        existing = EeBalanceManualGenerationValue(
            sheet_slug=slug,
            row_key=key,
            year_number=year_int,
            value_mln_kvtch=parsed,
            database_version_id=version_id,
        )
        db.session.add(existing)
    else:
        existing.value_mln_kvtch = parsed
    _commit_with_retry()
    _log_manual_generation_change(
        user, sheet_name, slug, key, year_int, previous_value, parsed
    )
    return {"year": year_int, "row_key": key, "value": parsed}


def _log_manual_generation_change(
    user: Any,
    sheet_name: str | None,
    slug: str,
    row_key: str,
    year: int,
    old_value: Any,
    new_value: Any,
) -> None:
    from app.energy_balance.services.change_log_services import log_cell_change

    log_cell_change(
        user,
        "Изменения в балансе ЭЭ, ручной ввод выработки",
        f"Строка «{row_key}», {year} г.",
        old_value,
        new_value,
        context=f"Лист: {sheet_name or slug}",
    )
