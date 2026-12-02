"""Страница и выгрузки tesfuel_info."""
from __future__ import annotations

from datetime import datetime
import json

from flask import Response, abort, current_app, render_template, request, send_file
from flask_login import login_required

from . import fuel_bp


def _tesfuel_info_document(database_version_id: int | None = None):
    from app.common.services.database_version_filter import get_current_db_version_id
    from app.fuel.models.fue_equipment_group_extra_fuel_param_model import (
        EquipmentGroupExtraFuelParam,
    )
    from app.fuel.services.tesfuel_info_services import build_tesfuel_info_document
    from app.fuel.services.totals_summary.fuel_totals_summary_services import (
        _load_fuel_param_rows,
        resolve_rounding_digits,
    )
    from app.generation.services.station_services.generation_year_filter_services import (
        resolve_year_range_from_args_or_buffer,
    )
    from app.common.services.get_services.energy_systems.energy_system_type_get_services import (
        get_energy_system_type_map,
    )
    from app.fuel.services.equipment_groups.composite_hierarchy_enrich_services import (
        resolve_composite_parents_by_numb,
        territorial_ids_for_equipment_group,
    )
    from app.fuel.services.equipment_groups.composite_station_semantics import (
        fuel_param_row_participates,
    )

    start_year, end_year, _ = resolve_year_range_from_args_or_buffer(request.args)
    rounding_digits = resolve_rounding_digits(
        request.args.get("rounding_digits"), default=1
    )
    current_version_id = (
        database_version_id
        if database_version_id is not None
        else get_current_db_version_id()
    )
    energy_system_names = get_energy_system_type_map(current_version_id)
    ees_type_ids = {
        int(type_id)
        for type_id, name in energy_system_names.items()
        if name and "ЕЭС" in str(name).upper()
    }

    fuel_rows = _load_fuel_param_rows(
        start_year,
        end_year,
        database_version_id=current_version_id,
    )
    parent_by_numb = resolve_composite_parents_by_numb(
        fuel_rows, database_version_id=current_version_id
    )
    eligible_group_years: set[tuple[int, int]] = set()
    for equipment_group, param in fuel_rows:
        if not fuel_param_row_participates(param):
            continue
        est_id, _ues_id, _res_id = territorial_ids_for_equipment_group(
            equipment_group, parent_by_numb
        )
        if est_id not in ees_type_ids:
            continue
        group_id = getattr(equipment_group, "id", None)
        year = getattr(param, "year_number", None)
        if group_id is not None and year is not None:
            eligible_group_years.add((int(group_id), int(year)))

    extra_rows = []
    if eligible_group_years:
        group_ids = sorted({group_id for group_id, _year in eligible_group_years})
        extra_query = EquipmentGroupExtraFuelParam.query.filter(
            EquipmentGroupExtraFuelParam.equipment_group_id.in_(group_ids),
            EquipmentGroupExtraFuelParam.year_number >= start_year,
            EquipmentGroupExtraFuelParam.year_number <= end_year,
        )
        if current_version_id is not None:
            extra_query = extra_query.filter(
                EquipmentGroupExtraFuelParam.database_version_id == current_version_id
            )
        else:
            extra_query = extra_query.filter(
                EquipmentGroupExtraFuelParam.database_version_id.is_(None)
            )
        extra_rows = [
            row
            for row in extra_query.all()
            if (row.equipment_group_id, row.year_number) in eligible_group_years
        ]

    document = build_tesfuel_info_document(
        start_year=start_year,
        end_year=end_year,
        fuel_rows=fuel_rows,
        extra_rows=extra_rows,
        ees_type_ids=ees_type_ids,
        database_version_id=current_version_id,
        rounding_digits=rounding_digits,
    )
    return document, start_year, end_year, rounding_digits


def _requested_database_version_id() -> int | None:
    from app.common.services.database_version_filter import get_current_db_version_id

    raw_version_id = request.args.get("database_version")
    if raw_version_id is None or not raw_version_id.strip():
        return get_current_db_version_id()
    try:
        version_id = int(raw_version_id)
    except (TypeError, ValueError):
        abort(400, "Некорректный database_version.")

    from app.api.services.database_versions_api_services import (
        UnknownDatabaseVersionError,
        ensure_database_version_exists,
    )

    try:
        return ensure_database_version_exists(version_id)
    except UnknownDatabaseVersionError:
        abort(404, "Версия базы данных не найдена.")


_PREVIEW_FIELD_PREFIXES = (
    ("Производство эл. энергии на ТЭС, млн кВт∙ч ", ""),
    ("Отпуск тепловой энергии от ТЭС и котельных, тыс. Гкал ", ""),
    ("Потребность ТЭС и кот. в топл., тыс. т у.т. ", ""),
    ("Потребность ТЭС и кот. в топл., тыс. % ", "%"),
    ("Потребность ТЭС в орг.топл., тыс. т у.т. ", ""),
    ("Потребность ТЭС в орг.топл., % ", "%"),
    ("Потр. ТЭС в орг.топл. (бас.), тыс. т.у.т. ", ""),
)


def _tesfuel_year_features(version_id: int | None) -> dict[int, str]:
    if not version_id:
        return {}
    from app.common.services.get_services.years.year_feature_services import (
        get_year_feature_dict_for_version,
    )

    return get_year_feature_dict_for_version(version_id)


def _preview_field_label(field: str) -> str:
    is_total = field.endswith(" (всего)")
    if is_total:
        base_label = field.removesuffix(" (всего)")
        base_label = {
            "Производство эл. энергии на ТЭС, млн кВт∙ч": "Выработка эл. энергии ТЭС, млн кВт∙ч",
            "Отпуск тепловой энергии от ТЭС и котельных, тыс. Гкал": "Отпуск тепла ТЭС и котельных, тыс. Гкал",
        }.get(base_label, base_label)
        return f"{base_label}, (всего), в том числе"

    for prefix, unit_suffix in _PREVIEW_FIELD_PREFIXES:
        if field.startswith(prefix):
            category = field[len(prefix):].strip().removeprefix("(").removesuffix(")")
            return f"{category}, {unit_suffix}" if unit_suffix else category
    return field


def _tesfuel_info_table_rows(document: dict) -> list[dict]:
    from app.fuel.services.tesfuel_info_services import FIELD_NAMES

    return [
        {
            "label": "Название зоны для инф.топлива",
            "values": [row["Название зоны для инф.топлива"] for row in document["rows"]],
            "is_total": False,
        },
        *[
            {
                "label": _preview_field_label(field),
                "values": [row.get(field) for row in document["rows"]],
                "is_total": field.endswith(" (всего)"),
            }
            for field in FIELD_NAMES
        ],
        {
            "label": "external_code",
            "values": ["–" for _row in document["rows"]],
            "is_total": False,
        },
    ]


@fuel_bp.route("/tesfuel_info")
@login_required
def tesfuel_info():
    version_id = _requested_database_version_id()
    document, start_year, end_year, rounding_digits = _tesfuel_info_document(version_id)
    year_features = _tesfuel_year_features(version_id)
    table_rows = _tesfuel_info_table_rows(document)
    return render_template(
        "fuel/tesfuel_info/tesfuel_info.html",
        page_title="Потребность ТЭС в топливе",
        table_years=[row["Год"] for row in document["rows"]],
        year_features=year_features,
        table_rows=table_rows,
        start_year=start_year,
        end_year=end_year,
        rounding_digits=rounding_digits,
    )


@fuel_bp.route("/tesfuel_info/export")
@login_required
def tesfuel_info_export():
    version_id = _requested_database_version_id()
    try:
        document, _start_year, _end_year, _rounding_digits = _tesfuel_info_document(
            version_id
        )
        payload = json.dumps(document, ensure_ascii=False, indent=2)
        return Response(
            payload,
            mimetype="application/json; charset=utf-8",
        )
    except Exception:
        current_app.logger.exception("Ошибка экспорта tesfuel_info")
        return Response("Не удалось сформировать JSON-выгрузку.", status=500, mimetype="text/plain; charset=utf-8")


@fuel_bp.route("/tesfuel_info/export.xlsx")
@login_required
def tesfuel_info_export_excel():
    version_id = _requested_database_version_id()
    try:
        from app.fuel.services.tesfuel_info_excel_export_services import (
            build_tesfuel_info_excel,
        )

        document, _start_year, _end_year, _rounding_digits = _tesfuel_info_document(
            version_id
        )
        table_years = [row["Год"] for row in document["rows"]]
        table_rows = _tesfuel_info_table_rows(document)
        year_features = _tesfuel_year_features(version_id)
        workbook_file = build_tesfuel_info_excel(
            table_years,
            table_rows,
            year_features=year_features,
        )
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        return send_file(
            workbook_file,
            as_attachment=True,
            download_name=f"tesfuel_info_{timestamp}.xlsx",
            mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
    except Exception:
        current_app.logger.exception("Ошибка экспорта tesfuel_info в Excel")
        return Response(
            "Не удалось сформировать Excel-выгрузку.",
            status=500,
            mimetype="text/plain; charset=utf-8",
        )
