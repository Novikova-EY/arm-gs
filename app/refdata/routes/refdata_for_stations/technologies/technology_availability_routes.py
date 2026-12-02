"""Маршруты таблицы доступности технологий и свойств групп оборудования."""

from datetime import datetime

from flask import flash, redirect, render_template, request, send_file, session, url_for
from flask_login import current_user, login_required
from flask_wtf import FlaskForm

from app.common.services.get_services.refdata_for_stations.technologies.technology_availability_get_services import (
    get_technology_availability_list_full,
)
from app.logs.services.logging_service import log_to_db
from app.refdata.routes import refdata_bp
from app.refdata.services.refdata_for_stations.technologies.equipment_group_identity_services import (
    update_equipment_group_identity_service,
)
from app.refdata.services.refdata_for_stations.technologies.equipment_group_technology_services import (
    export_equipment_group_technology_service,
    get_equipment_group_technology_list,
    update_equipment_group_technology_service,
)


@refdata_bp.route("/technology_availability", methods=["GET", "POST"])
@login_required
def technology_availability_list():
    user = session.get("username", "Неизвестный пользователь")
    form = FlaskForm()
    page = request.values.get("page", 1, type=int)
    per_page = request.values.get("per_page", 25, type=int)
    search = (request.values.get("technology_availability_filter") or "").strip()
    column_filters = {
        key: request.values.getlist(key)
        for key in request.values.keys()
        if key.startswith("refdata_column_")
    }

    if request.method == "POST":
        if not current_user.has_admin:
            flash("Редактирование доступно только администраторам.", "warning")
            return redirect(url_for(
                "refdata_bp.technology_availability_list",
                page=page,
                per_page=per_page,
                technology_availability_filter=search,
                **column_filters,
            ))
        group_ids = request.form.getlist("equipment_group_ids[]")
        group_names = request.form.getlist("equipment_group_names[]")
        station_type_ids = request.form.getlist("station_types[]")
        original_group_names = request.form.getlist("original_equipment_group_names[]")
        original_station_type_ids = request.form.getlist("original_station_types[]")
        identities = [
            {
                "equipment_group_id": group_id,
                "name": group_name,
                "station_type_id": station_type_id,
            }
            for group_id, group_name, station_type_id, original_group_name, original_station_type_id
            in zip(
                group_ids,
                group_names,
                station_type_ids,
                original_group_names,
                original_station_type_ids,
            )
            if group_id and (
                (group_name or "").strip() != (original_group_name or "").strip()
                or (station_type_id or "") != (original_station_type_id or "")
            )
        ]
        if identities:
            try:
                update_equipment_group_identity_service(identities, user)
            except ValueError as exc:
                flash(str(exc), "danger")
                return redirect(url_for(
                    "refdata_bp.technology_availability_list",
                    page=page,
                    per_page=per_page,
                    technology_availability_filter=search,
                    **column_filters,
                ))
        ids = request.form.getlist("profile_ids[]")
        display_orders = request.form.getlist("display_orders[]")
        availability_ids = request.form.getlist("technology_availability_ids[]")
        block_types = request.form.getlist("technology_block_types[]")
        tes_types = request.form.getlist("tes_types[]")
        main_fuel_types = request.form.getlist("main_fuel_types[]")
        records = [
            {
                "profile_id": profile_id,
                "display_order": display_order,
                "technology_availability_id": availability_id,
                "technology_block_type": block_type,
                "tes_type": tes_type,
                "main_fuel_type": main_fuel_type,
            }
            for profile_id, display_order, availability_id, block_type, tes_type, main_fuel_type
            in zip(ids, display_orders, availability_ids, block_types, tes_types, main_fuel_types)
        ]
        try:
            update_equipment_group_technology_service(records, user)
            flash("Характеристики технологий сохранены.", "success")
        except ValueError as exc:
            flash(str(exc), "danger")
        except Exception:
            flash("Не удалось сохранить характеристики технологий.", "danger")
        return redirect(url_for(
            "refdata_bp.technology_availability_list",
            page=page,
            per_page=per_page,
            technology_availability_filter=search,
            **column_filters,
        ))

    pagination = get_equipment_group_technology_list(
        page=page,
        per_page=per_page,
        search=search or None,
    )
    availability_order = {"открытая": 0, "закрытая": 1, "–": 2}
    availabilities = sorted(
        get_technology_availability_list_full(),
        key=lambda item: availability_order.get((item.name or "").strip().casefold(), 3),
    )
    equipment_group_names = getattr(pagination, "equipment_group_names", [])
    station_types = getattr(pagination, "station_types", [])
    log_to_db(user, "Открыта таблица доступности технологий", entity_type="technology_availability")
    return render_template(
        "refdata/refdata_for_stations/technologies/technology_availability/technology_availability.html",
        form=form,
        technology_availability_list=pagination.items,
        pagination=pagination,
        technology_availability_filter=search,
        technology_availabilities=availabilities,
        equipment_group_names=equipment_group_names,
        station_types=station_types,
        per_page=per_page,
        page=page,
    )


@refdata_bp.route("/add_technology_availability", methods=["GET", "POST"])
@login_required
def add_technology_availability():
    flash("Значения открытая, закрытая и прочерк заданы системой.", "info")
    return redirect(url_for("refdata_bp.technology_availability_list"))


@refdata_bp.route("/export_technology_availability", methods=["GET"])
@login_required
def export_technology_availability():
    user = session.get("username", "Неизвестный пользователь")
    output = export_equipment_group_technology_service(
        user,
        search=request.args.get("technology_availability_filter"),
    )
    filename = f"technology_availability_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
    return send_file(
        output,
        as_attachment=True,
        download_name=filename,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
