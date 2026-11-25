from unittest.mock import patch

from werkzeug.datastructures import MultiDict

from app.generation.models.machine.machine_model import Machine
from app.generation.services.station_services import filters_services


def test_relabing_outcome_filter_reads_multiple_values_including_empty():
    args = MultiDict(
        [
            ("relabing_outcome_filter", ""),
            ("relabing_outcome_filter", "замена"),
        ]
    )

    with (
        patch.object(filters_services, "get_filter_start_year", return_value=2020),
        patch.object(filters_services, "get_filter_end_year", return_value=2030),
        patch.object(
            filters_services,
            "_remap_territorial_ids_for_current_version",
            side_effect=lambda _model, ids: ids,
        ),
    ):
        filters = filters_services.extract_filters_from_args(args)

    assert filters["relabing_outcome_filter"] == ["", "замена"]


def test_relabing_outcome_filter_matches_selected_and_unspecified_values():
    condition = filters_services.build_relabing_outcome_filter(
        Machine,
        {"relabing_outcome_filter": ["", "замена"]},
    )

    sql = str(condition.compile(compile_kwargs={"literal_binds": True}))
    assert "замена" in sql
    assert "IS NULL" in sql
    assert "trim(" in sql


def test_outcome_cells_have_independent_rowspans_for_pgu_components():
    from types import SimpleNamespace

    from app.generation.services.station_changes_services.station_changes_services import (
        _annotate_event_type_cells,
    )

    machine = SimpleNamespace(
        relabing_outcome="замена",
        pgu_submachines=[
            SimpleNamespace(id=1, relabing_outcome="окончательный вывод"),
            SimpleNamespace(id=2, relabing_outcome=None),
        ],
    )
    rows = [
        {"pgu_part_id": 1},
        {"pgu_part_id": 1},
        {"pgu_part_id": 1},
        {"pgu_part_id": 2},
        {"pgu_part_id": 2},
        {"pgu_part_id": 2},
    ]

    _annotate_event_type_cells(machine, rows)

    assert [row["event_type_rowspan"] for row in rows] == [3, 0, 0, 3, 0, 0]
    assert rows[0]["event_type_value"] == "окончательный вывод"
    assert rows[3]["event_type_value"] is None


def test_relabing_outcome_filter_includes_pgu_components_and_parent_fallback():
    from app.generation.models.pgu_machine.pgu_machine_model import PGUMachine
    from app.generation.services.station_changes_services.station_changes_services import (
        _build_machine_relabing_outcome_filter,
    )

    condition = _build_machine_relabing_outcome_filter(
        Machine, PGUMachine, ["", "замена"], database_version_id=1
    )
    sql = str(condition.compile(compile_kwargs={"literal_binds": True}))

    assert "relabing_outcome IN ('замена')" in sql
    assert "gs_gen_pgu_machines" in sql
    assert "gs_gen_machines.relabing_outcome" in sql
    assert "IS NULL" in sql


def test_outcome_cell_template_uses_per_group_rowspans():
    from pathlib import Path

    template = Path(
        "app/templates/generation/station_changes/station_changes_rows.html"
    ).read_text(encoding="utf-8")

    assert 'rowspan="{{ _event_type_rowspan }}"' in template
    assert "power_row.event_type_value" in template
