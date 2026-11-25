"""Plan-year coefficient cells have the same rules in both rendering paths."""
import json
from pathlib import Path
from xml.etree import ElementTree

import pytest
from jinja2 import Environment


SOURCE = Path("app/templates/power_demand/power_demand_summary.html").read_text(encoding="utf-8")


@pytest.mark.parametrize("year", [2026, 2031, 2032, 2043, 2050])
@pytest.mark.parametrize("editable", [True, False])
@pytest.mark.parametrize("model,key", [
    ("UnionEnergySystemDemandParameter", "combined_on_ees"),
    ("RegionalEnergySystemDemandParameter", "combined_on_oes"),
    ("RegionalEnergySystemDemandParameter", "combined_on_ees"),
])
def test_server_plan_k_is_visible_and_only_coefficient_is_editable(year, editable, model, key):
    mw_start = SOURCE.index("{% for _yr in years %}")
    k_start = SOURCE.index("{% for _yr in years %}", mw_start + 1)
    mw_end = SOURCE.index("{% endfor %}", mw_start) + len("{% endfor %}")
    k_end = SOURCE.index("{% endfor %}", k_start) + len("{% endfor %}")
    context = {
        "years": [year], "year_is_plan": {year: True}, "coeff_base_year": 2025,
        "summary_route_variant": "coeff", "active_summary": "oes",
        "can_edit_summary_cells": editable, "_can_edit_cell": editable,
        "_cz_fo_tot": False, "coeff_k_pkey": "coeff_k_" + key,
        "row": {
            "demand_model_name": model, "parameter_key": key,
            "year_values": ["960"], "year_row_ids": [7],
            "year_k_values": ["0,800"], "year_k_full_tooltips": ["0,8"],
            "year_coeff_k_stored": ["0,8"],
            "year_coeff_k_origins": [{"source": "gs10", "value": "0.800000"}],
        },
    }
    template = Environment().from_string(
        "<table><tr>" + SOURCE[mw_start:mw_end] + "</tr><tr>" + SOURCE[k_start:k_end] + "</tr></table>"
    )
    rendered = ElementTree.fromstring(template.render(**context))
    mw, coefficient = rendered.findall("./tr/td")
    assert "summary-plan-empty" not in mw.get("class", [])
    assert mw.find("input") is None
    assert "".join(mw.itertext()).strip() == "960"
    assert "summary-plan-empty" not in coefficient.get("class", [])
    assert coefficient.get("data-pd-medium-k-override") == "1"
    control = coefficient.find("input")
    if editable:
        assert control.get("value") == "0,800"
        assert control.get("data-parameter-key") == "coeff_k_" + key
        assert control.get("data-slice") == str(year)
        assert control.get("data-db-coefficient") == "0,8"
        assert control.get("data-pd-period-managed") == "1"
        assert json.loads(control.get("data-coeff-origin"))["source"] == "gs10"
    else:
        assert control is None
        assert "".join(coefficient.itertext()).strip() == "0,800"
