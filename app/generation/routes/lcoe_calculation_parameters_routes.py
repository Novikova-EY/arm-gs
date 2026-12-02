from flask import jsonify, render_template, request, send_file
from flask_login import login_required

from app.generation.routes import generation_bp
from app.generation.services.lcoe_calculation_parameters import (
    get_lcoe_calculation_parameters,
    save_lcoe_calculation_parameter,
)
from app.generation.services.lcoe_calculation_parameters_export_services import (
    export_lcoe_calculation_parameters_to_excel,
)


@generation_bp.route("/lcoe/calculation-parameters/export", methods=["GET"])
@login_required
def export_lcoe_calculation_parameters():
    excel_file = export_lcoe_calculation_parameters_to_excel(get_lcoe_calculation_parameters())
    return send_file(
        excel_file,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        as_attachment=True,
        download_name="Исходные_параметры_LCOE.xlsx",
    )


@generation_bp.route("/lcoe/calculation-parameters", methods=["GET", "POST"])
@login_required
def lcoe_calculation_parameters():
    if request.method == "POST":
        payload = request.get_json(silent=True) or {}
        try:
            result = save_lcoe_calculation_parameter(
                payload.get("source_row"),
                payload.get("source_column"),
                payload.get("value"),
                payload.get("energy_zone_id"),
                payload.get("source_columns"),
                payload.get("power_range"),
            )
        except ValueError as exc:
            return jsonify(ok=False, error=str(exc)), 400
        return jsonify(ok=True, **result)

    return render_template(
        "generation/lcoe_calculation_parameters.html",
        parameters=get_lcoe_calculation_parameters(),
    )
