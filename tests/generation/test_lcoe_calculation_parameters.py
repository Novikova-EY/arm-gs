import importlib.util
import re
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from app.generation.routes import generation_bp
from app.generation.services import lcoe_calculation_parameters as parameter_service
from app.generation.services.lcoe_calculation_parameters import (
    _DEFAULT_PARAMETERS,
    _MODERNIZATION_DEFAULT_PARAMETERS,
    _display_values_for_parameter_row,
    _equipment_group_columns,
    _format_parameter_display_value,
    save_lcoe_calculation_parameter,
)


class FakeLcoeCalculationParameter:
    database_version_id = SimpleNamespace(is_=lambda value: None)

    def __init__(self, **values):
        self.__dict__.update(values)


EXPECTED_TECHNOLOGY_HEADERS = [
    "АЭС 1200", "АЭС 600", "ГЭС 12", "ГЭС 11", "ГЭС 10",
    "ПГУ-К>150", "ПГУ-К<150", "ГТУ-К", "КЭС_газ>170", "КЭС_газ<170",
    "КЭС_уг>170", "КЭС_уг<170", "ПГУ-Т>150", "ПГУ-Т<150", "ГТУ-Т",
    "ТЭЦ_газ>170", "ТЭЦ_газ<170", "ТЭЦ_уг>170", "ТЭЦ_уг<170", "СЭС", "ВЭС",
]


def test_parameters_match_the_attached_spreadsheet():
    assert [column["label"] for column in _DEFAULT_PARAMETERS["columns"]] == EXPECTED_TECHNOLOGY_HEADERS
    assert [column["key"] for column in _DEFAULT_PARAMETERS["columns"]] == [
        str(key) for key in range(1003, 1024)
    ]
    assert len(_DEFAULT_PARAMETERS["rows"]) == 39

    construction = _DEFAULT_PARAMETERS["rows"][0]
    assert construction["key"] == "1002"
    assert construction["indicator"] == "Продолжительность строительства"
    assert construction["unit"] == "лет"
    assert construction["values"]["1003"] == "12"
    assert construction["values"]["1007"] == "9.5"

    section = next(row for row in _DEFAULT_PARAMETERS["rows"] if row["type"] == "section")
    assert section["key"] == "1024"
    year_one = next(row for row in _DEFAULT_PARAMETERS["rows"] if row["key"] == "1025")
    assert year_one["indicator"] == "1"
    assert year_one["unit"] == ""
    assert year_one["values"]["1003"] == "0.007409212541307328"


def test_outage_parameters_follow_annual_hours_and_pair_across_scenarios():
    outage_indicators = (
        "Вероятность аварийного простоя",
        "Относительная продолжительность планового простоя",
    )
    paired_rows = parameter_service._paired_parameter_rows()
    open_keys = list(paired_rows)
    hours_index = open_keys.index(1006)
    outage_rows = [paired_rows[key] for key in open_keys[hours_index + 1 : hours_index + 3]]

    assert [row["indicator"] for row in outage_rows] == list(outage_indicators)
    assert [row["key"] for row in outage_rows] == ["2053", "2054"]
    for dataset in (_DEFAULT_PARAMETERS, _MODERNIZATION_DEFAULT_PARAMETERS):
        hours_index = next(
            index for index, row in enumerate(dataset["rows"])
            if row.get("indicator") == "Число часов использования установленной мощности"
        )
        assert [
            row["indicator"] for row in dataset["rows"][hours_index + 1 : hours_index + 3]
        ] == list(outage_indicators)


def test_modernization_cost_and_emissions_parameters_follow_outage_rows():
    expected_parameters = (
        ("Удельные затраты на модернизацию (продление ресурса)", "кг/т ут", "1039", "2055"),
        ("Удельные выбросы ПГ на единицу энергии", "г/кВт.ч", "1040", "2056"),
    )
    paired_rows = parameter_service._paired_parameter_rows()
    outage_end_index = list(paired_rows).index(1006) + 3
    added_rows = [paired_rows[key] for key in list(paired_rows)[outage_end_index : outage_end_index + 2]]

    assert [
        (row["indicator"], row["unit"], row["key"])
        for row in added_rows
    ] == [
        (indicator, unit, modernization_key)
        for indicator, unit, _, modernization_key in expected_parameters
    ]
    for dataset in (_DEFAULT_PARAMETERS, _MODERNIZATION_DEFAULT_PARAMETERS):
        hours_index = next(
            index for index, row in enumerate(dataset["rows"])
            if row.get("indicator") == "Число часов использования установленной мощности"
        )
        assert [
            (row["indicator"], row.get("unit"))
            for row in dataset["rows"][hours_index + 3 : hours_index + 5]
        ] == [(indicator, unit) for indicator, unit, _, _ in expected_parameters]


def test_lcoe_parameter_row_keeps_raw_source_values_for_consumers():
    source_row = {
        "key": "1023",
        "values": {"1003": "10"},
        "formats": {"1003": "0"},
    }
    columns = [{
        "key": "41",
        "group_id": 41,
        "availability": "open",
        "source_column": {"key": "1003"},
    }]

    display_values, source_values = _display_values_for_parameter_row(
        source_row,
        "open",
        columns,
        {(1023, 41, None, ""): "23.456"},
        include_source_values=True,
    )

    assert display_values["41"] == "23"
    assert source_values["41"] == "23.456"


def test_values_use_excel_number_formats_and_decimal_separators():
    assert _format_parameter_display_value("81.150864950964", "0") == "81"
    assert _format_parameter_display_value("1.54861111111111", "0.0") == "1,5"
    assert _format_parameter_display_value("0.3096499999999999", "0.00") == "0,31"
    assert _format_parameter_display_value("2.965910481528309", "0.000") == "2,966"
    assert _format_parameter_display_value("0.123456", "0.00000") == "0,12346"
    assert _format_parameter_display_value("0.079072904040404", "0.00%") == "7,91%"
    assert _format_parameter_display_value("1.26", "General") == "1,26"
    assert _format_parameter_display_value("8,8-17,6", "General") == "8,8-17,6"


def test_save_rejects_section_and_unknown_cells_before_database_access():
    with (
        patch.object(parameter_service, "get_current_db_version_id") as get_version,
        pytest.raises(ValueError, match="недоступна для редактирования"),
    ):
        save_lcoe_calculation_parameter("1024", "1003", "изменить заголовок")

    with pytest.raises(ValueError, match="недоступна для редактирования"):
        save_lcoe_calculation_parameter("4", "4", "устаревшая ячейка")
    get_version.assert_not_called()


def test_save_rejects_oversized_values_before_database_access():
    with pytest.raises(ValueError, match="2000 символов"):
        save_lcoe_calculation_parameter("1002", "1003", "x" * 2001)


def test_save_persists_cell_by_equipment_group_id_for_current_database_version():
    query = MagicMock()
    query.filter_by.return_value = query
    query.filter.return_value = query
    query.first.return_value = None
    session = MagicMock()
    group = SimpleNamespace(
        id=41,
        name="СЭС",
        main_fuel_type=None,
        tes_type=None,
        station_type=SimpleNamespace(name="СЭС"),
        technology_availability=SimpleNamespace(name="открытая"),
    )

    FakeLcoeCalculationParameter.query = query
    with (
        patch.object(parameter_service, "LcoeCalculationParameter", FakeLcoeCalculationParameter),
        patch.object(parameter_service, "_parameter_group", return_value=group),
        patch.object(parameter_service, "_source_column_for_group", return_value={"key": "1022"}),
        patch.object(parameter_service, "get_current_db_version_id", return_value=7),
        patch.object(parameter_service, "set_db_version_on_create") as set_version,
        patch.object(parameter_service.db, "session", session),
    ):
        result = save_lcoe_calculation_parameter("1003", "41", "98.25")

    assert result == {"value": "98.25", "display_value": "98"}
    saved = session.add.call_args.args[0]
    assert isinstance(saved, FakeLcoeCalculationParameter)
    assert (saved.source_row, saved.source_column, saved.energy_zone_id, saved.power_range, saved.value) == (
        1003, 41, None, "", "98.25",
    )
    set_version.assert_called_once_with(saved)
    session.commit.assert_called_once_with()


def test_modernization_parameters_match_the_workbook():
    assert len(_MODERNIZATION_DEFAULT_PARAMETERS["columns"]) == 14
    assert _MODERNIZATION_DEFAULT_PARAMETERS["columns"][0]["label"] == "Блок 1200К_газ"

    lifetime = next(
        row for row in _MODERNIZATION_DEFAULT_PARAMETERS["rows"]
        if row.get("indicator") == "Срок эксплуатации"
    )
    assert lifetime["key"] == "2004"
    assert lifetime["unit"] == "лет"
    assert lifetime["values"]["3003"] == "30"

    sections = [row for row in _MODERNIZATION_DEFAULT_PARAMETERS["rows"] if row["type"] == "section"]
    assert len(sections) == 2
    assert "Удельная топливная составляющая" in sections[0]["indicator"]


def test_save_updates_all_equipment_groups_collapsed_to_one_column():
    query = MagicMock()
    query.filter_by.return_value = query
    query.filter.return_value = query
    query.first.return_value = None
    session = MagicMock()

    def nuclear_group(group_id):
        return SimpleNamespace(
            id=group_id,
            name=f"Группа {group_id}",
            main_fuel_type=None,
            tes_type="АЭС-1200",
            station_type=SimpleNamespace(name="АЭС"),
            technology_availability=SimpleNamespace(name="открытая"),
        )

    FakeLcoeCalculationParameter.query = query
    with (
        patch.object(parameter_service, "LcoeCalculationParameter", FakeLcoeCalculationParameter),
        patch.object(parameter_service, "_parameter_group", side_effect=nuclear_group),
        patch.object(parameter_service, "_source_column_for_group", return_value=None),
        patch.object(parameter_service, "get_current_db_version_id", return_value=7),
        patch.object(parameter_service, "set_db_version_on_create"),
        patch.object(parameter_service.db, "session", session),
    ):
        result = save_lcoe_calculation_parameter("1003", "61", "45", source_columns=["61", "62"])

    assert result["value"] == "45"
    assert [call.kwargs["source_column"] for call in query.filter_by.call_args_list] == [61, 62]
    assert [call.kwargs["power_range"] for call in query.filter_by.call_args_list] == ["", ""]
    assert [item.source_column for item in (call.args[0] for call in session.add.call_args_list)] == [61, 62]
    assert all(item.value == "45" for item in (call.args[0] for call in session.add.call_args_list))
    session.commit.assert_called_once_with()


def test_save_persists_pgu_parameter_for_each_power_range():
    query = MagicMock()
    query.filter_by.return_value = query
    query.filter.return_value = query
    query.first.return_value = None
    session = MagicMock()
    group = SimpleNamespace(
        id=71,
        name="ПГУ-КЭС",
        main_fuel_type="Газ",
        tes_type="КЭС",
        station_type=SimpleNamespace(name="ТЭС"),
        technology_availability=SimpleNamespace(name="открытая"),
    )
    FakeLcoeCalculationParameter.query = query

    with (
        patch.object(parameter_service, "LcoeCalculationParameter", FakeLcoeCalculationParameter),
        patch.object(parameter_service, "_parameter_group", return_value=group),
        patch.object(parameter_service, "get_current_db_version_id", return_value=7),
        patch.object(parameter_service, "set_db_version_on_create"),
        patch.object(parameter_service.db, "session", session),
    ):
        save_lcoe_calculation_parameter("1003", "71", "56")
        save_lcoe_calculation_parameter("1003", "71", "12", power_range="lt150")
        save_lcoe_calculation_parameter("1003", "71", "34", power_range="gt150")

    assert [call.kwargs["power_range"] for call in query.filter_by.call_args_list] == ["", "lt150", "gt150"]
    assert [item.power_range for item in (call.args[0] for call in session.add.call_args_list)] == [
        "", "lt150", "gt150",
    ]
    assert [item.value for item in (call.args[0] for call in session.add.call_args_list)] == ["56", "12", "34"]
    assert session.commit.call_count == 3


@pytest.mark.parametrize("source_row", ["2004", "2049"])
def test_save_persists_closed_technology_parameter_for_equipment_group(source_row):
    query = MagicMock()
    query.filter_by.return_value = query
    query.filter.return_value = query
    query.first.return_value = None
    session = MagicMock()
    group = SimpleNamespace(
        id=52,
        name="Блок 1200К",
        main_fuel_type="газ",
        tes_type=None,
        station_type=SimpleNamespace(name="ТЭС"),
        technology_availability=SimpleNamespace(name="закрытая"),
    )

    FakeLcoeCalculationParameter.query = query
    with (
        patch.object(parameter_service, "LcoeCalculationParameter", FakeLcoeCalculationParameter),
        patch.object(parameter_service, "_parameter_group", return_value=group),
        patch.object(parameter_service, "get_current_db_version_id", return_value=7),
        patch.object(parameter_service, "set_db_version_on_create"),
        patch.object(parameter_service.db, "session", session),
    ):
        result = save_lcoe_calculation_parameter(source_row, "52", "31")

    assert result == {
        "value": "31",
        "display_value": "31,00" if source_row == "2049" else "31",
    }
    saved = session.add.call_args.args[0]
    assert (saved.source_row, saved.source_column, saved.energy_zone_id, saved.power_range, saved.value) == (
        int(source_row), 52, None, "", "31",
    )


def test_equipment_group_headers_use_reference_order_fuel_and_availability():
    def equipment_group(group_id, name, station_type, availability, display_order, fuel=None, tes_type=None):
        equipment_group_type = SimpleNamespace(
            id=group_id,
            name=name,
            station_type=SimpleNamespace(name=station_type) if station_type else None,
        )
        return SimpleNamespace(
            source_equipment_group_type_id=group_id,
            equipment_group_type=equipment_group_type,
            technology_availability=SimpleNamespace(name=availability),
            main_fuel_type=fuel,
            tes_type=tes_type,
            display_order=display_order,
        )

    groups = [
        equipment_group(52, "Блоки 300К", "ТЭС", "закрытая", 4, "Уголь", "КЭС"),
        equipment_group(53, "ТЭЦ-240 ата", "ТЭС", "открытая", 2, "Газ", "ТЭЦ"),
        equipment_group(41, "СЭС", "СЭС", "открытая", 1),
        equipment_group(43, "ВЭС", "ВЭС", "открытая", 2),
        equipment_group(10, "ГАЭС", "ГАЭС", "закрытая", 1),
        equipment_group(2, "ВВЭР-1200", "АЭС", "открытая", 1),
        equipment_group(99, "Не классифицировано", "Не указано", "закрытая", 5),
        equipment_group(100, "Без типа станции", None, "закрытая", 6),
        equipment_group(101, "АЭС закрытая", "АЭС", "закрытая", 7),
        equipment_group(102, "ГЭС без доступности", "ГЭС", "-", 8),
        equipment_group(103, "ГЭС до 50 МВт закрытая", "ГЭС", "закрытая", 9),
        equipment_group(104, "ГЭС_новая", "ГЭС", "открытая", 10),
        equipment_group(105, "ГЭС_новая", "ГЭС", "закрытая", 11),
    ]
    query = MagicMock()
    query.all.return_value = groups

    with patch.object(parameter_service, "equipment_group_technology_query", return_value=query):
        columns = _equipment_group_columns()

    assert [column["category"] for column in columns] == ["АЭС", "ГЭС", "ГЭС", "ТЭС", "ТЭС", "ВИЭ", "ВИЭ"]
    assert {column["group_id"] for column in columns} == {2, 41, 43, 52, 53, 104, 105}
    assert [column["group_id"] for column in columns if column["category"] == "ТЭС"] == [53, 52]
    assert [column["group_id"] for column in columns if column["category"] == "ВИЭ"] == [41, 43]
    assert not any(column["category"] == "СНЭЭ" for column in columns)
    assert not any(column["availability"] == "-" for column in columns)
    assert not any(column["category"] == "АЭС" and column["availability"] == "closed" for column in columns)
    assert {column["equipment_label"] for column in columns if column["category"] == "ГЭС"} == {"ГЭС_новая"}
    assert next(column for column in columns if column["group_id"] == 104)["availability"] == "open"
    assert next(column for column in columns if column["group_id"] == 105)["availability"] == "closed"
    thermal = next(column for column in columns if column["group_id"] == 52)
    assert thermal["label"] == "Блоки 300К Уголь"
    assert thermal["equipment_label"] == "Блоки 300К"
    assert thermal["fuel_label"] == "Уголь"
    assert thermal["type_label"] == "КЭС"
    assert thermal["availability"] == "closed"
    assert thermal["source_column"]["label"] == "Блоки 300К_уг"
    assert next(column for column in columns if column["group_id"] == 41)["availability"] == "open"


def test_equipment_group_columns_follow_profiles_and_keep_source_ids_for_aliases():
    profile = SimpleNamespace(
        source_equipment_group_type_id=9001,
        equipment_group_type=SimpleNamespace(
            id=41,
            name="Блоки 300К",
            station_type=SimpleNamespace(name="ТЭС"),
        ),
        technology_availability=SimpleNamespace(name="открытая"),
        main_fuel_type="Уголь",
        tes_type="КЭС",
        display_order=4,
    )
    query = MagicMock()
    query.all.return_value = [profile]

    with patch.object(parameter_service, "equipment_group_technology_query", return_value=query):
        columns = _equipment_group_columns()

    assert len(columns) == 1
    assert columns[0]["group_id"] == 9001
    assert columns[0]["label"] == "Блоки 300К Уголь"
    assert columns[0]["availability"] == "open"


def test_parameter_group_resolves_profile_source_id_even_when_group_is_canonicalized():
    profile = SimpleNamespace(
        source_equipment_group_type_id=9001,
        equipment_group_type=SimpleNamespace(
            id=41,
            name="Блоки 300К",
            station_type=SimpleNamespace(name="ТЭС"),
        ),
        technology_availability=SimpleNamespace(name="закрытая"),
        main_fuel_type="Уголь",
        tes_type="КЭС",
        display_order=4,
    )
    query = MagicMock()
    query.filter.return_value = query
    query.first.return_value = profile

    with patch.object(parameter_service, "equipment_group_technology_query", return_value=query):
        group = parameter_service._parameter_group(9001)

    assert group.id == 9001
    assert group.name == "Блоки 300К"
    assert group.technology_availability.name == "закрытая"
    query.filter.assert_called_once()


def test_pgu_equipment_groups_use_one_column_without_power_thresholds():
    groups = [
        SimpleNamespace(
            source_equipment_group_type_id=71,
            equipment_group_type=SimpleNamespace(
                id=71, name="ПГУ-КЭС", station_type=SimpleNamespace(name="ТЭС"),
            ),
            technology_availability=SimpleNamespace(name="открытая"),
            main_fuel_type="Газ",
            tes_type="КЭС",
            display_order=20,
        ),
        SimpleNamespace(
            source_equipment_group_type_id=72,
            equipment_group_type=SimpleNamespace(
                id=72, name="ПГУ-ТЭЦ", station_type=SimpleNamespace(name="ТЭС"),
            ),
            technology_availability=SimpleNamespace(name="открытая"),
            main_fuel_type="Газ",
            tes_type="ТЭЦ",
            display_order=21,
        ),
    ]
    query = MagicMock()
    query.all.return_value = groups

    with patch.object(parameter_service, "equipment_group_technology_query", return_value=query):
        columns = _equipment_group_columns()

    assert [column["equipment_label"] for column in columns] == ["ПГУ-КЭС", "ПГУ-ТЭЦ"]
    assert [column["label"] for column in columns] == ["ПГУ-КЭС Газ", "ПГУ-ТЭЦ Газ"]
    assert all("power_range" not in column for column in columns)
    assert [column["source_column"]["label"] for column in columns] == ["ПГУ-К>150", "ПГУ-Т>150"]

    row = {"key": "1002", "values": {}, "formats": {}}
    overrides = {
        (1002, 71, None, "lt150"): "11",
        (1002, 71, None, "gt150"): "22",
        (1002, 72, None, "lt150"): "33",
        (1002, 72, None, "gt150"): "44",
    }
    displayed = parameter_service._display_values_for_parameter_row(row, "open", columns, overrides)
    assert displayed == {"71": "22", "72": "44"}


def test_unsplit_technology_uses_higher_power_legacy_default_column():
    group = SimpleNamespace(
        name="КЭС газ",
        main_fuel_type="Газ",
        tes_type="КЭС",
        station_type=SimpleNamespace(name="ТЭС"),
    )

    source_column = parameter_service._source_column_for_group(_DEFAULT_PARAMETERS, group)

    assert source_column["label"] == "КЭС_газ>170"


def test_reconstructed_block_group_uses_canonical_closed_lcoe_source():
    canonical_group = SimpleNamespace(
        name="Блоки 300К",
        main_fuel_type="Уголь",
        tes_type="КЭС",
    )
    reconstructed_group = SimpleNamespace(
        name="Блоки 300Т (рек)",
        main_fuel_type="Уголь",
        tes_type="КЭС",
    )

    canonical_source = parameter_service._source_column_for_group(
        _MODERNIZATION_DEFAULT_PARAMETERS, canonical_group,
    )
    reconstructed_source = parameter_service._source_column_for_group(
        _MODERNIZATION_DEFAULT_PARAMETERS, reconstructed_group,
    )
    capital_row = next(
        row for row in _MODERNIZATION_DEFAULT_PARAMETERS["rows"]
        if str(row["key"]) == "2049"
    )

    assert canonical_source["label"] == "Блоки 300К_уг"
    assert reconstructed_source == canonical_source
    assert capital_row["values"][canonical_source["key"]] == "50.2262584780172"

    columns = [
        {
            "key": str(group_id),
            "group_id": group_id,
            "availability": "closed",
            "source_column": source_column,
        }
        for group_id, source_column in ((1536, canonical_source), (1537, reconstructed_source))
    ]
    _displayed, source_values = _display_values_for_parameter_row(
        capital_row, "closed", columns, {}, include_source_values=True,
    )
    assert source_values["1536"] == source_values["1537"] == "50.2262584780172"


def test_equipment_group_columns_collapse_same_fuel_pairs():
    pairs = (
        ("Блоки 150К", "Блоки 150Т (рек)", "КЭС", "ТЭЦ"),
        ("Блоки 200К", "Блоки 200Т (рек)", "КЭС", "ТЭЦ"),
        ("Блоки 300К", "Блоки 300Т (рек)", "КЭС", "ТЭЦ"),
        ("ТЭЦ<90 ата", "ТЭЦ<90 ата (Р)", "ТЭЦ", "ТЭЦ"),
    )
    columns = []
    group_id = 1
    for left_name, right_name, left_type, right_type in pairs:
        for fuel in ("Газ", "Уголь"):
            for name, type_label in ((left_name, left_type), (right_name, right_type)):
                columns.append({
                    "key": str(group_id),
                    "group_id": group_id,
                    "category": "ТЭС",
                    "type_label": type_label,
                    "availability": "closed",
                    "label": f"{name} {fuel}",
                    "equipment_label": name,
                    "fuel_label": fuel,
                })
                group_id += 1
    for left_name, right_name, type_label in (
        ("ГПА-КЭС", "ГТУ-КЭС", "КЭС"),
        ("ГПА-ТЭЦ", "ГТУ-ТЭЦ", "ТЭЦ"),
    ):
        for name in (left_name, right_name):
            columns.append({
                "key": str(group_id),
                "group_id": group_id,
                "category": "ТЭС",
                "type_label": type_label,
                "availability": "open",
                "label": f"{name} Газ",
                "equipment_label": name,
                "fuel_label": "Газ",
            })
            group_id += 1
    columns.append({
        "key": str(group_id), "group_id": group_id, "category": "ТЭС", "type_label": "ТЭЦ",
        "availability": "closed", "label": "ТЭЦ-90 ата Газ", "equipment_label": "ТЭЦ-90 ата", "fuel_label": "Газ",
    })
    group_id += 1
    for fuel in ("Газ", "Уголь"):
        for name in ("ТЭЦ-130 ата", "ТЭЦ-130 ата (Р)"):
            columns.append({
                "key": str(group_id),
                "group_id": group_id,
                "category": "ТЭС",
                "type_label": "ТЭЦ",
                "availability": "closed",
                "label": f"{name} {fuel}",
                "equipment_label": name,
                "fuel_label": fuel,
            })
            group_id += 1

    collapsed = parameter_service._collapse_fuel_equipment_columns(columns)
    aggregate_columns = [column for column in collapsed if column.get("group_columns")]

    assert len(collapsed) == 14
    assert len(aggregate_columns) == 10
    assert all(len(column["group_columns"]) in {2, 3} for column in aggregate_columns)
    assert any(column["equipment_label"] == "ТЭЦ<=90 ата" for column in collapsed)
    tec_90_column = next(column for column in aggregate_columns if column["equipment_label"] == "ТЭЦ<=90 ата")
    assert {group["equipment_label"] for group in tec_90_column["group_columns"]} == {
        "ТЭЦ<90 ата", "ТЭЦ<90 ата (Р)", "ТЭЦ-90 ата",
    }
    assert len(tec_90_column["group_columns"]) == 3
    block_column = next(column for column in collapsed if column["fuel_label"] == "Газ" and "Блоки 150" in column["equipment_label"])
    assert block_column["equipment_label"] == "Блоки 150К"
    assert block_column["type_label"] == "КЭС / ТЭЦ"
    assert next(column for column in aggregate_columns if column["equipment_label"] == "ГТУ-КЭС")["fuel_label"] == "Газ"
    assert next(column for column in aggregate_columns if column["equipment_label"] == "ГТУ-ТЭЦ")["fuel_label"] == "Газ"
    assert next(column for column in aggregate_columns if column["equipment_label"] == "ТЭЦ<=90 ата")
    tec_130_columns = [
        column for column in collapsed
        if column["equipment_label"] in {"ТЭЦ-130 ата", "ТЭЦ-130 ата (Р)"}
    ]
    assert len(tec_130_columns) == 4
    assert all("group_columns" not in column for column in tec_130_columns)
    assert {column["fuel_label"] for column in collapsed if "Блоки 150" in column["equipment_label"]} == {"Газ", "Уголь"}


def test_thermal_group_families_can_share_saved_values_when_allowed():
    def thermal_group(name, fuel="Газ"):
        return SimpleNamespace(
            name=name,
            main_fuel_type=fuel,
            station_type=SimpleNamespace(name="ТЭС"),
            technology_availability=SimpleNamespace(name="открытая"),
        )

    assert parameter_service._groups_can_share_value([
        thermal_group("ГПА-КЭС"),
        thermal_group("ГТУ-КЭС"),
    ])
    assert parameter_service._groups_can_share_value([
        thermal_group("ГПА-ТЭЦ"),
        thermal_group("ГТУ-ТЭЦ"),
    ])
    assert parameter_service._groups_can_share_value([
        thermal_group("ТЭЦ-90 ата"),
        thermal_group("ТЭЦ<90 ата"),
    ])
    assert not parameter_service._groups_can_share_value([
        thermal_group("ТЭЦ-130 ата"),
        thermal_group("ТЭЦ-130 ата (Р)"),
    ])
    assert not parameter_service._groups_can_share_value([
        thermal_group("ТЭЦ-130 ата", "Уголь"),
        thermal_group("ТЭЦ-130 ата (Р)", "Уголь"),
    ])


def test_hydro_columns_expand_only_to_zones_with_hydro_and_map_legacy_values():
    hydro_group = {
        "key": "1642", "group_id": 1642, "label": "ГЭС_новая", "equipment_label": "ГЭС_новая",
        "fuel_label": "", "category": "ГЭС", "type_label": "ГЭС", "availability": "open",
        "availability_label": "Открытая технология", "source_column": None,
    }
    thermal_group = {
        "key": "52", "group_id": 52, "label": "Блок 1200К Газ", "equipment_label": "Блок 1200К",
        "fuel_label": "Газ", "category": "ТЭС", "type_label": "КЭС", "availability": "closed",
        "availability_label": "Закрытая технология", "source_column": None,
    }
    zones = [SimpleNamespace(id=1, number="1"), SimpleNamespace(id=11, number="11")]

    columns = parameter_service._expand_hydro_columns([hydro_group, thermal_group], zones)

    assert [column["equipment_label"] for column in columns[:2]] == ["ГЭС_новая_1", "ГЭС_новая_11"]
    assert [column["energy_zone_id"] for column in columns[:2]] == [1, 11]
    assert columns[0]["source_column"] is None
    assert columns[1]["source_column"]["key"] == "1006"
    assert columns[2] is thermal_group
    displayed = parameter_service._display_values_for_parameter_row(
        _DEFAULT_PARAMETERS["rows"][0],
        "open",
        columns,
        {(1002, 1642, 1, ""): "11", (1002, 1642, 11, ""): "22"},
    )
    assert displayed["1642@1"] == "11"
    assert displayed["1642@11"] == "22"


def test_new_hydro_columns_only_use_zones_with_stations_at_least_100_mw():
    hydro_columns = [
        {
            "key": "1642", "group_id": 1642, "equipment_label": "ГЭС_новая", "fuel_label": "",
            "category": "ГЭС", "availability": "open",
        },
        {
            "key": "1035", "group_id": 1035, "equipment_label": "ГЭС до 50 МВт", "fuel_label": "",
            "category": "ГЭС", "availability": "open",
        },
    ]
    zones = [
        SimpleNamespace(id=1, number="1"),
        SimpleNamespace(id=11, number="11"),
        SimpleNamespace(id=12, number="12"),
    ]

    columns = parameter_service._expand_hydro_columns(
        hydro_columns,
        zones,
        minimum_power_zone_ids={1642: {11}},
    )

    new_hydro = [column for column in columns if column["group_id"] == 1642]
    existing_hydro = [column for column in columns if column["group_id"] == 1035]
    assert [column["equipment_label"] for column in new_hydro] == ["ГЭС_новая_11"]
    assert [column["equipment_label"] for column in existing_hydro] == [
        "ГЭС до 50 МВт_1", "ГЭС до 50 МВт_11", "ГЭС до 50 МВт_12",
    ]


def test_new_hydro_columns_use_power_qualification_for_their_own_equipment_group():
    hydro_columns = [
        {
            "key": "1642", "group_id": 1642, "equipment_label": "ГЭС_новая", "fuel_label": "",
            "category": "ГЭС", "availability": "open",
        },
        {
            "key": "1643", "group_id": 1643, "equipment_label": "ГЭС_новая", "fuel_label": "",
            "category": "ГЭС", "availability": "closed",
        },
    ]
    zones = [SimpleNamespace(id=1, number="1"), SimpleNamespace(id=11, number="11")]

    columns = parameter_service._expand_hydro_columns(
        hydro_columns,
        zones,
        minimum_power_zone_ids={1642: {11}, 1643: {1}},
    )

    assert [(column["group_id"], column["equipment_label"]) for column in columns] == [
        (1642, "ГЭС_новая_11"), (1643, "ГЭС_новая_1"),
    ]


def test_new_hydro_power_filter_sums_by_station_and_year_for_the_selected_equipment_group():
    query = MagicMock()
    query.join.return_value = query
    query.filter.return_value = query
    query.group_by.return_value = query
    query.having.return_value = query
    session = MagicMock()
    session.query.return_value = query

    with (
        patch.object(parameter_service.db, "session", session),
        patch.object(parameter_service, "apply_version_filter", side_effect=lambda current, model: current),
    ):
        parameter_service._new_hydro_zone_ids_at_or_above_power(1642, 100)

    session.query.assert_called_once_with(parameter_service.RegionalDistrict.id_energy_zone)
    query.group_by.assert_called_once_with(
        parameter_service.Station.id,
        parameter_service.RegionalDistrict.id_energy_zone,
        parameter_service.MachinePower.year_number,
    )
    filter_args = query.filter.call_args.args
    assert filter_args[0].right.value == "ГЭС"
    assert filter_args[1].right.value == 1642
    power_threshold = query.having.call_args.args[0]
    assert power_threshold.right.value == 100


def test_save_persists_hydro_parameter_per_energy_zone():
    query = MagicMock()
    query.filter_by.return_value = query
    query.filter.return_value = query
    query.first.return_value = None
    session = MagicMock()
    group = SimpleNamespace(
        id=1642,
        name="ГЭС_новая",
        main_fuel_type=None,
        tes_type=None,
        station_type=SimpleNamespace(name="ГЭС"),
        technology_availability=SimpleNamespace(name="открытая"),
    )
    FakeLcoeCalculationParameter.query = query

    with (
        patch.object(parameter_service, "LcoeCalculationParameter", FakeLcoeCalculationParameter),
        patch.object(parameter_service, "_parameter_group", return_value=group),
        patch.object(parameter_service, "_hydro_energy_zones", return_value=[SimpleNamespace(id=11, number="11")]),
        patch.object(parameter_service, "_source_column_for_group", return_value=None),
        patch.object(parameter_service, "get_current_db_version_id", return_value=7),
        patch.object(parameter_service, "set_db_version_on_create"),
        patch.object(parameter_service.db, "session", session),
    ):
        save_lcoe_calculation_parameter("1003", "1642", "42", "11")

    query.filter_by.assert_called_once_with(
        source_row=1003, source_column=1642, energy_zone_id=11, power_range=""
    )
    saved = session.add.call_args.args[0]
    assert (saved.source_row, saved.source_column, saved.energy_zone_id, saved.power_range, saved.value) == (
        1003, 1642, 11, "", "42",
    )


def test_get_parameters_combines_scenarios_and_applies_group_overrides():
    query = MagicMock()
    query.filter.return_value = query
    query.all.return_value = [
        SimpleNamespace(source_row=1003, source_column=41, value="98.25"),
        SimpleNamespace(source_row=4, source_column=4, value="legacy value"),
    ]
    construction_column = {
        "key": "41", "group_id": 41, "category": "ВИЭ", "type_label": "СЭС", "availability": "open",
        "source_column": _DEFAULT_PARAMETERS["columns"][1],
    }
    closed_column = {
        "key": "52", "group_id": 52, "category": "ТЭС", "type_label": "ТЭС", "availability": "closed",
        "source_column": _MODERNIZATION_DEFAULT_PARAMETERS["columns"][0],
    }
    nuclear_columns = [
        {
            "key": "61", "group_id": 61, "label": "БН-1200", "category": "АЭС",
            "type_label": "АЭС-1200", "availability": "open",
            "source_column": _DEFAULT_PARAMETERS["columns"][0],
        },
        {
            "key": "62", "group_id": 62, "label": "ВВЭР-1200", "category": "АЭС",
            "type_label": "АЭС-1200", "availability": "open",
            "source_column": _DEFAULT_PARAMETERS["columns"][1],
        },
    ]

    FakeLcoeCalculationParameter.query = query
    with (
        patch.object(parameter_service, "LcoeCalculationParameter", FakeLcoeCalculationParameter),
        patch.object(
            parameter_service,
            "_equipment_group_columns",
            return_value=[construction_column, closed_column, *nuclear_columns],
        ),
        patch.object(parameter_service, "_hydro_energy_zones", return_value=[]),
        patch.object(parameter_service, "get_current_db_version_id", return_value=7),
    ):
        parameters = parameter_service.get_lcoe_calculation_parameters()

    nuclear_type = next(column for column in parameters["columns"] if column["category"] == "АЭС")
    assert nuclear_type["label"] == "АЭС-1200"
    assert [column["group_id"] for column in nuclear_type["group_columns"]] == [61, 62]
    assert "type_headers" not in parameters
    assert next(header for header in parameters["category_headers"] if header["label"] == "АЭС")["colspan"] == 1

    row = next(row for row in parameters["rows"] if row["key"] == "1003")
    assert row["display_values"]["41"] == "98"
    assert row["display_values"]["52"] == "30"
    assert row["source_rows"] == {"open": "1003", "closed": "2004"}
    construction = next(row for row in parameters["rows"] if row["key"] == "1002")
    assert construction["indicator"] == "Продолжительность строительства/реконструкции"
    assert construction["display_values"]["41"] == "12"
    assert construction["display_values"]["61"] == "12"
    assert construction["display_values"]["62"] == "12"
    assert construction["display_values"]["nuclear-type:аэс1200"] == "12"
    assert construction["source_rows"] == {"open": "1002", "closed": "2003"}
    capital_investment = next(row for row in parameters["rows"] if row["key"] == "1023")
    assert capital_investment["source_rows"] == {"open": "1023", "closed": "2049"}
    assert capital_investment["scenario"] == "both"
    assert "41" in capital_investment["display_values"]
    assert "52" in capital_investment["display_values"]
    fixed_costs = next(row for row in parameters["rows"] if row["key"] == "1021")
    assert fixed_costs["source_rows"] == {"open": "1021", "closed": "2046"}
    assert "41" in fixed_costs["display_values"] and "52" in fixed_costs["display_values"]
    fuel_component = next(row for row in parameters["rows"] if row["key"] == "1010")
    assert fuel_component["indicator"] == "Удельная топливная составляющая"
    assert fuel_component["source_rows"] == {"open": "1010"}
    assert fuel_component["display_values"]["41"] == "0,31"
    fuel_use_section = next(row for row in parameters["rows"] if row["key"] == "fuel-use-section")
    fuel_use_row = next(row for row in parameters["rows"] if row["key"] == "1011")
    assert fuel_use_section["type"] == "section"
    assert fuel_use_section["indicator"] == "Удельный расход условного топлива"
    assert not fuel_use_section.get("collapsible")
    assert "group_id" not in fuel_use_section
    assert parameters["rows"].index(fuel_use_section) < parameters["rows"].index(fuel_use_row)
    assert fuel_use_row["indicator"] == "на отпуск электрической энергии в кондесационном цикле"
    assert fuel_use_row["source_rows"] == {"open": "1011", "closed": "2012"}
    assert all(
        "collapse_group" not in next(row for row in parameters["rows"] if row["key"] == str(key))
        for key in (1011, 1012, 1013)
    )
    expected_row_keys = [
        "1002", "1003", "1004", "1005", "1006", "1007", "fuel-use-section",
        "1011", "1012", "1013", "1008", "1009", "1023", "1021", "1010",
        "1039", "1022", "1040", "1037", "1038",
    ]
    assert [row["key"] for row in parameters["rows"]] == expected_row_keys
    assert [row["indicator"] for row in parameters["rows"]] == [
        "Продолжительность строительства/реконструкции",
        "Срок эксплуатации",
        "Продолжительность демонтажа",
        "Ставка дисконтирования",
        "Число часов использования установленной мощности",
        "Доля теплофикационной выработки",
        "Удельный расход условного топлива",
        "на отпуск электрической энергии в кондесационном цикле",
        "на отпуск электроэнергии в теплофикационном цикле",
        "на отпуск тепловой энергии",
        "Удельная выработка ээ на тепловом потреблении",
        "Расход электроэнергии на собственные нужды",
        "Удельные капиталовложения",
        "Удельные условно-постоянные эксплуатационные затраты (без амортизационных отчислений) ",
        "Удельная топливная составляющая",
        "Удельные затраты на модернизацию (продление ресурса)",
        "Затраты на вывод из эксплуатации",
        "Удельные выбросы ПГ на единицу энергии",
        "Вероятность аварийного простоя",
        "Относительная продолжительность планового простоя",
    ]
    assert [row["key"] for row in parameters["rows"] if row["type"] == "section"] == [
        "fuel-use-section",
    ]
    assert len(parameter_service._paired_parameter_rows()) == 17
    assert _DEFAULT_PARAMETERS["rows"][1]["values"]["1004"] == "60"


def test_parameters_page_route_provides_one_combined_dataset(app, client):
    app.register_blueprint(generation_bp, url_prefix="/generation")
    parameters = {"rows": [], "columns": []}

    with (
        patch(
            "app.generation.routes.lcoe_calculation_parameters_routes.get_lcoe_calculation_parameters",
            return_value=parameters,
        ),
        patch(
            "app.generation.routes.lcoe_calculation_parameters_routes.render_template",
            return_value="rendered",
        ) as render,
    ):
        response = client.get("/generation/lcoe/calculation-parameters")

    assert response.status_code == 200
    render.assert_called_once_with(
        "generation/lcoe_calculation_parameters.html",
        parameters=parameters,
    )


def test_parameters_autosave_route_returns_saved_value(app, client):
    app.register_blueprint(generation_bp, url_prefix="/generation")

    with patch(
        "app.generation.routes.lcoe_calculation_parameters_routes.save_lcoe_calculation_parameter",
        return_value={"value": "123,45", "display_value": "123,45"},
    ) as save:
        response = client.post(
            "/generation/lcoe/calculation-parameters",
            json={"source_row": "1002", "source_column": "1003", "energy_zone_id": "17", "source_columns": ["1003"], "power_range": "lt150", "value": "123,45"},
        )

    assert response.status_code == 200
    assert response.get_json() == {
        "ok": True,
        "value": "123,45",
        "display_value": "123,45",
    }
    save.assert_called_once_with("1002", "1003", "123,45", "17", ["1003"], "lt150")


def test_parameters_autosave_route_reports_validation_errors(app, client):
    app.register_blueprint(generation_bp, url_prefix="/generation")

    with patch(
        "app.generation.routes.lcoe_calculation_parameters_routes.save_lcoe_calculation_parameter",
        side_effect=ValueError("Эта ячейка недоступна для редактирования."),
    ):
        response = client.post(
            "/generation/lcoe/calculation-parameters",
            json={"source_row": "1024", "source_column": "1003", "value": "изменение"},
        )

    assert response.status_code == 400
    assert response.get_json() == {
        "ok": False,
        "error": "Эта ячейка недоступна для редактирования.",
    }


def test_page_template_renders_one_grouped_table_for_both_access_types(app):
    template = app.jinja_env.get_template("generation/lcoe_calculation_parameters.html")
    source = Path(template.filename).read_text(encoding="utf-8")
    assert "Показатель" in source
    assert "Ед. изм." in source
    assert 'data-source-column="{{ input_column.get(\'group_id\', input_column.key) }}"' in source
    assert 'data-source-columns="{{ equipment_columns|map(attribute=\'group_id\')|join(\',\') }}"' in source
    assert 'data-energy-zone-id="{{ input_column.get(\'energy_zone_id\', \'\') }}"' in source
    assert 'data-power-range="{{ input_column.get(\'power_range\', \'\') }}"' in source
    assert 'data-source-row="{{ source_row }}"' in source
    assert "lcoe_calculation_parameters.js') }}?v=21" in source
    assert "lcoe_calculation_parameters.css') }}?v=22" in source
    assert "data-derived-from-row" in source
    assert "lcoe-parameter-formula-info" in source
    filter_script = Path("app/static/js/generation/lcoe_calculation_parameters.js").read_text(encoding="utf-8")
    assert 'event.key !== "Enter"' in filter_script
    assert "field.blur();" in filter_script
    assert "Math.round(sourceValue * 0.6)" in filter_script
    assert "data-lcoe-tab" not in source

    nuclear_column = {
        "key": "nuclear-type:aes1200", "label": "АЭС-1200", "category": "АЭС", "type_label": "АЭС-1200",
        "availability": "open", "availability_label": "Открытая технология",
        "group_columns": [
            {
                "key": "60", "group_id": 60, "label": "БН-1200", "equipment_label": "БН-1200",
                "availability": "open",
            },
            {
                "key": "61", "group_id": 61, "label": "ВВЭР-1200", "equipment_label": "ВВЭР-1200",
                "availability": "open",
            },
        ],
    }
    open_column = {
        "key": "41", "group_id": 41, "label": "СЭС", "category": "ВИЭ", "type_label": "СЭС",
        "availability": "open", "availability_label": "Открытая технология",
    }
    closed_column = {
        "key": "52", "group_id": 52, "label": "Блок 1200К газ", "category": "ТЭС", "type_label": "ТЭС",
        "availability": "closed", "availability_label": "Закрытая технология",
    }
    tes_column = {
        "key": "tes-family:gas:open", "label": "Газовая установка", "equipment_label": "Газовая установка",
        "category": "ТЭС", "availability": "open", "availability_label": "Открытая технология",
        "group_columns": [
            {"key": "70", "group_id": 70, "equipment_label": "Группа оборудования один", "availability": "open"},
            {"key": "71", "group_id": 71, "equipment_label": "Группа оборудования два", "availability": "open"},
        ],
    }
    parameters = {
        "columns": [nuclear_column, open_column, closed_column, tes_column],
        "category_headers": [
            {"label": "АЭС", "colspan": 1}, {"label": "ВИЭ", "colspan": 1}, {"label": "ТЭС", "colspan": 2},
        ],
        "rows": [
            {"key": "shared-section", "type": "section", "scenario": "both",
             "indicator": "Общие показатели – новое строительство и модернизация"},
            {"key": "1002", "type": "data", "scenario": "both",
             "source_rows": {"open": "1002", "closed": "2003"},
             "indicator": "Продолжительность строительства/реконструкции", "unit": "лет",
             "display_values": {"nuclear-type:aes1200": "12", "60": "12", "61": "14", "41": "12", "52": "8"}},
            {"key": "1006", "type": "data", "scenario": "open", "indicator": "Уникальный показатель",
             "unit": "лет", "display_values": {"41": "4"}},
            {"key": "open-average-prices-section", "type": "section", "scenario": "open",
             "indicator": "Средние цены – новое строительство", "collapsible": True,
             "group_id": "open-average-prices"},
            {"key": "1014", "type": "data", "scenario": "open", "indicator": "Средняя цена газа",
             "unit": "тыс. руб.", "collapse_group": "open-average-prices", "display_values": {"41": "10"}},
            {"key": "2006", "type": "data", "scenario": "closed", "indicator": "Другой показатель",
             "unit": "лет", "display_values": {"52": "30"}},
            {"key": "closed-average-prices-section", "type": "section", "scenario": "closed",
             "indicator": "Средние цены – модернизация", "collapsible": True,
             "group_id": "closed-average-prices"},
            {"key": "2016", "type": "data", "scenario": "closed", "indicator": "Средняя цена газа",
             "unit": "тыс. руб.", "collapse_group": "closed-average-prices", "display_values": {"52": "20"}},
            {"key": "capital-distribution-section", "type": "section", "scenario": "both",
             "indicator": "в том числе их распределение по годам строительства/реконструкции:",
             "collapsible": True, "group_id": "capital-distribution"},
            {"key": "1023", "type": "data", "scenario": "both", "source_rows": {"open": "1023", "closed": "2049"},
             "indicator": "Удельные капиталовложения", "unit": "млн руб/МВт", "display_values": {"41": "257", "52": "31"}},
            {"key": "1025", "type": "data", "scenario": "both", "indicator": "1", "unit": "",
             "collapse_group": "capital-distribution", "display_values": {"41": "0,01"}},
        ],
        "footnotes": [],
    }
    renderable_template = app.jinja_env.from_string(
        source.replace("{% extends 'base.html' %}", "")
    )
    with (
        app.test_request_context(),
        patch.dict(app.jinja_env.globals, {"url_for": lambda *args, **kwargs: "/test"}),
    ):
        rendered = renderable_template.render(parameters=parameters, csrf_token="")

    header = re.search(r"<thead.*?</thead>", rendered, re.DOTALL).group(0)
    assert len(re.findall(r"<tr(?:\s|>)", header)) == 1
    assert "lcoe-availability-open" in header
    assert "lcoe-availability-closed" in header
    assert 'data-filter-button="rows"' in header
    assert 'data-filter-button="columns"' in header
    assert 'aria-label="Фильтр по строкам"' in header
    assert 'aria-label="Фильтр по столбцам"' in header
    assert "bi-funnel" in header
    assert "Все строки" in header
    assert "Все столбцы" in header
    assert 'scope="colgroup"' not in header
    assert 'rowspan="2"' not in header
    assert header.count("АЭС-1200") == 2
    assert "БН-1200 + ВВЭР-1200" in header
    assert 'class="lcoe-merged-group-label"' in header
    assert "Группа оборудования один" not in header
    assert "Группа оборудования два" not in header
    assert "parameters.type_headers" not in source
    construction_html = re.search(r'<tr[^>]*data-source-row="1002"[^>]*>(.*?)</tr>', rendered, re.DOTALL).group(1)
    assert 'data-source-column="60"' in construction_html
    assert 'data-source-columns="60,61"' in construction_html
    assert construction_html.count('class="form-control lcoe-parameter-input"') == 4
    assert 'data-source-row="1002"' in construction_html
    assert 'value="12"' in construction_html
    assert 'value="14"' not in construction_html
    assert 'data-source-column="41"' in construction_html
    assert 'data-source-column="52"' in construction_html
    assert 'data-source-row="2003"' in construction_html
    assert 'value="8"' in construction_html
    assert 'lcoe-parameter-not-applicable' not in construction_html
    open_only_html = re.search(r'<tr[^>]*data-source-row="1006"[^>]*>(.*?)</tr>', rendered, re.DOTALL).group(1)
    assert open_only_html.count('class="lcoe-parameter-not-applicable lcoe-availability-closed"') == 1
    closed_only_html = re.search(r'<tr[^>]*data-source-row="2006"[^>]*>(.*?)</tr>', rendered, re.DOTALL).group(1)
    assert 'data-source-column="52"' in closed_only_html
    assert 'value="30"' in closed_only_html
    capital_investment_html = re.search(r'<tr[^>]*data-source-row="1023"[^>]*>(.*?)</tr>', rendered, re.DOTALL).group(1)
    assert capital_investment_html.count('class="form-control lcoe-parameter-input"') == 4
    assert 'data-source-column="41"' in capital_investment_html
    assert 'data-source-column="52"' in capital_investment_html
    assert 'data-source-row="2049"' in capital_investment_html
    assert 'value="257"' in capital_investment_html
    assert 'value="31"' in capital_investment_html
    assert 'readonly' not in capital_investment_html
    assert 'id="lcoe-modernization-calculation-parameters-table"' not in rendered
    assert 'Новое строительство – открытые технологии' not in rendered
    assert 'Модернизация – закрытые технологии' not in rendered
    assert rendered.count('class="lcoe-parameter-group-toggle"') == 3
    assert 'aria-expanded="false"' in rendered
    assert 'aria-label="Раскрыть строки: Средние цены – модернизация"' in rendered
    assert re.search(r'<tr[^>]*data-source-row="1014"[^>]*hidden', rendered)
    assert re.search(r'<tr[^>]*data-source-row="2016"[^>]*hidden', rendered)
    assert 'data-group-id="capital-distribution"' in rendered
    assert re.search(r'<tr[^>]*data-source-row="1025"[^>]*data-collapse-group="capital-distribution"[^>]*hidden', rendered)

    stylesheet = Path("app/static/css/generation/lcoe_calculation_parameters.css").read_text(encoding="utf-8")
    filter_script = Path("app/static/js/generation/lcoe_calculation_parameters.js").read_text(encoding="utf-8")
    assert "rowFilter.selected.size !== rowFilter.options.length" in filter_script
    assert 'row.dataset.groupCollapsed === "true" && !rowFilterActive' in filter_script
    assert "selectedRows.has(row.dataset.sourceRow)" in filter_script
    assert "rowKeys.push(row.dataset.sourceRow)" in filter_script
    assert "top: 0;" in stylesheet
    assert "top: 5rem;" not in stylesheet
    assert "max-height: none;" in stylesheet
    assert ".lcoe-parameters-scroll.page-table-scroll" in stylesheet
    assert "overflow-y: auto;" in stylesheet
    assert "overflow-x: auto;" in stylesheet
    assert "overflow-y: visible;" in stylesheet
    assert "scrollbar-width: none;" in stylesheet
    assert "position: fixed;" in stylesheet
    assert ".lcoe-parameters-scrollbar" in stylesheet
    assert 'aria-label="Горизонтальная прокрутка таблицы"' in source
    assert "new ResizeObserver(updateFixedScroller)" in filter_script
    assert 'class="table-responsive page-table-scroll lcoe-parameters-scroll"' in source
    assert ".lcoe-parameter-filter-button" in stylesheet
    assert ".lcoe-parameter-filter-menu" in stylesheet
    assert ".lcoe-parameter-filter-values label[hidden]" in stylesheet
    assert "--lcoe-open-bg" in stylesheet
    assert "--lcoe-closed-bg" in stylesheet
    assert ".lcoe-fuel-label" in stylesheet
    assert "min-width: 4.75rem;" in stylesheet
    assert "--lcoe-grid-border: var(--bs-table-border-color, var(--bs-border-color, #dee2e6));" in stylesheet
    assert "border: 1px solid var(--lcoe-grid-border) !important;" in stylesheet
    assert "border-collapse: separate;" in stylesheet
    assert "text-align: center;" in stylesheet
    assert "font-style: italic;" in stylesheet
    assert "text-align: right;" in stylesheet
    assert "lcoe-parameter-indicator-detail" in source
    assert "lcoe_calculation_parameters.css') }}?v=22" in source

def test_generation_hub_uses_lcoe_parameters_tile_label():
    source = Path("app/templates/generation/generation_start.html").read_text(encoding="utf-8")
    assert "Исходные параметры для расчета LCOE" in source


def test_seed_migration_builds_every_editable_cell_for_each_version():
    migration_path = (
        Path(__file__).resolve().parents[2]
        / "migrations"
        / "versions"
        / "gs26111909_seed_lcoe_calculation_parameters.py"
    )
    spec = importlib.util.spec_from_file_location("lcoe_parameter_seed_migration", migration_path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    cells = migration._load_default_cells()
    rows = migration._rows_for_versions(cells, (7, 12))

    assert len(cells) == 38 * 21
    assert len(rows) == 2 * len(cells)
    assert {row["database_version_id"] for row in rows} == {7, 12}
    assert all(row["source_row"] != 1024 for row in rows)
    assert len({(row["database_version_id"], row["source_row"], row["source_column"]) for row in rows}) == len(rows)
    assert rows[0]["value"] == _DEFAULT_PARAMETERS["rows"][0]["values"]["1003"]


def test_modernization_and_emissions_migration_seeds_new_rows():
    migration_path = (
        Path(__file__).resolve().parents[2]
        / "migrations"
        / "versions"
        / "gs26112403_lcoe_modernization_emission_parameters.py"
    )
    spec = importlib.util.spec_from_file_location("lcoe_modernization_emissions_migration", migration_path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    cells = migration._load_default_cells()

    assert len(cells) == 70
    assert {cell["source_row"] for cell in cells} == {1039, 1040, 2055, 2056}
