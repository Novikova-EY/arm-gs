from flask import render_template, request, send_file
from flask_login import login_required

from app.generation.services.modernization_ego_export_services import create_modernization_ego_workbook
from app.generation.services.modernization_ego_services import (
    WORKBOOK_PATH,
    get_modernization_ego_page_data,
)
from . import station_changes_bp


@station_changes_bp.route("/modernization_ego", methods=["GET"])
@login_required
def modernization_ego_list():
    raw_per_page = request.args.get("per_page", "25")
    raw_page = request.args.get("page", "1")
    filters = {
        int(key.removeprefix("column_")): request.args.getlist(key)
        for key in request.args
        if key.startswith("column_") and key.removeprefix("column_").isdigit()
    }
    period_visibility = {
        "medium": request.args.get("period_medium", "1") != "0",
        "long": request.args.get("period_long", "0") == "1",
    }
    show_regions = request.args.get("show_regions", "0") == "1"
    show_pgu = request.args.get("show_pgu", "0") == "1"
    show_totals = request.args.get("show_totals", "0") == "1"
    context = get_modernization_ego_page_data(
        search_query=request.args.get("q", ""),
        column_filters=filters,
        page=raw_page,
        per_page=raw_per_page,
        period_visibility=period_visibility,
    )
    context["period_visibility"] = period_visibility
    context["show_regions"] = show_regions
    context["show_pgu"] = show_pgu
    context["show_totals"] = show_totals
    return render_template("generation/modernization_ego/modernization_ego.html", **context)


@station_changes_bp.route("/modernization_ego/export", methods=["GET"])
@login_required
def modernization_ego_export():
    filters = {
        int(key.removeprefix("column_")): request.args.getlist(key)
        for key in request.args
        if key.startswith("column_") and key.removeprefix("column_").isdigit()
    }
    period_visibility = {
        "medium": request.args.get("period_medium", "1") != "0",
        "long": request.args.get("period_long", "0") == "1",
    }
    show_regions = request.args.get("show_regions", "0") == "1"
    show_pgu = request.args.get("show_pgu", "0") == "1"
    show_totals = request.args.get("show_totals", "0") == "1"
    page_data = get_modernization_ego_page_data(
        search_query=request.args.get("q", ""),
        column_filters=filters,
        page=1,
        per_page="all",
        period_visibility=period_visibility,
    )
    excel_file = create_modernization_ego_workbook(
        page_data,
        show_pgu=show_pgu,
        show_regions=show_regions,
        show_totals=show_totals,
        period_visibility=period_visibility,
    )
    return send_file(
        excel_file,
        as_attachment=True,
        download_name="Модернизация ЕГО.xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


@station_changes_bp.route("/modernization_ego/download", methods=["GET"])
@login_required
def modernization_ego_download():
    return send_file(
        WORKBOOK_PATH,
        as_attachment=True,
        download_name="Модернизация ЕГО.xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
