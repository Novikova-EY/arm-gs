from types import SimpleNamespace

import pytest

from app.generation.services.machine_services.machine_services import (
    _fill_empty_planned_machine_names_from_display_name,
    _sync_main_machine_name_from_year_names,
)


def _entry(year, name):
    return SimpleNamespace(
        year=SimpleNamespace(data=year),
        year_name=SimpleNamespace(data=name, flags=SimpleNamespace()),
    )


def _sync_name(
    *,
    station_type,
    current_name,
    names,
    features,
    year_start,
    year_end,
    all_year_names=None,
    display_name=None,
    condition_name="планируемый",
    tes_machine_type_name="ПГУ",
):
    main_form = SimpleNamespace(machine_name=SimpleNamespace(data=current_name))
    advanced_form = SimpleNamespace(
        machine_names=SimpleNamespace(
            entries=[_entry(year, name) for year, name in names.items()]
        )
    )
    machine = SimpleNamespace(
        machine_name=current_name,
        display_name=display_name,
        condition_type=SimpleNamespace(name=condition_name),
        tes_machine_type=SimpleNamespace(name=tes_machine_type_name),
    )

    _sync_main_machine_name_from_year_names(
        main_form,
        advanced_form,
        SimpleNamespace(station_type=SimpleNamespace(name=station_type)),
        features,
        year_start,
        year_end,
        machine=machine,
        names_by_year=all_year_names,
    )
    return main_form.machine_name.data


def test_planned_only_machine_uses_name_from_version_end_year():
    assert _sync_name(
        station_type="АЭС",
        current_name="",
        names={2042: "Планируемый энергоблок"},
        features={2023: "факт", 2042: "план"},
        year_start=2023,
        year_end=2042,
    ) == "Планируемый энергоблок"


def test_planned_machine_uses_tes_type_when_names_are_only_placeholders():
    assert _sync_name(
        station_type="АЭС",
        current_name="–",
        names={2022: "–", 2042: ""},
        features={2022: "факт", 2023: "текущий", 2042: "план"},
        year_start=2023,
        year_end=2042,
        tes_machine_type_name="ПГУ",
    ) == "ПГУ"


def test_planned_machine_uses_display_name_when_main_and_year_names_are_empty():
    assert _sync_name(
        station_type="ТЭС",
        current_name="",
        names={2023: "", 2042: ""},
        features={2023: "текущий", 2042: "план"},
        year_start=2023,
        year_end=2042,
        display_name="Т-100/120##",
        tes_machine_type_name="ПСУ",
    ) == "Т-100/120##"


@pytest.mark.parametrize(
    ("condition", "machine_name", "names_by_year", "expected"),
    [
        ("планируемый", "Т-100/120", {}, ["", "Т-100/120", "Т-100/120"]),
        ("планируемый", "Т-100/120", {2042: "Т-100/120##"}, ["", "", "Т-100/120##"]),
        ("планируемый", "Т-100/120", {2035: "Вне диапазона"}, ["", "", ""]),
        ("эксплуатируемый", "Т-100/120", {}, ["", "", ""]),
        ("планируемый", "", {}, ["", "", ""]),
    ],
)
def test_year_name_fallback_uses_station_list_source(
    condition, machine_name, names_by_year, expected
):
    entries = [_entry(year, names_by_year.get(year, "")) for year in (2023, 2041, 2042)]
    advanced_form = SimpleNamespace(machine_names=SimpleNamespace(entries=entries))
    machine = SimpleNamespace(
        condition_type=SimpleNamespace(name=condition),
        machine_name=machine_name,
        tes_machine_type=SimpleNamespace(name="ПСУ"),
        display_name="Название, вычисленное в карточке",
    )

    _fill_empty_planned_machine_names_from_display_name(
        advanced_form,
        machine,
        names_by_year,
        {2023: "текущий", 2041: "план", 2042: "план"},
        2023,
        2042,
    )

    assert [entry.year_name.data for entry in entries] == expected


def test_tes_type_is_not_used_as_a_name_for_a_non_planned_machine():
    assert _sync_name(
        station_type="АЭС",
        current_name="–",
        names={},
        features={2023: "факт", 2042: "план"},
        year_start=2023,
        year_end=2042,
        condition_name="эксплуатируемый",
        tes_machine_type_name="ПГУ",
    ) == "–"


def test_planned_name_can_be_loaded_outside_the_visible_year_range():
    assert _sync_name(
        station_type="АЭС",
        current_name="",
        names={2023: ""},
        all_year_names={2042: "Планируемый энергоблок"},
        features={2023: "факт", 2042: "план"},
        year_start=2023,
        year_end=2042,
    ) == "Планируемый энергоблок"


def test_existing_non_thermal_machine_name_is_not_replaced_by_year_name():
    assert _sync_name(
        station_type="АЭС",
        current_name="Сохраненное название",
        names={2023: "Другое название", 2042: "Планируемое название"},
        features={2023: "факт", 2042: "план"},
        year_start=2023,
        year_end=2042,
    ) == "Сохраненное название"


def test_thermal_machine_name_still_combines_current_and_planned_names():
    assert _sync_name(
        station_type="ТЭС",
        current_name="Старое название",
        names={2023: "Действующий блок", 2042: "Новый блок"},
        features={2023: "факт", 2042: "план"},
        year_start=2023,
        year_end=2042,
    ) == "Действующий блок (Новый блок)"


def test_machine_without_any_year_name_keeps_existing_value():
    assert _sync_name(
        station_type="АЭС",
        current_name="",
        names={},
        features={2023: "факт", 2042: "план"},
        year_start=2023,
        year_end=2042,
        tes_machine_type_name="",
    ) == ""
