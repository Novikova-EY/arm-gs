# -*- coding: utf-8 -*-
"""Страница и сохранение суточных графиков."""

from flask import current_app, jsonify, render_template, request
from flask_login import login_required

from app.rational_structure.access import can_edit_rational_structure
from app.rational_structure.routes import rational_structure_module_bp
from app.rational_structure.services.daily_graph_services import (
    daily_graph_export_dataset,
    daily_graphs_page_data,
    ensure_daily_graph_data,
    save_daily_graph_value,
)
from app.extensions import db


@rational_structure_module_bp.route("/daily_graphs", methods=["GET"])
@login_required
def daily_graphs():
    ensure_daily_graph_data()
    db.session.commit()
    return render_template(
        "rational_structure/daily_graphs.html",
        page_title="Суточные графики",
        month_groups=daily_graphs_page_data(),
        can_edit=can_edit_rational_structure(),
    )


@login_required
def daily_graphs_mock_export():
    version_raw = request.args.get("database_version")
    database_version = None
    if version_raw is not None and version_raw.strip():
        try:
            database_version = int(version_raw)
        except ValueError:
            return jsonify(error="Некорректный database_version."), 400
        from app.api.services.database_versions_api_services import (
            UnknownDatabaseVersionError,
            ensure_database_version_exists,
        )
        try:
            ensure_database_version_exists(database_version)
        except UnknownDatabaseVersionError:
            return jsonify(error="unknown_database_version"), 404

    ensure_daily_graph_data()
    db.session.commit()
    response = jsonify(daily_graph_export_dataset(database_version=database_version))
    response.headers["Cache-Control"] = "no-store"
    return response


@rational_structure_module_bp.route("/daily_graphs/value", methods=["PATCH"])
@login_required
def daily_graphs_update_value():
    if not can_edit_rational_structure():
        return jsonify(ok=False, error="Недостаточно прав для редактирования."), 403

    data = request.get_json(silent=True) or {}
    try:
        zone_number = int(data.get("zone_number"))
        month_number = int(data.get("month_number"))
        hour_number = int(data.get("hour_number"))
        value = save_daily_graph_value(
            zone_number,
            month_number,
            hour_number,
            data.get("value"),
        )
    except (TypeError, ValueError) as exc:
        db.session.rollback()
        return jsonify(ok=False, error=str(exc)), 400
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Не удалось сохранить значение суточного графика")
        return jsonify(ok=False, error="Не удалось сохранить значение."), 500
    return jsonify(ok=True, value=format(value, "f"))
