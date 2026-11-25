from io import BytesIO

from app.generation.services import modernization_ego_services as service


def _power_rows(version_id, values):
    return [
        type("Power", (), {
            "database_version_id": version_id,
            "year_number": year,
            "p_ust": value,
        })()
        for year, value in values.items()
    ]


def _name_rows(version_id, values):
    return [
        type("Name", (), {
            "database_version_id": version_id,
            "year_number": year,
            "name": value,
        })()
        for year, value in values.items()
    ]


def _pgu_component(
    *,
    version_id=7,
    component_id=1,
    pgu_type="ГТ",
    power_change_year=2027,
    no_power_change_year=None,
    powers=None,
    names=None,
):
    if powers is None:
        powers = {2025: "8", 2027: "10"}
    if names is None:
        names = {2025: "ГТ-1", 2026: "ГТ-1", 2028: "ГТ-2"}
    return type("PGUComponent", (), {
        "id": component_id,
        "database_version_id": version_id,
        "machine_number": f"{pgu_type}-{component_id}",
        "machine_name": f"{pgu_type}-{component_id}",
        "tes_machine_type": type("TesMachineType", (), {"name": "ГТУ"})(),
        "pgu_tes_machine_type": type("PGUType", (), {"name": pgu_type})(),
        "pgu_machine_powers": _power_rows(version_id, powers),
        "pgu_machine_names": _name_rows(version_id, names),
        "date_modernization_power_change_expected": power_change_year,
        "date_modernization_no_power_change_expected": no_power_change_year,
    })()


def _machine(
    *,
    version_id=7,
    machine_id=1,
    power_change_year=2027,
    no_power_change_year=None,
    powers=None,
    names=None,
    pgu_components=None,
    tes_machine_type="ПГУ",
    station_type_name=None,
):
    station = type("Station", (), {
        "federal_district": "СЗФО",
        "regional_district": type("RegionalDistrict", (), {"name": "Архангельская область"})(),
        "union_energy_system": "ОЭС Северо-Запада",
        "regional_energy_system": "Энергосистема Архангельской области",
        "energy_system_type": "ЕЭС",
        "name": "Вельская ГТ-ТЭЦ",
        "station_type": (
            type("StationType", (), {"name": station_type_name})()
            if station_type_name
            else None
        ),
    })()
    fuel = type("Fuel", (), {"fuel_type": type("FuelType", (), {"name": "газ"})()})()
    if powers is None:
        powers = {2025: "10", 2027: "12", 2030: "15"}
    if names is None:
        names = {2025: "ПГУ-1", 2026: "ПГУ-1", 2028: "ПГУ-2"}
    if pgu_components is None:
        pgu_components = []
    machine = type("Machine", (), {
        "id": machine_id,
        "database_version_id": version_id,
        "machine_station": station,
        "machine_number": str(machine_id),
        "machine_name": "ПГУ-1",
        "machine_names": _name_rows(version_id, names),
        "machine_powers": _power_rows(version_id, powers),
        "machine_tes_types": [type("MachineTesType", (), {
            "database_version_id": version_id,
            "year_number": 2025,
            "tes_type": type("TesType", (), {"name": "ТЭЦ"})(),
        })()],
        "machine_fuels": [type("MachineFuel", (), {
            "database_version_id": version_id,
            "year_number": 2025,
            "fuel": fuel,
        })()],
        "fuel_so": "Газ СО",
        "tes_machine_type": type("TesMachineType", (), {"name": tes_machine_type})(),
        "pgu_submachines": pgu_components,
        "date_modernization_power_change_expected": power_change_year,
        "date_modernization_no_power_change_expected": no_power_change_year,
    })()
    for component in pgu_components:
        component.parent_machine = machine
    return machine


def _page_config():
    return {
        "version_id": 7,
        "current_year": 2025,
        "year_features": {
            2025: "текущий (оценка)",
            2026: "план",
            2027: "план",
            2028: "план",
            2029: "план",
            2030: "план",
        },
        "years": (2025, 2026, 2027, 2028, 2029, 2030),
        "year_labels": {
            2025: "текущий (оценка)",
            2026: "СиПР",
            2027: "СиПР",
            2028: "СиПР",
            2029: "СиПР",
            2030: "СиПР",
        },
        "periods": (
            {"start": 2026, "end": 2030, "label": "2026–2030", "group": "medium"},
            {"start": 2026, "end": 2030, "label": "2026–2030", "group": "long"},
        ),
    }


def test_planning_layout_uses_refdata_period_boundaries_and_six_year_blocks():
    result = service._planning_layout(
        current_year=2024,
        sipr_start=2025,
        sipr_end=2030,
        scheme_end=2042,
    )

    assert result["years"] == tuple(range(2024, 2043))
    assert result["year_labels"][2024] == "текущий (оценка)"
    assert result["year_labels"][2025] == "СиПР"
    assert result["year_labels"][2031] == "Генеральная схема"
    assert [period["label"] for period in result["periods"]] == [
        "2025–2030",
        "2031–2036",
        "2037–2042",
        "2031–2042",
    ]
    assert [period["group"] for period in result["periods"]] == [
        "medium",
        "long",
        "long",
        "long",
    ]
    assert result["periods"][-1]["start"] == 2031
    assert result["periods"][-1]["end"] == 2042


def test_aggregate_machine_rows_split_expected_years_and_map_card_data():
    machine = _machine(
        power_change_year=2027,
        no_power_change_year=2030,
        powers={2025: "10", 2026: "11", 2027: "12", 2028: "13", 2029: "14", 2030: "15"},
        pgu_components=[
            _pgu_component(component_id=1, pgu_type="ГТ", powers={2025: "6", 2027: "7"}),
            _pgu_component(component_id=2, pgu_type="ПТ", powers={2025: "4", 2027: "5"}),
        ],
    )
    rows = service._machine_rows(
        [machine],
        version_id=7,
        current_year=2025,
        year_features=_page_config()["year_features"],
        years=(2025, 2026, 2027, 2028, 2029, 2030),
        periods=({"start": 2026, "end": 2030},),
    )

    assert len(rows) == 2
    first, second = rows
    assert first["cells"][:10] == (
        "С изменением мощности",
        "СЗФО",
        "Архангельская область",
        "ОЭС Северо-Запада",
        "Энергосистема Архангельской области",
        "Вельская ГТ-ТЭЦ",
        "1",
        "ПГУ-1",
        "ПГУ-2",
        "10",
    )
    assert first["cells"][10:18] == ("1", "6", "4", "10", "2", "2027", "ТЭЦ", "ПГУ")
    assert second["cells"][0] == "Без изменения мощности"
    assert second["cells"][14:16] == ("5", "2030")
    assert first["cells"][18:20] == ("газ", "Газ СО")
    assert first["cells"][20:26] == ("", "", "12", "", "", "")
    assert first["cells"][26] == first["cells"][22] == "12"
    assert second["cells"][26] == second["cells"][25] == "15"


def test_period_total_matches_power_displayed_in_the_modernization_year():
    powers = {year: "65" for year in range(2025, 2032)}
    machine = _machine(power_change_year=2026, powers=powers, tes_machine_type="ГТУ")

    row = service._machine_rows(
        [machine],
        version_id=7,
        current_year=2025,
        year_features=_page_config()["year_features"],
        years=tuple(range(2025, 2032)),
        periods=({"start": 2026, "end": 2031, "label": "2026–2031", "group": "medium"},),
    )[0]["cells"]

    assert row[21] == "65"
    assert row[22:27] == ("", "", "", "", "")
    assert row[27] == "65"


def test_hydropower_station_type_is_shown_in_the_tes_type_column():
    machine = _machine(station_type_name="ГЭС")

    rows = service._machine_rows(
        [machine],
        version_id=7,
        current_year=2025,
        year_features=_page_config()["year_features"],
        years=(2025,),
        periods=(),
    )

    assert rows[0]["cells"][16] == "ГЭС"


def test_zero_delta_is_displayed_as_a_dash_for_non_hydropower_stations():
    machine = _machine(
        power_change_year=2027,
        powers={2025: "10", 2027: "10"},
        tes_machine_type="ГТУ",
    )

    row = service._machine_rows(
        [machine],
        version_id=7,
        current_year=2025,
        year_features=_page_config()["year_features"],
        years=(2025, 2027),
        periods=(),
    )[0]["cells"]

    assert row[14] == "–"


def test_zero_delta_hydropower_uses_dashes_and_only_shows_modernization_year_power():
    machine = _machine(
        power_change_year=2027,
        powers={2025: "10", 2026: "11", 2027: "10", 2028: "13"},
        tes_machine_type="ГТУ",
        station_type_name="ГЭС",
    )

    row = service._machine_rows(
        [machine],
        version_id=7,
        current_year=2025,
        year_features=_page_config()["year_features"],
        years=(2025, 2026, 2027, 2028),
        periods=(),
    )[0]["cells"]

    assert row[10:14] == ("–", "–", "–", "–")
    assert row[14] == "–"
    assert row[16] == "ГЭС"
    assert row[17:19] == ("–", "–")
    assert row[20:24] == ("", "", "10", "")


def test_pgu_capacity_columns_sum_components_on_the_aggregate_card():
    machine = _machine(
        pgu_components=[
            _pgu_component(component_id=1, pgu_type="ГТ", powers={2025: "174"}),
            _pgu_component(component_id=2, pgu_type="ГТ", powers={2025: "80"}),
            _pgu_component(component_id=3, pgu_type="ПТ", powers={2025: "73"}),
        ],
    )
    rows = service._machine_rows(
        [machine],
        version_id=7,
        current_year=2025,
        year_features=_page_config()["year_features"],
        years=(2025,),
        periods=(),
    )

    assert rows[0]["cells"][10:14] == ("2", "254", "73", "327")


def test_non_pgu_machine_has_zero_pgu_capacity_columns():
    machine = _machine(pgu_components=[], tes_machine_type="ПСУ")
    rows = service._machine_rows(
        [machine],
        version_id=7,
        current_year=2025,
        year_features=_page_config()["year_features"],
        years=(2025,),
        periods=(),
    )

    assert rows[0]["cells"][10:14] == ("0", "0", "0", "0")


def test_hydropower_pgu_component_uses_dashes_for_inapplicable_columns():
    parent = _machine(station_type_name="ГЭС")
    component = _pgu_component(component_id=2, pgu_type="ГТ")
    component.parent_machine = parent

    row = service._pgu_component_rows(
        [component],
        version_id=7,
        current_year=2025,
        year_features=_page_config()["year_features"],
        years=(2025, 2027),
        periods=(),
    )[0]["cells"]

    assert row[10:14] == ("–", "–", "–", "–")
    assert row[16] == "ГЭС"
    assert row[17:19] == ("–", "–")
    assert row[20:22] == ("", "10")


def test_pgu_component_cards_are_rows_instead_of_the_parent_pgu_card(monkeypatch):
    machine = _machine(machine_id=1)
    component = _pgu_component(component_id=2, pgu_type="ГТ", power_change_year=2027)
    component.parent_machine = machine
    monkeypatch.setattr(service, "_get_page_configuration", _page_config)
    monkeypatch.setattr(service, "_load_machines", lambda version_id: [machine])
    monkeypatch.setattr(service, "_load_pgu_components", lambda version_id: [component])

    result = service.get_modernization_ego_page_data(per_page="all")

    assert result["total_count"] == 1
    assert len(result["rows"]) == 1
    assert result["rows"][0]["cells"][6] == "ГТ-2"
    assert result["rows"][0]["cells"][10:14] == ("1", "8", "0", "8")
    assert "machine_id" not in result["rows"][0]
    assert result["rows"][0]["pgu_machine_id"] == component.id


def test_regional_totals_follow_the_end_of_each_region_block_across_pages(monkeypatch):
    machines = [
        _machine(machine_id=index, tes_machine_type="ГТУ")
        for index in range(1, 13)
    ]
    region_names = ["Архангельская область"] * 11 + ["Вологодская область"]
    for machine, region_name in zip(machines, region_names):
        machine.machine_station.regional_district = type(
            "RegionalDistrict", (), {"name": region_name}
        )()

    monkeypatch.setattr(service, "_get_page_configuration", _page_config)
    monkeypatch.setattr(service, "_load_machines", lambda version_id: machines)
    monkeypatch.setattr(service, "_load_pgu_components", lambda version_id: [])

    first_page = service.get_modernization_ego_page_data(page=1, per_page=10)
    second_page = service.get_modernization_ego_page_data(page=2, per_page=10)

    assert len(first_page["rows"]) == 10
    assert first_page["rows"][0]["cells"][2] == "Архангельская область"
    assert "summary_rows_after" not in first_page["rows"][-1]
    assert [row["cells"][2] for row in second_page["rows"]] == [
        "Архангельская область",
        "Вологодская область",
    ]
    assert [row["level"] for row in second_page["rows"][0]["summary_rows_after"]] == ["region"]
    assert second_page["rows"][0]["summary_rows_after"][0]["count"] == 11
    assert [row["level"] for row in second_page["rows"][1]["summary_rows_after"]] == [
        "region", "regional-system", "union", "type",
    ]
    second_row = second_page["rows"][1]
    assert [summary["label"] for summary in second_row["summary_rows_after"]] == [
        "Вологодская область", second_row["cells"][4], second_row["cells"][3], "ЕЭС",
    ]
    assert second_page["rows"][1]["summary_rows_after"][0]["count"] == 1
    assert second_page["last_item"] == second_page["total_count"]


def test_pgu_component_type_is_shown_with_gt_or_pt_in_parent_type_column():
    parent = _machine(machine_id=1)
    components = [
        _pgu_component(component_id=1, pgu_type="ГТ"),
        _pgu_component(component_id=2, pgu_type="ПТ"),
    ]
    for component in components:
        component.parent_machine = parent

    rows = service._pgu_component_rows(
        components,
        version_id=7,
        current_year=2025,
        year_features=_page_config()["year_features"],
        years=(2025,),
        periods=(),
    )

    assert [row["cells"][17] for row in rows] == ["ПГУ (ГТ)", "ПГУ (ПТ)"]


def test_pgu_parent_without_components_is_not_listed_but_other_machine_is(monkeypatch):
    pgu_parent = _machine(machine_id=1)
    other_machine = _machine(machine_id=2, tes_machine_type="ГТУ")
    monkeypatch.setattr(service, "_get_page_configuration", _page_config)
    monkeypatch.setattr(service, "_load_machines", lambda version_id: [pgu_parent, other_machine])
    monkeypatch.setattr(service, "_load_pgu_components", lambda version_id: [])

    result = service.get_modernization_ego_page_data(per_page="all")

    assert result["total_count"] == 1
    assert result["rows"][0]["machine_id"] == other_machine.id


def test_database_rows_filter_and_paginate_with_active_column_filters(monkeypatch):
    machines = [
        _machine(machine_id=1, tes_machine_type="ГТУ"),
        _machine(
            machine_id=2,
            power_change_year=None,
            no_power_change_year=2028,
            powers={2025: "10", 2028: "10"},
            tes_machine_type="ГТУ",
        ),
    ]
    monkeypatch.setattr(service, "_get_page_configuration", _page_config)
    monkeypatch.setattr(service, "_load_machines", lambda version_id: machines)
    monkeypatch.setattr(service, "_load_pgu_components", lambda version_id: [])

    result = service.get_modernization_ego_page_data(
        search_query="Вельская",
        column_filters={0: ["Без изменения мощности"], 1: ["СЗФО"], 23: ["10"]},
        page=1,
        per_page=10,
    )

    assert result["total_count"] == 1
    assert result["rows"][0]["cells"][0] == "Без изменения мощности"
    assert "number" not in result["rows"][0]
    assert result["headers"][:5] == (
        "С изм/без изм",
        "ФО",
        "Субъект РФ",
        "ОЭС",
        "Региональная энергосистема",
    )
    assert result["headers"][16:19] == ("Тип ТЭС/ГЭС", "Тип агрегата ТЭС", "Тип топлива")
    assert result["headers"][20:26] == tuple(f"{year} г. ({'текущий (оценка)' if year == 2025 else 'СиПР'})" for year in range(2025, 2031))
    assert len(result["filter_columns"]) == len(result["headers"])
    assert [
        column["label"]
        for column in result["filter_columns"]
        if column["header_group"] == "ПГУ"
    ] == ["ГТ, шт", "ГТ, МВт", "ПСУ, МВт", "Всего"]
    assert result["filter_columns"][0]["label"] == "С изм/без изм"
    assert result["filter_columns"][23]["options"] == [
        {"value": "", "label": "(Пустые)"},
        {"value": "10", "label": "10"},
    ]
    assert result["filter_columns"][-2]["period_group"] == "medium"
    assert result["filter_columns"][-1]["period_group"] == "long"
    assert result["filter_columns"][-1]["is_final_total"] is True
    assert result["has_active_filters"] is True


def test_period_visibility_only_keeps_rows_with_values_in_a_visible_period(monkeypatch):
    config = _page_config()
    config["periods"] = (
        {"start": 2026, "end": 2027, "label": "2026–2027", "group": "medium"},
        {"start": 2028, "end": 2030, "label": "2028–2030", "group": "long"},
    )
    machines = [
        _machine(machine_id=1, power_change_year=2026, powers={2025: "10", 2026: "12"}, tes_machine_type="ГТУ"),
        _machine(machine_id=2, power_change_year=2028, powers={2025: "10", 2028: "15"}, tes_machine_type="ГТУ"),
        _machine(machine_id=3, power_change_year=2025, powers={2025: "10"}, tes_machine_type="ГТУ"),
    ]
    monkeypatch.setattr(service, "_get_page_configuration", lambda: config)
    monkeypatch.setattr(service, "_load_machines", lambda version_id: machines)
    monkeypatch.setattr(service, "_load_pgu_components", lambda version_id: [])

    def machine_ids(period_visibility):
        result = service.get_modernization_ego_page_data(
            period_visibility=period_visibility,
            per_page="all",
        )
        return {row["machine_id"] for row in result["rows"]}

    assert machine_ids({"medium": True, "long": False}) == {1}
    assert machine_ids({"medium": False, "long": True}) == {2}
    assert machine_ids({"medium": True, "long": True}) == {1, 2}
    assert machine_ids({"medium": False, "long": False}) == {1, 2, 3}


def test_filter_options_cover_full_selection_even_when_current_page_is_filtered_and_paginated(monkeypatch):
    machines = [
        _machine(
            machine_id=index,
            tes_machine_type="ГТУ",
            powers={2025: "10", 2026: str(index * 5), 2027: str(index * 5 + 1)},
        )
        for index in range(1, 12)
    ]
    monkeypatch.setattr(service, "_get_page_configuration", _page_config)
    monkeypatch.setattr(service, "_load_machines", lambda version_id: machines)
    monkeypatch.setattr(service, "_load_pgu_components", lambda version_id: [])

    filtered = service.get_modernization_ego_page_data(
        column_filters={0: ["С изменением мощности"]},
        page=1,
        per_page=10,
    )
    reset = service.get_modernization_ego_page_data(page=1, per_page=10)

    assert filtered["total_count"] == 11
    assert len(filtered["rows"]) == 10
    assert {option["value"] for option in filtered["filter_columns"][6]["options"]} == {
        str(index) for index in range(1, 12)
    }
    assert {option["value"] for option in filtered["filter_columns"][-1]["options"]} == {
        str(index * 5 + 1) for index in range(1, 12)
    }
    assert filtered["filter_columns"][6]["options"] == reset["filter_columns"][6]["options"]
    assert filtered["filter_columns"][-1]["options"] == reset["filter_columns"][-1]["options"]


def test_filter_options_are_sorted_unique_and_cover_rows_beyond_the_current_page(monkeypatch):
    station_names = [
        "Яблоко", "прочее", " Альфа ", "ПРОЧЕЕ", "Бета", "Вектор",
        "Гамма", "Дельта", "Ежевика", "Жук", "Зебра", "Кедр",
    ]
    machines = []
    for machine_id, name in enumerate(station_names, start=1):
        machine = _machine(machine_id=machine_id, tes_machine_type="ГТУ")
        machine.machine_station.name = name
        machines.append(machine)

    monkeypatch.setattr(service, "_get_page_configuration", _page_config)
    monkeypatch.setattr(service, "_load_machines", lambda version_id: machines)
    monkeypatch.setattr(service, "_load_pgu_components", lambda version_id: [])

    result = service.get_modernization_ego_page_data(page=1, per_page=10)
    options = result["filter_columns"][5]["options"]

    assert len(result["rows"]) == 10
    assert [option["label"] for option in options] == [
        "Альфа", "Бета", "Вектор", "Гамма", "Дельта", "Ежевика",
        "Жук", "Зебра", "Кедр", "ПРОЧЕЕ", "Яблоко",
    ]
    assert [option["value"] for option in options] == [
        "альфа", "бета", "вектор", "гамма", "дельта", "ежевика",
        "жук", "зебра", "кедр", "прочее", "яблоко",
    ]

    filtered = service.get_modernization_ego_page_data(
        column_filters={5: [" прочее "]},
        page=1,
        per_page=10,
    )
    assert filtered["total_count"] == 2


def test_column_filters_match_selected_values_and_allow_empty_values():
    rows = [
        {"cells": ("ТЭЦ", "", "ОЭС-1")},
        {"cells": ("КЭС", "", "ОЭС-2")},
        {"cells": ("ДЭС", "уголь", "ОЭС-1")},
    ]

    result = service._filter_rows(
        rows,
        search_query="",
        column_filters=(("ТЭЦ", "КЭС"), ("",), None),
    )

    assert result == rows[:2]


def test_modernization_rows_sort_by_oes_order_then_es_station_and_machine_number():
    machines = []
    for machine_id, oes_order, oes_name, es_name, station_name, machine_number in (
        (1, 2, "ОЭС Альфа", "ЭС А", "Станция А", "1"),
        (2, 1, "ОЭС Бета", "ЭС Б", "Станция Б", "1"),
        (3, 1, "ОЭС Бета", "ЭС А", "Станция Б", "10"),
        (4, 1, "ОЭС Бета", "ЭС А", "Станция А", "10"),
        (5, 1, "ОЭС Бета", "ЭС А", "Станция А", "2"),
    ):
        machine = _machine(machine_id=machine_id)
        station = machine.machine_station
        station.name = station_name
        station.union_energy_system = oes_name
        station.regional_energy_system = es_name
        station.regional_energy_system_obj = type("RegionalEnergySystem", (), {
            "name": es_name,
            "union_energy_system": type("UnionEnergySystem", (), {
                "name": oes_name,
                "display_order": oes_order,
            })(),
        })()
        machine.machine_number = machine_number
        machines.append(machine)

    rows = service._machine_rows(
        machines,
        version_id=7,
        current_year=2025,
        year_features=_page_config()["year_features"],
        years=(2025,),
        periods=(),
    )
    rows.sort(key=lambda row: row["_sort_key"])

    assert [(row["cells"][3], row["cells"][4], row["cells"][5], row["cells"][6]) for row in rows] == [
        ("ОЭС Бета", "ЭС А", "Станция А", "2"),
        ("ОЭС Бета", "ЭС А", "Станция А", "10"),
        ("ОЭС Бета", "ЭС А", "Станция Б", "10"),
        ("ОЭС Бета", "ЭС Б", "Станция Б", "1"),
        ("ОЭС Альфа", "ЭС А", "Станция А", "1"),
    ]


def test_regional_summary_deduplicates_events_and_prefers_aggregate_pgu_cards():
    aggregate = _machine(machine_id=1, no_power_change_year=2028)
    second = _machine(machine_id=2, powers={2025: "20", 2027: "22"})
    component = _pgu_component(component_id=3, powers={2025: "8", 2027: "9"})
    component.parent_machine = aggregate
    component_station = type("RegionalDistrict", (), {"id": 10, "name": "Архангельская область"})()
    aggregate.machine_station.regional_district = component_station
    second.machine_station.regional_district = component_station

    machine_rows = service._machine_rows(
        [aggregate, second],
        version_id=7,
        current_year=2025,
        year_features=_page_config()["year_features"],
        years=(2025, 2026, 2027, 2028),
        periods=({"start": 2026, "end": 2028, "label": "2026–2028", "group": "long"},),
    )
    component_rows = service._pgu_component_rows(
        [component],
        version_id=7,
        current_year=2025,
        year_features=_page_config()["year_features"],
        years=(2025, 2026, 2027, 2028),
        periods=({"start": 2026, "end": 2028, "label": "2026–2028", "group": "long"},),
    )
    headers = service.STATIC_HEADERS + tuple(f"{year} г." for year in range(2025, 2029)) + ("Итого 2026–2028",)

    summary = service._regional_summary(
        machine_rows + component_rows,
        headers=headers,
        years=(2025, 2026, 2027, 2028),
        periods=({"start": 2026, "end": 2028, "label": "2026–2028", "group": "long"},),
    )

    assert summary["has_rows"] is True
    assert summary["rows"] == []
    expected_values = ("30", "0", "0", "0", "0", "4", "0", "0", "34", "0", "34")
    assert summary["regional_energy_system_rows"] == [{
        "key": ("ЕЭС", ("name", "Энергосистема Архангельской области")),
        "name": "Энергосистема Архангельской области",
        "system_type": "ЕЭС",
        "count": 2,
        "values": expected_values,
        "subject_count": 1,
    }]
    assert summary["union_rows"] == [{
        "name": "ОЭС Северо-Запада",
        "system_type": "ЕЭС",
        "count": 2,
        "values": expected_values,
    }]
    assert summary["energy_system_type_rows"] == [{
        "name": "ЕЭС",
        "count": 2,
        "values": expected_values,
    }]
    assert summary["total"] == {"count": 2, "values": expected_values}
    assert summary["has_russia_total"] is True
    assert summary["year_column_start"] == len(service.STATIC_HEADERS)
    assert summary["year_column_end"] == len(service.STATIC_HEADERS) + 4
    assert summary["columns"][-1]["is_total"] is True
    assert summary["columns"][-1]["period_group"] == "long"
    assert summary["columns"][-1]["is_final_total"] is True


def test_regional_summary_counts_equipment_once_but_sums_all_modernization_events():
    machine = _machine(
        machine_id=1,
        power_change_year=2027,
        no_power_change_year=2028,
        powers={2025: "10", 2027: "12", 2028: "10"},
    )
    years = (2025, 2026, 2027, 2028)
    periods = ({"start": 2026, "end": 2028, "label": "2026–2028", "group": "long"},)
    rows = service._machine_rows(
        [machine],
        version_id=7,
        current_year=2025,
        year_features=_page_config()["year_features"],
        years=years,
        periods=periods,
    )
    headers = service.STATIC_HEADERS + tuple(f"{year} г." for year in years) + ("Итого 2026–2028",)

    summary = service._regional_summary(rows, headers=headers, years=years, periods=periods)

    regional_system_total = summary["regional_energy_system_rows"][0]
    assert len(rows) == 2
    assert regional_system_total["count"] == 1
    assert regional_system_total["values"] == ("10", "0", "0", "0", "0", "2", "0", "0", "12", "10", "22")


def test_pgu_summary_sums_distinct_events_without_double_counting_component_capacity():
    parent = _machine(machine_id=1)
    component = _pgu_component(
        component_id=2,
        pgu_type="ГТ",
        power_change_year=2027,
        no_power_change_year=2028,
        powers={2025: "8", 2027: "9", 2028: "8"},
    )
    component.parent_machine = parent
    years = (2025, 2026, 2027, 2028)
    periods = ({"start": 2026, "end": 2028, "label": "2026–2028", "group": "long"},)
    rows = service._pgu_component_rows(
        [component],
        version_id=7,
        current_year=2025,
        year_features=_page_config()["year_features"],
        years=years,
        periods=periods,
    )
    headers = service.STATIC_HEADERS + tuple(f"{year} г." for year in years) + ("Итого 2026–2028",)

    summary = service._regional_summary(rows, headers=headers, years=years, periods=periods)

    total = summary["regional_energy_system_rows"][0]
    assert len(rows) == 2
    assert total["count"] == 1
    assert total["values"] == ("8", "1", "8", "0", "8", "1", "0", "0", "9", "8", "17")


def test_subject_totals_are_shown_only_when_regional_system_has_multiple_subjects(monkeypatch):
    multi_subject_machine = _machine(machine_id=1, tes_machine_type="ГТУ")
    single_subject_machine = _machine(machine_id=2, tes_machine_type="ГТУ")
    for machine, region, regional_system_id, subject_names in (
        (multi_subject_machine, "Регион А", 101, ("Регион А", "Регион Б")),
        (single_subject_machine, "Регион В", 102, ("Регион В",)),
    ):
        station = machine.machine_station
        station.regional_district.name = region
        station.id_regional_energy_system = regional_system_id
        station.regional_energy_system = f"РЭС {regional_system_id}"
        station.regional_energy_system_obj = type("RegionalEnergySystem", (), {
            "id": regional_system_id,
            "name": f"РЭС {regional_system_id}",
            "regional_districts": [
                type("RegionalDistrict", (), {"id": index, "name": name})()
                for index, name in enumerate(subject_names, start=1)
            ],
        })()

    monkeypatch.setattr(service, "_get_page_configuration", _page_config)
    monkeypatch.setattr(service, "_load_machines", lambda version_id: [multi_subject_machine, single_subject_machine])
    monkeypatch.setattr(service, "_load_pgu_components", lambda version_id: [])

    result = service.get_modernization_ego_page_data(per_page="all")
    rows_by_system = {
        row["cells"][4]: row
        for row in result["rows"]
    }

    assert rows_by_system["РЭС 101"]["summary_rows_after"][0]["level"] == "region"
    assert [row["level"] for row in rows_by_system["РЭС 101"]["summary_rows_after"]] == [
        "region", "regional-system",
    ]
    assert [row["level"] for row in rows_by_system["РЭС 102"]["summary_rows_after"]] == [
        "regional-system", "union", "type",
    ]
    assert [row["label"] for row in rows_by_system["РЭС 101"]["summary_rows_after"]] == [
        "Регион А", "РЭС 101",
    ]
    assert [row["label"] for row in rows_by_system["РЭС 102"]["summary_rows_after"]] == [
        "РЭС 102", "ОЭС Северо-Запада", "ЕЭС",
    ]


def test_russia_total_equals_ees_plus_tites_and_totals_follow_the_hierarchy(monkeypatch):
    machines = [
        _machine(machine_id=1, tes_machine_type="ГТУ", power_change_year=2026, powers={2025: "10", 2026: "15"}),
        _machine(machine_id=2, tes_machine_type="ГТУ", power_change_year=2026, powers={2025: "20", 2026: "25"}),
        _machine(machine_id=3, tes_machine_type="ГТУ", power_change_year=2026, powers={2025: "30", 2026: "35"}),
    ]
    for machine, region, union_system in zip(
        machines,
        ("Регион ЕЭС 1", "Регион ЕЭС 2", "Регион ТИТЭС"),
        ("ОЭС Северо-Запада", "ОЭС Сибири", "ОЭС Дальнего Востока"),
    ):
        machine.machine_station.regional_district = type(
            "RegionalDistrict", (), {"name": region}
        )()
        machine.machine_station.union_energy_system = union_system
    machines[2].machine_station.energy_system_type = "ТИТЭС"

    monkeypatch.setattr(service, "_get_page_configuration", _page_config)
    monkeypatch.setattr(service, "_load_machines", lambda version_id: machines)
    monkeypatch.setattr(service, "_load_pgu_components", lambda version_id: [])

    result = service.get_modernization_ego_page_data(per_page="all")
    summary = result["regional_summary"]
    ees, tites = summary["energy_system_type_rows"]

    assert [row["name"] for row in summary["union_rows"]] == [
        "ОЭС Северо-Запада", "ОЭС Сибири", "ОЭС Дальнего Востока",
    ]
    assert sum(int(row["values"][0]) for row in summary["union_rows"]) == 60
    assert [row["level"] for row in result["rows"][0]["summary_rows_after"]] == ["region", "union"]
    assert [row["level"] for row in result["rows"][1]["summary_rows_after"]] == [
        "region", "regional-system", "union", "type",
    ]
    assert ees["name"] == "ЕЭС"
    assert tites["name"] == "ТИТЭС"
    assert summary["total"]["count"] == ees["count"] + tites["count"]
    assert summary["total"]["values"] == tuple(
        service._format_number(service._to_decimal(ees["values"][index]) + service._to_decimal(tites["values"][index]))
        for index in range(len(ees["values"]))
    )
    assert summary["total"]["values"][0] == "60"


def test_invalid_page_size_and_page_are_normalized(monkeypatch):
    monkeypatch.setattr(service, "_get_page_configuration", _page_config)
    monkeypatch.setattr(
        service,
        "_load_machines",
        lambda version_id: [
            _machine(machine_id=index, tes_machine_type="ГТУ")
            for index in range(1, 32)
        ],
    )
    monkeypatch.setattr(service, "_load_pgu_components", lambda version_id: [])

    result = service.get_modernization_ego_page_data(page=500, per_page="3")

    assert result["per_page"] == 25
    assert result["total_pages"] == 2
    assert result["page"] == 2
    assert len(result["rows"]) == 6
    assert result["first_item"] == 26


def test_modernization_ego_routes_are_registered(app, client, monkeypatch):
    from app.generation.routes.station_changes import station_changes_bp
    from app.generation.routes.station_changes import modernization_ego_routes as routes

    app.register_blueprint(station_changes_bp, url_prefix="/generation/station_changes")
    service_calls = []
    workbook_arguments = {}

    def capture_page_arguments(**kwargs):
        service_calls.append(kwargs)
        return {}

    def capture_workbook(page_data, **kwargs):
        workbook_arguments.update(kwargs)
        return BytesIO(b"PK")

    monkeypatch.setattr(routes, "get_modernization_ego_page_data", capture_page_arguments)
    monkeypatch.setattr(routes, "create_modernization_ego_workbook", capture_workbook)
    rendered_context = {}

    def capture_template_context(template_name, **context):
        rendered_context.update(context)
        return "rendered"

    monkeypatch.setattr(routes, "render_template", capture_template_context)
    page = client.get("/generation/station_changes/modernization_ego?period_long=1&show_regions=1&show_pgu=1&show_totals=1")
    download = client.get("/generation/station_changes/modernization_ego/download")
    export = client.get(
        "/generation/station_changes/modernization_ego/export?column_4=РЭС+А&column_4=РЭС+Б"
        "&period_medium=0&period_long=1&show_regions=1&show_pgu=1&show_totals=1"
        "&page=4&per_page=25&q=пример"
    )

    assert page.status_code == 200
    assert rendered_context["period_visibility"] == {"medium": True, "long": True}
    assert service_calls[0]["period_visibility"] == {"medium": True, "long": True}
    assert rendered_context["show_regions"] is True
    assert rendered_context["show_pgu"] is True
    assert rendered_context["show_totals"] is True
    assert service_calls[0]["search_query"] == ""
    assert service_calls[1] == {
        "search_query": "пример",
        "column_filters": {4: ["РЭС А", "РЭС Б"]},
        "page": 1,
        "per_page": "all",
        "period_visibility": {"medium": False, "long": True},
    }
    assert workbook_arguments == {
        "show_pgu": True,
        "show_regions": True,
        "show_totals": True,
        "period_visibility": {"medium": False, "long": True},
    }
    assert download.status_code == 200
    assert download.mimetype == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    assert export.status_code == 200
    assert export.mimetype == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    assert "filename*=UTF-8''" in export.headers["Content-Disposition"]
    assert export.headers["Content-Disposition"].endswith(".xlsx")
