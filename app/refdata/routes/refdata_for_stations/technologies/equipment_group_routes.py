"""Маршруты справочника типов групп оборудования."""

from datetime import datetime
from io import BytesIO

import pandas as pd
from flask import flash, redirect, render_template, request, send_file, session, url_for
from flask_login import current_user, login_required
from flask_wtf import FlaskForm

from app.common.services.get_services.refdata_for_stations.technologies.technology_availability_get_services import (
    get_technology_availability_list_full,
)
from app.refdata.forms.refdata_for_stations.technologies.equipment_group_forms import (
    AddEquipmentGroupTypeForm,
    EquipmentGroupTypeFilterForm,
)
from app.refdata.routes import refdata_bp
from app.refdata.routes.refdata_all_versions_guard import block_all_versions_without_admin
from app.refdata.services.column_filters import filter_refdata_query, paginate_refdata
from app.refdata.services.refdata_for_stations.stations.station_type_services import station_type_query
from app.refdata.services.refdata_for_stations.technologies.equipment_group_identity_services import (
    add_equipment_group_identity_service,
    update_equipment_group_identity_all_versions_service,
    update_equipment_group_identity_service,
)
from app.refdata.models.refdata_for_stations.technologies.equipment_group_model import (
    MAIN_FUEL_TYPES,
    POWER_PLANT_TYPES,
    TECHNOLOGY_BLOCK_TYPES,
)
from app.refdata.services.refdata_for_stations.technologies.equipment_group_services import (
    equipment_group_query,
)
from app.logs.services.logging_service import log_to_db


def _station_choices(form):
    station_types = station_type_query().all()
    form.station_type.choices = [("", "–"), *((item.id, item.name) for item in station_types)]
    return station_types


def _add_equipment_group_form_choices(form):
    groups = equipment_group_query(sort_by="name").all()
    group_names = sorted({group.name for group in groups if group.name}, key=str.casefold)
    form.name.choices = [("", "Выберите тип группы оборудования"), *((name, name) for name in group_names)]
    form.tes_type.choices = [("", "–"), *((value, value) for value in POWER_PLANT_TYPES)]
    form.technology_block_type.choices = [
        ("", "–"), *((value, value) for value in TECHNOLOGY_BLOCK_TYPES)
    ]
    form.main_fuel_type.choices = [("", "–"), *((value, value) for value in MAIN_FUEL_TYPES)]
    availabilities = get_technology_availability_list_full()
    form.technology_availability.choices = [
        ("", "–"),
        *(
            (item.id, item.name)
            for item in availabilities
            if item.name and item.name.strip() != "–"
        ),
    ]


def _add_group_return_target():
    if request.values.get("return_to") == "equipment_group":
        return "equipment_group", url_for("refdata_bp.equipment_group_list")
    return "technology_availability", url_for("refdata_bp.technology_availability_list")


def _list_url(**values):
    return redirect(url_for("refdata_bp.equipment_group_list", **values))


@refdata_bp.route("/equipment_group", methods=["GET", "POST"])
@login_required
def equipment_group_list():
    user = session.get("username", "Неизвестный пользователь")
    log_to_db(user, "Открыта страница типов групп оборудования", entity_type="equipment_group")
    form = EquipmentGroupTypeFilterForm()
    _station_choices(form)

    page = request.values.get("page", 1, type=int)
    per_page = request.values.get("per_page", 25, type=int)
    name_filter = (request.values.get("equipment_group_filter") or "").strip()
    station_filter = (request.values.get("station_type_filter") or "").strip()
    sort_by = request.values.get("sort_by", "display_order")
    sort_dir = request.values.get("sort_dir", "asc")

    if request.method == "POST":
        if not current_user.has_admin:
            flash("Редактирование доступно только администраторам.", "warning")
            return _list_url(page=page, per_page=per_page)
        ids = request.form.getlist("equipment_group_ids[]")
        names = request.form.getlist("equipment_group_names[]")
        station_ids = request.form.getlist("station_types[]")
        display_orders = request.form.getlist("display_orders[]")
        data = []
        for index, (group_id, name, station_id) in enumerate(zip(ids, names, station_ids)):
            data.append({
                "equipment_group_id": group_id,
                "name": name,
                "station_type_id": station_id,
                "display_order": display_orders[index] if index < len(display_orders) else None,
            })
        try:
            if request.form.get("all_versions") == "1":
                if block_all_versions_without_admin(current_user):
                    return _list_url(page=page, per_page=per_page)
                update_equipment_group_identity_all_versions_service(data, user)
                flash("Изменения применены ко всем версиям БД.", "success")
            else:
                update_equipment_group_identity_service(data, user)
                flash("Изменения сохранены.", "success")
        except ValueError as exc:
            flash(str(exc), "danger")
        column_filter_args = {
            key: request.form.getlist(key)
            for key in request.form
            if key.startswith("refdata_column_")
        }
        return _list_url(
            page=page,
            per_page=per_page,
            equipment_group_filter=name_filter,
            station_type_filter=station_filter,
            sort_by=sort_by,
            sort_dir=sort_dir,
            **column_filter_args,
        )

    query = equipment_group_query(
        equipment_group_filter=name_filter or None,
        station_type_filter=station_filter or None,
        sort_by=sort_by,
        sort_dir=sort_dir,
    )
    filter_fields = (
        ("__row_number__", "display_order", "name", "station_type")
        if current_user.has_admin
        else ("display_order", "name", "station_type")
    )
    pagination = paginate_refdata(query, filter_fields, page=page, per_page=per_page)
    page = pagination.page
    per_page = pagination.per_page
    return render_template(
        "refdata/refdata_for_stations/technologies/equipment_group/equipment_group.html",
        form=form,
        equipment_group_list=pagination.items,
        pagination=pagination,
        page=page,
        per_page=per_page,
        sort_by=sort_by,
        sort_dir=sort_dir,
        equipment_group_filter=name_filter,
        station_type_filter=station_filter,
        station_types=form.station_type.choices,
    )


@refdata_bp.route("/add_equipment_group", methods=["GET", "POST"])
@login_required
def add_equipment_group():
    form = AddEquipmentGroupTypeForm()
    _station_choices(form)
    _add_equipment_group_form_choices(form)
    return_to, return_url = _add_group_return_target()
    if request.method == "POST":
        if not current_user.has_admin:
            flash("Добавление доступно только администраторам.", "warning")
            return redirect(return_url)
        if form.validate_on_submit():
            payload = [{
                "name": form.name.data,
                "station_type_id": form.station_type.data,
                "technology_availability_id": form.technology_availability.data,
                "technology_block_type": form.technology_block_type.data,
                "tes_type": form.tes_type.data,
                "main_fuel_type": form.main_fuel_type.data,
            }]
            try:
                all_versions = request.form.get("all_versions") == "1"
                if all_versions and block_all_versions_without_admin(current_user):
                    return redirect(return_url)
                add_equipment_group_identity_service(
                    payload,
                    session.get("username", "Неизвестный пользователь"),
                    all_versions=all_versions,
                )
                flash("Технология добавлена.", "success")
                return redirect(return_url)
            except ValueError as exc:
                flash(str(exc), "danger")
        else:
            flash("Проверьте заполнение полей.", "danger")

    return render_template(
        "refdata/refdata_for_stations/technologies/equipment_group/equipment_group_add.html",
        form=form,
        return_to=return_to,
        return_url=return_url,
    )


@refdata_bp.route("/export_equipment_group", methods=["GET"])
@login_required
def export_equipment_group():
    query = equipment_group_query(
        equipment_group_filter=request.args.get("equipment_group_filter"),
        station_type_filter=request.args.get("station_type_filter"),
        sort_by=request.args.get("sort_by", "display_order"),
        sort_dir=request.args.get("sort_dir", "asc"),
    )
    items = filter_refdata_query(
        query,
        ("__row_number__", "display_order", "name", "station_type"),
    ).all()
    data = [{
        "ID": item.id,
        "ref_uuid": item.ref_uuid,
        "Порядок отображения": item.display_order,
        "Тип группы оборудования": item.name,
        "Тип станции": item.station_type.name if item.station_type else "–",
    } for item in items]
    output = BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        pd.DataFrame(data).to_excel(writer, index=False, sheet_name="Типы групп")
    output.seek(0)
    filename = f"equipment_groups_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
    return send_file(
        output,
        as_attachment=True,
        download_name=filename,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
