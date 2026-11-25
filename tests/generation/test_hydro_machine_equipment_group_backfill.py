from pathlib import Path
from types import SimpleNamespace

from app.generation.services.machine_services.machine_services import (
    _can_edit_machine_main_field,
)
from scripts.fill_hydro_machine_equipment_group_types import (
    is_planned_hydro_machine,
)


def test_hydro_machine_is_planned_when_expected_start_has_no_fact() -> None:
    machine = SimpleNamespace(
        date_exploitation_expected=2040,
        date_exploitation_date_expected=None,
        date_exploitation=None,
        date_commission_year=None,
        date_commission_fact=None,
        date_joining_fact=None,
    )

    assert is_planned_hydro_machine(machine)


def test_hydro_machine_can_use_expected_calendar_date_as_plan() -> None:
    machine = SimpleNamespace(
        date_exploitation_expected=None,
        date_exploitation_date_expected="2040-12-31",
        date_exploitation=None,
        date_commission_year=None,
        date_commission_fact=None,
        date_joining_fact=None,
    )

    assert is_planned_hydro_machine(machine)


def test_actual_start_takes_precedence_over_expected_start() -> None:
    machine = SimpleNamespace(
        date_exploitation_expected=2040,
        date_exploitation_date_expected=None,
        date_exploitation=2020,
        date_commission_year=None,
        date_commission_fact=None,
        date_joining_fact=None,
    )

    assert not is_planned_hydro_machine(machine)


def test_machine_without_expected_start_is_not_planned() -> None:
    machine = SimpleNamespace(
        date_exploitation_expected=None,
        date_exploitation_date_expected=" ",
        date_exploitation=None,
        date_commission_year=None,
        date_commission_fact=None,
        date_joining_fact=None,
    )

    assert not is_planned_hydro_machine(machine)


def test_hydro_card_renders_equipment_group_type_as_a_select() -> None:
    partial = (
        Path(__file__).resolve().parents[2]
        / "app"
        / "templates"
        / "generation"
        / "stations"
        / "_machine_equipment_group_type.html"
    ).read_text(encoding="utf-8")

    assert "'гэс'" not in partial.splitlines()[0]
    assert "equipment_group_form.id_equipment_group(class=\"form-select\")" in partial


def test_equipment_group_type_can_be_edited_by_generation_role() -> None:
    assert _can_edit_machine_main_field(
        "id_equipment_group",
        can_edit_fuel=False,
        can_edit_generation=True,
        can_edit_dz_machine=False,
        can_edit_generation_equipment_group=True,
    )


def test_equipment_group_type_remains_restricted_without_hydro_permission() -> None:
    assert not _can_edit_machine_main_field(
        "id_equipment_group",
        can_edit_fuel=False,
        can_edit_generation=True,
        can_edit_dz_machine=False,
    )


def test_equipment_group_type_can_be_edited_by_decentralized_zone_role() -> None:
    assert _can_edit_machine_main_field(
        "id_equipment_group",
        can_edit_fuel=False,
        can_edit_generation=False,
        can_edit_dz_machine=True,
        can_edit_generation_equipment_group=True,
    )


def test_tes_machine_type_remains_fuel_role_only() -> None:
    assert not _can_edit_machine_main_field(
        "id_tes_machine_type",
        can_edit_fuel=False,
        can_edit_generation=True,
        can_edit_dz_machine=False,
    )
