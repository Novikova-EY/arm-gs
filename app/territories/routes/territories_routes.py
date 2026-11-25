# -*- coding: utf-8 -*-
from flask import render_template
from flask_login import login_required

from app.territories.routes.territories_bp import territories_bp
from app.territories.services.territories_start_services import (
    build_territories_start_context,
)


@territories_bp.route("", strict_slashes=False)
@login_required
def territories_start():
    return render_template(
        "territories/territories_start.html",
        **build_territories_start_context(),
    )
