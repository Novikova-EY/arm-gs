from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

from app.generation.services.station_services.pgu_filter_services import (
    filter_pgu_components,
    should_aggregate_pgu_parent_power,
    should_display_pgu_parent,
)
from app.generation.services.station_services.station_services import (
    assign_machine_powers_by_year,
)


def test_component_filter_hides_parent_unless_parent_type_is_selected():
    assert not should_display_pgu_parent(7, [], [3])
    assert should_display_pgu_parent(7, ["7"], [3])
    assert should_display_pgu_parent(7, [], [])


def test_component_filter_keeps_only_selected_pgu_parts():
    gt = SimpleNamespace(id_pgu_tes_machine_type=3)
    pt = SimpleNamespace(id_pgu_tes_machine_type=4)

    assert filter_pgu_components([gt, pt], ["3"]) == [gt]
    assert filter_pgu_components([gt, pt], []) == [gt, pt]


def test_component_only_rows_do_not_gain_hidden_power_rowspans():
    template = Path(
        "app/templates/generation/stations/_pgu_components_only_rows.html"
    ).read_text(encoding="utf-8")
    page_logic = Path(
        "app/static/js/generation/stations/station_page_logic.js"
    ).read_text(encoding="utf-8")

    assert 'data-rowspan-no-power-extras="true"' in template
    assert 'data-extra-row-machine-count="{{ machine.group_extra_row_machine_count or 0 }}"' in template
    assert "td.getAttribute('data-rowspan-no-power-extras') === 'true'" in page_logic
    assert "cell.getAttribute('data-extra-row-machine-count')" in page_logic


def test_parent_power_is_used_only_when_parent_and_component_filters_are_selected():
    assert should_aggregate_pgu_parent_power(
        {"tes_machine_type_filter": [7], "pgu_tes_machine_type_filter": [3]}
    )
    assert not should_aggregate_pgu_parent_power(
        {"tes_machine_type_filter": [], "pgu_tes_machine_type_filter": [3]}
    )
    assert not should_aggregate_pgu_parent_power(
        {"tes_machine_type_filter": [7], "pgu_tes_machine_type_filter": []}
    )


def test_component_only_station_power_sums_only_selected_components():
    machine = SimpleNamespace(
        machine_powers=[
            SimpleNamespace(
                id=1,
                year_number=2026,
                p_ust=Decimal("100"),
                p_ogr=Decimal("90"),
                p_rasp=Decimal("80"),
            )
        ],
        pgu_components_only=True,
        pgu_machines=[
            SimpleNamespace(powers_by_year={2026: {"p_ust": Decimal("25")}}),
            SimpleNamespace(powers_by_year={2026: {"p_ust": Decimal("35")}}),
        ],
    )

    assign_machine_powers_by_year(machine, 2026, 2026, rounding_digits=1)

    assert machine.powers_by_year == {
        2026: {"p_ust": Decimal("60"), "p_ogr": None, "p_rasp": None}
    }


def test_component_only_station_power_accepts_decimal_year_map_values():
    machine = SimpleNamespace(
        machine_powers=[],
        pgu_components_only=True,
        pgu_machines=[
            SimpleNamespace(powers_by_year={2026: Decimal("25")}),
            SimpleNamespace(powers_by_year={2026: Decimal("35")}),
            SimpleNamespace(powers_by_year={2025: Decimal("100")}),
        ],
    )

    assign_machine_powers_by_year(machine, 2026, 2026, rounding_digits=1)

    assert machine.powers_by_year == {
        2026: {"p_ust": Decimal("60"), "p_ogr": None, "p_rasp": None}
    }


def test_parent_mode_keeps_parent_power_in_station_totals():
    machine = SimpleNamespace(
        machine_powers=[
            SimpleNamespace(
                id=1,
                year_number=2026,
                p_ust=Decimal("100"),
                p_ogr=Decimal("90"),
                p_rasp=Decimal("80"),
            )
        ],
        pgu_components_only=False,
        pgu_machines=[SimpleNamespace(powers_by_year={2026: {"p_ust": Decimal("25")}})],
    )

    assign_machine_powers_by_year(machine, 2026, 2026, rounding_digits=1)

    assert machine.powers_by_year[2026] == {
        "p_ust": Decimal("100"),
        "p_ogr": Decimal("90"),
        "p_rasp": Decimal("80"),
    }
