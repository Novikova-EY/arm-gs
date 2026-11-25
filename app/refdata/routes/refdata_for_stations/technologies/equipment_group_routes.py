"""Маршруты справочника «Типы групп оборудования»."""

from flask import render_template, request, redirect, url_for, flash, send_file, session, current_app
from collections import Counter
import json
from datetime import datetime

from flask_login import login_required, current_user

# Блюпринт
from app.refdata.routes import refdata_bp
from app.refdata.routes.refdata_all_versions_guard import block_all_versions_without_admin

# Формы
from app.refdata.forms.refdata_for_stations.technologies.equipment_group_forms import (
    EquipmentGroupTypeFilterForm, 
    AddEquipmentGroupTypeForm,
)

# Сервисы
from app.refdata.services.refdata_for_stations.stations.station_type_services import station_type_query

from app.common.services.get_services.refdata_for_stations.technologies.technology_availability_get_services import (
    get_technology_availability_list_full, 
)
from app.refdata.models.refdata_for_stations.technologies.equipment_group_model import (
    TECHNOLOGY_BLOCK_TYPES,
    POWER_PLANT_TYPES,
    MAIN_FUEL_TYPES,
)
from app.refdata.services.refdata_for_stations.technologies.equipment_group_services import (
    equipment_group_query,
    get_equipment_group_filter_options,
    get_equipment_group_list,
    EQUIPMENT_GROUP_NO_MATCH_FILTER_VALUE,
    update_equipment_group_service,
    update_equipment_group_all_versions_service,
    add_equipment_group_service,
    add_equipment_group_all_versions_service,
    delete_equipment_group_service,
    export_equipment_group_service, 
)

# Логирование
from app.logs.services.logging_service import log_to_db


def _normalize_filter(value):
    """
    Приводит строковые фильтры к нормальному виду:
    - None, пустая строка и строка 'None' -> None
    - остальные значения возвращаются как строка без пробелов по краям
    """
    if value is None:
        return None
    if isinstance(value, str):
        v = value.strip()
    else:
        v = str(value).strip()
    if v == "" or v.lower() == "none":
        return None
    return v


def _canonicalize_grouped_filter_values(values, options):
    if values is None or EQUIPMENT_GROUP_NO_MATCH_FILTER_VALUE in values:
        return values

    expanded_values = [part for value in values for part in value.split(",")]
    remaining = set(expanded_values)
    canonical_values = []
    for option in options:
        members = set(option.get("values", (option["value"],)))
        if members.intersection(remaining):
            canonical_values.append(option["value"])
            remaining.difference_update(members)

    for value in expanded_values:
        if value in remaining:
            canonical_values.append(value)
            remaining.remove(value)
    return tuple(canonical_values)


def _equipment_group_column_filters(source, options):
    indexes = range(7)
    if any(f"column_{index}" in source for index in indexes):
        filters = {}
        for index in indexes:
            key = f"column_{index}"
            values = source.getlist(key) if key in source else None
            if values and len(values) == 1:
                try:
                    parsed_values = json.loads(values[0])
                except (TypeError, ValueError):
                    parsed_values = None
                if isinstance(parsed_values, list):
                    values = [str(value) for value in parsed_values]
            filters[index] = tuple(values) if values is not None else None
        for index in (2, 6):
            filters[index] = _canonicalize_grouped_filter_values(filters[index], options[index])
        return filters

    legacy_params = (
        "display_order_filter",
        "equipment_group_filter",
        "station_type_filter",
        "technology_block_type_filter",
        "tes_type_filter",
        "main_fuel_type_filter",
        "technology_availability_filter",
    )
    filters = {index: None for index in indexes}
    for index, name in enumerate(legacy_params):
        value = _normalize_filter(source.get(name))
        if value is None:
            continue
        if value == "__empty__":
            filters[index] = ("",)
        elif index == 1:
            matching = tuple(
                option["value"] for option in options[index]
                if value.casefold() in option["label"].casefold()
            )
            filters[index] = matching or (EQUIPMENT_GROUP_NO_MATCH_FILTER_VALUE,)
        elif index in (2, 6) and not value.isdigit():
            matching = tuple(
                option["value"] for option in options[index]
                if value.casefold() in option["label"].casefold()
            )
            filters[index] = matching or (EQUIPMENT_GROUP_NO_MATCH_FILTER_VALUE,)
        else:
            filters[index] = (value,)
    for index in (2, 6):
        filters[index] = _canonicalize_grouped_filter_values(filters[index], options[index])
    return filters


def _equipment_group_column_filter_url_params(column_filters):
    return {
        f"column_{index}": list(values)
        for index, values in (column_filters or {}).items()
        if values is not None
    }


@refdata_bp.route("/equipment_group", methods=["GET", "POST"])
@login_required
def equipment_group_list():
    """Маршрут для отображения списка типов групп оборудования."""

    user = session.get('username', 'Неизвестный пользователь')
    log_to_db(
        user, 
        "Открыта страница типов групп оборудования", 
        entity_type="equipment_group")
    
    # Создание формы
    form = EquipmentGroupTypeFilterForm()
    equipment_group_filter_options = get_equipment_group_filter_options()
    column_filters = _equipment_group_column_filters(request.args, equipment_group_filter_options)

    # Получение параметров запроса
    page                            = request.args.get("page", 1, type=int)
    per_page                        = request.args.get("per_page", 25, type=int)
    sort_by                         = request.args.get("sort_by", "display_order")
    sort_dir                        = request.args.get("sort_dir", "asc")
    equipment_group_filter          = _normalize_filter(request.args.get("equipment_group_filter"))
    station_type_filter          = _normalize_filter(request.args.get("station_type_filter"))
    technology_availability_filter  = _normalize_filter(request.args.get("technology_availability_filter"))
    display_order_filter            = _normalize_filter(request.args.get("display_order_filter"))
    technology_block_type_filter   = _normalize_filter(request.args.get("technology_block_type_filter"))

    if request.method == "POST":       
        # Обновление параметров из формы
        page                            = request.form.get("page", 1, type=int)
        per_page                        = request.form.get("per_page", 25, type=int)
        sort_by                         = request.form.get("sort_by", "display_order")
        sort_dir                        = request.form.get("sort_dir", "asc")
        equipment_group_filter          = _normalize_filter(request.form.get("equipment_group_filter"))
        station_type_filter          = _normalize_filter(request.form.get("station_type_filter"))
        technology_availability_filter  = _normalize_filter(request.form.get("technology_availability_filter"))
        display_order_filter            = _normalize_filter(request.form.get("display_order_filter"))
        technology_block_type_filter   = _normalize_filter(request.form.get("technology_block_type_filter"))
        column_filters = _equipment_group_column_filters(request.form, equipment_group_filter_options)
        
        # Получение данных из формы
        equipment_group_ids             = request.form.getlist("equipment_group_ids[]")
        equipment_group_names           = request.form.getlist("equipment_group_names[]")
        equipment_group_delete          = request.form.getlist("equipment_group_delete[]")
        station_types                = request.form.getlist("station_types[]")
        technology_availabilities        = request.form.getlist("technology_availabilities[]")
        technology_block_types          = request.form.getlist("technology_block_types[]")
        tes_types                       = request.form.getlist("tes_types[]")
        main_fuel_types                 = request.form.getlist("main_fuel_types[]")
        display_orders                  = request.form.getlist("display_orders[]")
        if not technology_block_types:
            technology_block_types = [""] * len(equipment_group_ids)
        if not tes_types:
            tes_types = [""] * len(equipment_group_ids)
        if not main_fuel_types:
            main_fuel_types = [""] * len(equipment_group_ids)
  
        deleted_ids = set()
        # Удаление записей
        if equipment_group_delete:
            try:
                delete_result = delete_equipment_group_service(equipment_group_delete, user)
                deleted_ids = set(delete_result.get("deleted_ids", []))
                if delete_result.get("deleted", 0) > 0:
                    flash("Записи типов групп оборудования успешно удалены.", "success")
                if delete_result.get("blocked"):
                    blocked_names = delete_result.get("blocked_names", [])
                    flash(
                        "Некоторые записи не удалены, так как используются в сборных группах оборудования: "
                        + ", ".join(blocked_names),
                        "warning",
                    )
                if delete_result.get("not_found"):
                    flash(f"Не найдены ID: {delete_result.get('not_found')}", "warning")
                if delete_result.get("invalid"):
                    flash(f"Некорректные ID: {delete_result.get('invalid')}", "warning")
            except Exception:
                flash("Ошибка удаления записей.", "danger")
        # Обновление данных в базе
        try:
            if not equipment_group_ids or not equipment_group_names:
                if not deleted_ids:
                    flash("Данные для обновления отсутствуют.", "info")
                return redirect(url_for("refdata_bp.equipment_group_list", 
                                        page=page, 
                                        per_page=per_page, 
                                        equipment_group_filter=equipment_group_filter,
                                        station_type_filter=station_type_filter,
                                        technology_availability_filter=technology_availability_filter,
                                        display_order_filter=display_order_filter,
                                        technology_block_type_filter=technology_block_type_filter,
                                        sort_by=sort_by, 
                                        sort_dir=sort_dir,
                                        **_equipment_group_column_filter_url_params(column_filters)))
           
           # Формирование данных для обновления
            equipment_group_data = []
            for equipment_group_id, display_order, equipment_group_name, station_type, technology_availability, technology_block_type, tes_type, main_fuel_type in zip(
                equipment_group_ids,
                display_orders,
                equipment_group_names,
                station_types,
                technology_availabilities,
                technology_block_types,
                tes_types,
                main_fuel_types,
            ):
                if equipment_group_id and int(equipment_group_id) in deleted_ids:
                    continue
                try:
                    equipment_group_data.append({
                        "equipment_group_id": int(equipment_group_id) if equipment_group_id else None,
                        "display_order": int(display_order) if display_order and str(display_order).strip() else None,
                        "name": equipment_group_name.strip(),
                        "station_type_id": int(station_type) if station_type else None,
                        "technology_availability_id": int(technology_availability) if technology_availability else None,
                        "technology_block_type": technology_block_type or None,
                        "tes_type": tes_type or None,
                        "main_fuel_type": main_fuel_type or None,
                    })
                except ValueError as e:
                    raise ValueError(
                        (
                            f"Ошибка обработки данных: id={equipment_group_id}, "
                            f"Порядок отображения: {display_order}, "
                            f"Наименование: {equipment_group_name}, "
                            f"Тип станции: {station_type}, "
                            f"Доступность технологии: {technology_availability}. "
                            f"Ошибка: {str(e)}"
                        )
                    )
            
            if not equipment_group_data:
                return redirect(url_for("refdata_bp.equipment_group_list", 
                                        page=page, 
                                        per_page=per_page, 
                                        equipment_group_filter=equipment_group_filter,
                                        station_type_filter=station_type_filter,
                                        technology_availability_filter=technology_availability_filter,
                                        display_order_filter=display_order_filter,
                                        technology_block_type_filter=technology_block_type_filter,
                                        sort_by=sort_by, 
                                        sort_dir=sort_dir,
                                        **_equipment_group_column_filter_url_params(column_filters)))

            # Проверка на дублирующиеся IDs
            ids = [record["equipment_group_id"] for record in equipment_group_data if record["equipment_group_id"] is not None]
            duplicates = [item for item, count in Counter(ids).items() if count > 1]

            if duplicates:
                raise ValueError(f"Обнаружены дублирующиеся ID типов групп оборудования: {duplicates}")

            if request.values.get("all_versions") == "1":
                if block_all_versions_without_admin(current_user):
                    return redirect(url_for("refdata_bp.equipment_group_list",
                                            page=page,
                                            per_page=per_page,
                                            equipment_group_filter=equipment_group_filter,
                                            station_type_filter=station_type_filter,
                                            technology_availability_filter=technology_availability_filter,
                                            display_order_filter=display_order_filter,
                                            technology_block_type_filter=technology_block_type_filter,
                                            sort_by=sort_by,
                                            sort_dir=sort_dir,
                                            **_equipment_group_column_filter_url_params(column_filters)))
                update_equipment_group_all_versions_service(
                    equipment_group_data, user
                )
                flash("Изменения применены во всех версиях БД (по ref_uuid).", "success")
            else:
                update_equipment_group_service(equipment_group_data, user)
                flash("Изменения успешно сохранены.", "success")

        except ValueError as e:
            flash(str(e), "danger")
        except Exception as e:
            current_app.logger.exception("Сохранение типов групп оборудования")
            flash(f"Ошибка сохранения данных: {e}", "danger")

        return redirect(url_for("refdata_bp.equipment_group_list", 
                                page=page, 
                                per_page=per_page, 
                                equipment_group_filter=equipment_group_filter,
                                station_type_filter=station_type_filter,
                                technology_availability_filter=technology_availability_filter,
                                display_order_filter=display_order_filter,
                                technology_block_type_filter=technology_block_type_filter,
                                **_equipment_group_column_filter_url_params(column_filters),
                                sort_by=sort_by, 
                                sort_dir=sort_dir))

    # Получение данных для отображения
    pagination = get_equipment_group_list(
        page,
        per_page,
        equipment_group_filter,
        station_type_filter,
        technology_availability_filter,
        sort_by,
        sort_dir,
        display_order_filter,
        technology_block_type_filter,
        column_filters=column_filters,
    )


    # Подготовка данных для формы
    station_types = station_type_query().all()
    form.station_type.choices = [("", "–"), *((t.id, t.name) for t in station_types)]
    station_type_ids = {station_type_id for station_type_id, _name in form.station_type.choices if station_type_id}
    station_type_by_id = {station_type.id: station_type for station_type in station_types}
    station_type_by_ref_uuid = {
        station_type.ref_uuid: station_type
        for station_type in station_types
        if station_type.ref_uuid
    }
    technology_availabilities = get_technology_availability_list_full()
    form.technology_availability.choices = [(t.id, t.name) for t in technology_availabilities]
    technology_block_type_choices = [
        ("", "–"), *((value, value) for value in TECHNOLOGY_BLOCK_TYPES)
    ]
    tes_type_choices = [("", "–"), *((value, value) for value in POWER_PLANT_TYPES)]
    main_fuel_type_choices = [("", "–"), *((value, value) for value in MAIN_FUEL_TYPES)]

    return render_template(
        "refdata/refdata_for_stations/technologies/equipment_group/equipment_group.html",
        form=form,
        equipment_group_list=pagination.items,
        pagination=pagination,
        station_types=form.station_type.choices,
        station_type_ids=station_type_ids,
        station_type_by_id=station_type_by_id,
        station_type_by_ref_uuid=station_type_by_ref_uuid,
        technology_availabilities=form.technology_availability.choices,
        technology_block_type_choices=technology_block_type_choices,
        tes_type_choices=tes_type_choices,
        main_fuel_type_choices=main_fuel_type_choices,
        equipment_group_filter=equipment_group_filter,
        station_type_filter=station_type_filter,
        technology_availability_filter=technology_availability_filter,
        display_order_filter=display_order_filter,
        technology_block_type_filter=technology_block_type_filter,
        equipment_group_filter_options=equipment_group_filter_options,
        equipment_group_column_filters=column_filters,
        sort_by=sort_by,
        sort_dir=sort_dir,
        per_page=per_page
    )


@refdata_bp.route("/add_equipment_group", methods=["GET", "POST"])
@login_required
def add_equipment_group():
    """ Маршрут для добавления нового типа группы оборудования. """

    user = session.get('username', 'Неизвестный пользователь')
    log_to_db(
        user, 
        "Открыта страница добавления типов групп оборудования", 
        entity_type="equipment_group")

    # Создание формы
    form = AddEquipmentGroupTypeForm()

    # Сохранение текущих фильтров и параметров отображения
    equipment_group_filter_options = get_equipment_group_filter_options()
    column_filters = _equipment_group_column_filters(request.values, equipment_group_filter_options)
    page                = request.values.get("page", 1, type=int)
    per_page            = request.values.get("per_page", 25, type=int)
    sort_by             = request.values.get("sort_by", "display_order")
    sort_dir            = request.values.get("sort_dir", "asc")
    equipment_group_filter = _normalize_filter(request.values.get("equipment_group_filter")) or ""
    station_type_filter = _normalize_filter(request.values.get("station_type_filter")) or ""
    technology_availability_filter = _normalize_filter(request.values.get("technology_availability_filter")) or ""
    display_order_filter = _normalize_filter(request.values.get("display_order_filter"))
    technology_block_type_filter = _normalize_filter(request.values.get("technology_block_type_filter"))

    # Подготовка данных для формы
    station_types = station_type_query().all()
    form.station_type.choices = [("", "–"), *((t.id, t.name) for t in station_types)]
    technology_availabilities = get_technology_availability_list_full()
    form.technology_availability.choices = [(t.id, t.name) for t in technology_availabilities]
    form.technology_block_type.choices = [
        ("", "–"), *((value, value) for value in TECHNOLOGY_BLOCK_TYPES)
    ]

    # Обработка формы
    if request.method == "POST" and form.validate_on_submit():
        try:
            payload = [{
                "name": (form.name.data or "").strip(),
                "station_type_id": form.station_type.data,
                "technology_availability_id": form.technology_availability.data,
                "technology_block_type": form.technology_block_type.data,
                "tes_type": request.form.get("tes_type") or None,
                "main_fuel_type": request.form.get("main_fuel_type") or None,
            }]

            if request.values.get("all_versions") == "1":
                if block_all_versions_without_admin(current_user):
                    return redirect(url_for("refdata_bp.equipment_group_list",
                                            page=page,
                                            per_page=per_page,
                                            equipment_group_filter=equipment_group_filter,
                                            station_type_filter=station_type_filter,
                                            technology_availability_filter=technology_availability_filter,
                                            display_order_filter=display_order_filter,
                                            technology_block_type_filter=technology_block_type_filter,
                                            sort_by=sort_by,
                                            sort_dir=sort_dir,
                                            **_equipment_group_column_filter_url_params(column_filters)))
                add_equipment_group_all_versions_service(payload, user)
                flash("Новая запись добавлена во всех версиях БД (общий ref_uuid).", "success")
            else:
                add_equipment_group_service(payload, user)
                flash("Новая запись успешно добавлена.", "success")

            # Перенаправление на список с сохранением параметров и переходом к новой записи
            total_records = equipment_group_query(
                equipment_group_filter=equipment_group_filter,
                station_type_filter=station_type_filter,
                technology_availability_filter=technology_availability_filter,
                display_order_filter=display_order_filter,
                technology_block_type_filter=technology_block_type_filter,
                column_filters=column_filters,
            ).count()
            last_page = (total_records + per_page - 1) // per_page
            
            # Корректировка текущей страницы, если она больше последней
            page = min(page, last_page)

            return redirect(url_for(
                "refdata_bp.equipment_group_list",
                page=last_page,
                per_page=per_page,
                sort_by=sort_by,
                sort_dir=sort_dir,
                equipment_group_filter=equipment_group_filter,
                station_type_filter=station_type_filter,
                technology_availability_filter=technology_availability_filter,
                display_order_filter=display_order_filter,
                technology_block_type_filter=technology_block_type_filter,
                **_equipment_group_column_filter_url_params(column_filters),
            ))

        except ValueError as e:
             # Логирование и отображение ошибок валидации
            flash(str(e), "danger")
        except Exception as e:
            # Логирование и отображение других ошибок
            current_app.logger.error(f"Ошибка добавления записи: {e}")
            flash("Произошла ошибка при добавлении записи. Попробуйте позже.", "danger")

    # Рендеринг формы
    return render_template(
        "refdata/refdata_for_stations/technologies/equipment_group/equipment_group_add.html",
        page=page,
        per_page=per_page,
        sort_by=sort_by,
        sort_dir=sort_dir,
        form=form,
        tes_type_choices=[("", "–"), *((value, value) for value in POWER_PLANT_TYPES)],
        main_fuel_type_choices=[("", "–"), *((value, value) for value in MAIN_FUEL_TYPES)],
        equipment_group_filter=equipment_group_filter,
        station_type_filter=station_type_filter,
        technology_availability_filter=technology_availability_filter,
        display_order_filter=display_order_filter,
        technology_block_type_filter=technology_block_type_filter,
        equipment_group_column_filters=column_filters,
    )


@refdata_bp.route("/export_equipment_group", methods=["GET"])
@login_required
def export_equipment_group():
    """Маршрут для экспорта типов групп оборудования в Excel."""

    user = session.get('username', 'Неизвестный пользователь')

    sort_by             = request.args.get("sort_by", "display_order")
    sort_dir            = request.args.get("sort_dir", "asc")
    equipment_group_filter    = request.args.get("equipment_group_filter")
    station_type_filter    = request.args.get("station_type_filter")
    technology_availability_filter    = request.args.get("technology_availability_filter")
    display_order_filter              = _normalize_filter(request.args.get("display_order_filter"))
    technology_block_type_filter     = _normalize_filter(request.args.get("technology_block_type_filter"))
    equipment_group_filter_options = get_equipment_group_filter_options()
    column_filters = _equipment_group_column_filters(request.args, equipment_group_filter_options)

    try:
        # Получение данных для экспорта
        excel_data = export_equipment_group_service(
                        user=user,
                        sort_by=sort_by,
                        sort_dir=sort_dir,
                        equipment_group_filter=equipment_group_filter,
                        station_type_filter=station_type_filter,
                        technology_availability_filter=technology_availability_filter,
                        display_order_filter=display_order_filter,
                        technology_block_type_filter=technology_block_type_filter,
                        column_filters=column_filters,
        )

        # Проверка наличия данных
        if excel_data is None or excel_data.getbuffer().nbytes == 0:
            flash("Нет данных для экспорта.", "warning")
            return redirect(url_for("refdata_bp.equipment_group_list",
                                    equipment_group_filter=equipment_group_filter,
                                    station_type_filter=station_type_filter,
                                    technology_availability_filter=technology_availability_filter,
                                    display_order_filter=display_order_filter,
                                    technology_block_type_filter=technology_block_type_filter,
                                    sort_by=sort_by,
                                    sort_dir=sort_dir,
                                    **_equipment_group_column_filter_url_params(column_filters)))
        
        # Формирование имени файла
        filename = f"equipment_group_data_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
        excel_data.seek(0)

        # Возврат файла через send_file
        return send_file(
            excel_data,
            as_attachment=True,
            download_name=filename,
            mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            max_age=0,
        )


    except Exception as e:
        current_app.logger.error(f"Ошибка экспорта: {e}")
        flash("Ошибка экспорта данных. Пожалуйста, попробуйте снова.", "danger")
        return redirect(url_for("refdata_bp.equipment_group_list"))