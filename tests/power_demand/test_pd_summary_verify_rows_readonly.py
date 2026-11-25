from pathlib import Path


def test_server_rendered_verification_rows_are_not_editable():
    template = Path(
        "app/templates/power_demand/power_demand_summary.html"
    ).read_text(encoding="utf-8")

    editable_rule = next(
        line
        for line in template.splitlines()
        if "{% set _can_edit_cell =" in line
    )
    assert "not row.get('pd_pd_verify_for_row')" in editable_rule
