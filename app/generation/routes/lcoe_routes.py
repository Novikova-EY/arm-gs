from flask import flash, jsonify, redirect, render_template, request, url_for
from flask_login import login_required

from app.generation.routes import generation_bp
from app.generation.services.lcoe_territorial_coefficients import (
    get_lcoe_territorial_coefficient_rows,
    get_lcoe_territorial_filter_options,
    save_lcoe_territorial_coefficient,
    save_lcoe_territorial_coefficients,
)


@generation_bp.route("/lcoe/territorial-coefficients", methods=["GET", "POST"])
@login_required
def lcoe_territorial_coefficients():
    if request.method == "POST":
        payload = request.get_json(silent=True)
        if payload is not None:
            try:
                result = save_lcoe_territorial_coefficient(
                    payload.get("regional_district_id"),
                    payload.get("field"),
                    payload.get("value"),
                )
            except ValueError as exc:
                return jsonify(ok=False, error=str(exc)), 400
            return jsonify(ok=True, **result)

        try:
            save_lcoe_territorial_coefficients(request.form)
        except ValueError as exc:
            flash(str(exc), "danger")
        else:
            flash("Территориальные коэффициенты сохранены.", "success")
            return redirect(url_for("generation_bp.lcoe_territorial_coefficients"))

    coefficient_groups = get_lcoe_territorial_coefficient_rows()
    return render_template(
        "generation/lcoe_territorial_coefficients.html",
        coefficient_groups=coefficient_groups,
        filter_options=get_lcoe_territorial_filter_options(coefficient_groups),
    )
