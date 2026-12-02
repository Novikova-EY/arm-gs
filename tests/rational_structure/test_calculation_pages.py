from decimal import Decimal
from io import BytesIO

import pytest
from flask.templating import render_template
from openpyxl import Workbook
from werkzeug.datastructures import MultiDict

from test_technical_characteristics import database, http_client
from app.extensions import db
from app.rational_structure.models import CalculationWorkbook
from app.rational_structure.models import (
    RationalStructureCalculation,
    RationalStructureCalculationParameter,
    RationalStructureCalculationFunctional,
    RationalStructureCalculationZone,
    RationalStructureCalculationTransferSection,
    RationalStructureCalculationTransferCell,
    RationalStructureCalculationTechnology,
)
from app.rational_structure.services.equipment_runtime_services import read_equipment_runtime_workbook, build_equipment_runtime_context
from app.rational_structure.services.marginal_price_services import read_marginal_price_workbook, build_marginal_price_context, TERRITORY_SHEETS


def runtime_bytes():
    book = Workbook()
    sheet = book.active
    sheet.title = "Расчет"
    for col, label in ((1, "Энергозона"), (3, "Код оборудования"), (4, "Год отчетности"),
                       (7, "Станция"), (40, "Средняя наработка")):
        sheet.cell(1, col, label)
    for index, (zone, station) in enumerate(((1, "ТЭЦ Альфа"), (2, "ТЭЦ Бета")), 2):
        for col, value in ((1, zone), (3, f"00{index}"), (4, 2024), (7, station), (14, 0), (40, 7840), (63, "#N/A")):
            sheet.cell(index, col, value)
    summary = book.create_sheet("Лист2")
    summary["D2"] = 2025
    summary["B3"] = "Первый ресурс"
    summary["B4"] = "К-200"
    summary["C4"] = "МВт"
    summary["D4"] = 420
    stream = BytesIO()
    book.save(stream)
    book.close()
    return stream.getvalue()


def price_bytes():
    book = Workbook()
    book.remove(book.active)
    for name in TERRITORY_SHEETS.values():
        sheet = book.create_sheet(name)
        sheet["A2"] = "ОЭС " + name
        sheet["B4"] = "Номер ступени"
        sheet["C4"] = "Цена"
        sheet["D4"] = "Станция"
        sheet["Q4"] = "Годовая энергия"
        for row, year, step in ((5, 2042, 1), (6, None, 2), (7, 2041, 1)):
            for col, value in ((1, year), (2, step), (3, 1.23456789), (4, name + " станция"), (16, 100), (17, 200 if row != 6 else None)):
                sheet.cell(row, col, value)
        sheet.merge_cells("A5:A6")
    stream = BytesIO()
    book.save(stream)
    book.close()
    return stream.getvalue()


def test_worktime_preserves_codes_zeros_errors_and_summary():
    data = read_equipment_runtime_workbook(runtime_bytes())
    row = data["calculation"]["rows"][0]
    assert row["values"]["C"] == "002"
    assert row["values"]["N"] == 0
    assert row["values"]["BK"] == "#N/A"
    assert row["errors"] == ["BK"]
    assert data["calculation"]["error_count"] == 2
    assert data["summary"]["rows"][1]["values"]["D"] == 420


def test_cached_empty_string_is_not_an_excel_error():
    from zipfile import ZipFile
    from xml.etree import ElementTree as ET
    from app.rational_structure.services.calculation_workbook_services import open_calculation_workbook, read_calculation_table
    book = Workbook()
    sheet = book.active
    sheet.append(["Название", "Значение"])
    sheet.append(["Пустой результат", '=IF(1=1,"",5)'])
    sheet.append(["Нет сохраненного результата", "=1+2"])
    source = BytesIO()
    book.save(source)
    book.close()
    result = BytesIO()
    namespace = {"s": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    with ZipFile(source) as original, ZipFile(result, "w") as output:
        for name in original.namelist():
            data = original.read(name)
            if name == "xl/worksheets/sheet1.xml":
                root = ET.fromstring(data)
                root.find('.//s:c[@r="B2"]', namespace).set("t", "str")
                data = ET.tostring(root)
            output.writestr(name, data)
    values = open_calculation_workbook(result.getvalue(), data_only=True)
    formulas = open_calculation_workbook(result.getvalue(), data_only=False)
    try:
        table = read_calculation_table(values.active, formulas.active, header_row=1, start_row=2,
                                       end_column=2, required_column=1)
        assert table["rows"][0]["values"]["B"] is None
        assert table["rows"][0]["errors"] == []
        assert table["rows"][1]["errors"] == ["B"]
    finally:
        values.close()
        formulas.close()


def test_price_carries_merged_year_to_all_periods_and_keeps_precision():
    data = read_marginal_price_workbook(price_bytes())
    assert set(data) == set(TERRITORY_SHEETS)
    assert [row["values"]["A"] for row in data["east"]["rows"]] == [2042, 2042, 2041]
    assert data["east"]["rows"][0]["values"]["C"] == '1.23456789'
    assert data["east"]["rows"][1]["values"]["Q"] is None


@pytest.mark.parametrize("reader", [read_equipment_runtime_workbook, read_marginal_price_workbook])
def test_invalid_book_is_actionable_error(reader):
    with pytest.raises(ValueError, match="Не удалось прочитать"):
        reader(b"not an xlsx")


@pytest.fixture
def calculation_database(database):
    from app.fuel.models.fue_equipment_group_fuel_param_model import EquipmentGroupFuelParam
    from app.fuel.models.fue_equipment_group_model import EquipmentGroup
    from app.fuel.models.fue_equipment_group_set_model import EquipmentGroupSet
    from app.fuel.models.fue_equipment_group_set_station_model import EquipmentGroupSetStation
    from app.fuel.models.fue_machine_fuel_param_model import MachineFuelParam
    from app.generation.models.machine.machine_model import Machine
    from app.generation.models.machine.machine_power_model import MachinePower
    from app.generation.models.station.station_model import Station
    from app.generation.prospective_places.models import (
        MachineProspectivePlaceAES,
        ProspectivePlaceTypeAES,
        ProspectivePlaceTypeGAES,
        ProspectivePlaceTypeGES,
        StationProspectivePlaceAES,
        StationProspectivePlaceGAES,
        StationProspectivePlaceGES,
    )
    from app.rational_structure.models import TechnicalInspectionCode
    from app.refdata.models.energy_systems.energy_zone_model import EnergyZone
    from app.refdata.models.fuels.fuel_model import Fuel
    from app.refdata.models.years.year_feature_model import YearFeature
    from app.refdata.models.years.year_service_model import YearService
    from app.refdata.models.refdata_for_stations.station.station_type_model import StationType
    from app.refdata.models.refdata_for_stations.technologies.technology_availability_model import TechnologyAvailability
    from app.refdata.models.refdata_for_stations.technologies.equipment_group_model import EquipmentGroupType
    from app.refdata.models.refdata_for_stations.technologies.equipment_group_technology_model import EquipmentGroupTechnology
    from app.refdata.models.territories.regional_district_model import RegionalDistrict
    from config import SCHEMA_FUEL

    schema_map = dict(db.engine.get_execution_options()['schema_translate_map'], **{SCHEMA_FUEL: None})
    db.engine.update_execution_options(schema_translate_map=schema_map)
    for model in (
                  YearFeature, YearService, CalculationWorkbook, Fuel, StationType, EnergyZone, RegionalDistrict,
                  TechnologyAvailability, EquipmentGroupType, EquipmentGroupTechnology,
                  ProspectivePlaceTypeAES, ProspectivePlaceTypeGES,
                  ProspectivePlaceTypeGAES, StationProspectivePlaceAES, MachineProspectivePlaceAES,
                  StationProspectivePlaceGES, StationProspectivePlaceGAES,
                  MachineFuelParam, EquipmentGroup, EquipmentGroupSet, EquipmentGroupSetStation, EquipmentGroupFuelParam,
                  RationalStructureCalculation, RationalStructureCalculationParameter,
                  RationalStructureCalculationFunctional, RationalStructureCalculationZone,
                  RationalStructureCalculationTransferSection, RationalStructureCalculationTransferCell,
                  RationalStructureCalculationTechnology):
        model.__table__.create(db.engine)
    db.session.execute(StationType.__table__.insert(), {'id': 1, 'name': 'ТЭС', 'database_version_id': 1})
    for index, label in enumerate(('Альфа', 'Бета'), 1):
        db.session.execute(EnergyZone.__table__.insert(), {
            'id': index, 'number': str(index), 'name': f'Энергозона {index}', 'database_version_id': 1})
        db.session.execute(RegionalDistrict.__table__.insert(), {
            'id': index, 'name': f'Регион {label}', 'name_full': label, 'name_rp': label, 'name_dp': label,
            'id_energy_zone': index, 'database_version_id': 1})
        db.session.execute(Station.__table__.insert(), {
            'id': index, 'name': f'ТЭЦ {label}', 'external_code': f'station-{index}',
            'id_station_type': 1, 'id_regional_district': index, 'database_version_id': 1})
        db.session.execute(Machine.__table__.insert(), {
            'id': index, 'id_station': index, 'machine_number': str(index), 'external_code': f'machine-{index}',
            'machine_name': f'Турбина {label}', 'database_version_id': 1})
        db.session.add_all([
            MachinePower(id_machine=index, year_number=2024, p_ust=0, database_version_id=1),
            TechnicalInspectionCode(machine_id=index, equipment_code=f'00{index + 1}', database_version_id=1),
        ])
    for kind, data in (("equipment_runtime", read_equipment_runtime_workbook(runtime_bytes())),
                       ("marginal_price", read_marginal_price_workbook(price_bytes()))):
        db.session.add(CalculationWorkbook(database_version_id=1, kind=kind, source_filename="source.xlsx",
                                           source_sha256="0" * 64, data=data))
    db.session.commit()
    return database


def test_worktime_filters_pagination_and_version_isolation(calculation_database):
    context = build_equipment_runtime_context(MultiDict( {"energy_zone": "2", "search": "бета", "year": "2024"}), 1)
    assert context["total"] == 1
    assert context["rows"][0]["values"]["G"] == "ТЭЦ Бета"
    assert build_equipment_runtime_context(MultiDict({"page": "999"}), 1)["page"] == 1
    assert build_equipment_runtime_context(MultiDict(), 2)["rows"] == []
    assert build_equipment_runtime_context(MultiDict(), None)["workbook"] is None


def test_price_filters_year_territory_and_version_isolation(calculation_database):
    context = build_marginal_price_context(MultiDict({"territory": "east", "year": "2042"}), 1)
    assert len(context["rows"]) == 2
    assert (context["start_year"], context["end_year"]) == (2042, 2042)
    assert context["rows"][0]["values"]["D"] == "Восток станция"
    assert build_marginal_price_context(MultiDict({"year": "2041"}), 1)["total"] == 1
    assert build_marginal_price_context(MultiDict(), 2)["rows"] == []


def test_runtime_column_filter_options_cover_rows_beyond_current_page(calculation_database, monkeypatch):
    first_page = build_equipment_runtime_context(MultiDict({"year": "2024", "per_page": "10"}), 1)
    all_rows = [{**row, "values": dict(row["values"])} for row in first_page["calculation_rows"]]
    for index in range(11):
        row = {**all_rows[-1], "values": dict(all_rows[-1]["values"])}
        row["values"]["G"] = f"ТЭЦ Extra {index}"
        row["values"]["C"] = f"EXTRA-{index}"
        all_rows.append(row)
    from app.rational_structure.services import equipment_runtime_services

    monkeypatch.setattr(equipment_runtime_services, "load_runtime_machine_rows", lambda *_args: all_rows)
    first_page = build_equipment_runtime_context(MultiDict({"year": "2024", "per_page": "10"}), 1)
    station = next(column for column in first_page["header_columns"] if column["key"] == "G")
    assert len(first_page["rows"]) == 10
    assert first_page["total"] == 13
    assert {label for _, label in station["options"]} == {"ТЭЦ Альфа", "ТЭЦ Бета"} | {
        f"ТЭЦ Extra {index}" for index in range(11)
    }

    filtered = build_equipment_runtime_context(MultiDict([
        ("year", "2024"), ("per_page", "10"), ("column_G", "ТЭЦ Extra 10"),
    ]), 1)
    assert filtered["total"] == 1
    assert filtered["rows"][0]["values"]["G"] == "ТЭЦ Extra 10"
    station = next(column for column in filtered["header_columns"] if column["key"] == "G")
    assert len(station["options"]) == 13


def test_optimization_parameters_create_save_and_copy_calculation(calculation_database):
    from app.rational_structure.services.calculation_parameters_services import (
        PARAMETERS,
        build_calculation_parameters_context,
        create_calculation,
        save_calculation_parameters,
        save_calculation_table_cell,
    )

    first = build_calculation_parameters_context(1)
    section = RationalStructureCalculationTransferSection(
        calculation_id=first["calculation"].id, name="Сечение А", source_row=1,
    )
    db.session.add(section)
    db.session.flush()
    db.session.add(RationalStructureCalculationTransferCell(
        section_id=section.id, energy_zone_id=1, membership=1,
    ))
    db.session.add(RationalStructureCalculationTechnology(
        calculation_id=first["calculation"].id, energy_zone_id=1, name="ТЭС Альфа",
        technology_number=5, source_row=1, numeric_values={"unit_power": 125.5},
    ))
    db.session.commit()
    assert first["calculation"].number == 1
    assert len(first["rows"]) == 16
    assert first["rows"][0]["value"] == "100"
    assert first["rows"][-1]["value"] == "2.86"

    values = {f"parameter_{item['key']}": item["default"] for item in PARAMETERS}
    values["parameter_gsOptimisationMainParametersKd"] = "101"
    values["parameter_gsOptimisationMainParametersDelta"] = "1,25"
    save_calculation_parameters(1, first["calculation"].id, values, "tester")
    save_calculation_table_cell(
        1, first["calculation"].id, "functional", first["functional_rows"][0]["id"], "maximum", "-3.25", "tester"
    )
    save_calculation_table_cell(
        1, first["calculation"].id, "zone", first["zone_rows"][0]["id"], "damage_price", "250", "tester"
    )

    second_calculation = create_calculation(1, "tester")
    second = build_calculation_parameters_context(1, second_calculation.id)
    assert second["calculation"].number == 2
    assert second["values"]["gsOptimisationMainParametersKd"] == "101"
    assert second["values"]["gsOptimisationMainParametersDelta"] == "1.25"
    assert second["functional_rows"][0]["maximum"] == "-3.25"
    assert second["zone_rows"][0]["damage_price"] == "250"
    assert second["transfer_rows"][0]["name"] == "Сечение А"
    assert second["transfer_rows"][0]["cells"][1]["membership"] == 1
    assert second["technology_rows"] == []
    assert not hasattr(RationalStructureCalculationTransferSection, "forward_limit")
    assert not hasattr(RationalStructureCalculationTransferSection, "reverse_limit")

    other_version = build_calculation_parameters_context(2)
    assert other_version["calculation"].number == 1
    assert other_version["values"]["gsOptimisationMainParametersKd"] == "100"
    assert other_version["functional_rows"][0]["maximum"] == "-2"
    assert other_version["zone_rows"][0]["damage_price"] == "200"


def test_optimization_parameter_validation_rejects_fractional_integer():
    from app.rational_structure.services.calculation_parameters_services import PARAMETERS, parse_parameter_values

    values = {f"parameter_{item['key']}": item["default"] for item in PARAMETERS}
    values["parameter_gsOptimisationMainParametersKp"] = "1.5"
    with pytest.raises(ValueError, match="целым числом"):
        parse_parameter_values(values)


def test_technology_tooltips_use_approved_text(calculation_database, http_client, monkeypatch):
    import re
    from html import unescape
    from app.rational_structure.routes import calculation_parameters_routes

    monkeypatch.setattr(calculation_parameters_routes, "render_template", render_template)
    client, _ = http_client
    response = client.get("/rational_structure/calculation_parameters")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    territory_link = re.search(
        r'<a[^>]+href="([^"]*territory_inputs[^"]*)"[^>]*>Исходные данные по территориям</a>',
        html,
    )
    calculation_parameters_link = re.search(
        r'<a[^>]+href="/generation/lcoe/calculation-parameters"[^>]*>Исходные параметры для расчета</a>',
        html,
    )
    territorial_coefficients_link = re.search(
        r'<a[^>]+href="/generation/lcoe/territorial-coefficients"[^>]*>Территориальные коэффициенты</a>',
        html,
    )
    assert territory_link
    assert calculation_parameters_link
    assert territorial_coefficients_link
    assert html.index("Исходные данные по территориям") < html.index("Исходные параметры для расчета")
    assert html.index("Исходные параметры для расчета") < html.index("Территориальные коэффициенты")
    assert html.index("Территориальные коэффициенты") < html.index("Коэффициент удорожания")
    assert "energy_zone_id=511" not in territory_link.group(1)
    assert "start_year=2023" not in territory_link.group(1)
    from app.rational_structure.services.calculation_parameters_services import build_calculation_parameters_context
    quantity_year = build_calculation_parameters_context(1, refresh_automatic_values=False)["technology_quantity_year"]
    expected = {
        "Pmin, о.е.": [
            "Pmin, о.е.",
            "АЭС – 1.",
            "Газовые ТЭС – 0,4; угольные ТЭС – 0,6.",
            "Для газовых и угольных ТЭС при наличии территориальных данных используется положительный остаток мощности оборудования на последний год. При отрицательном остатке применяется значение по типу топлива: 0,4 для газа и 0,6 для угля.",
            "Все остальные технологии – 0.",
        ],
        "Затраты на передачу ЕНЭС, руб./кВт.ч": [
            "Затраты на передачу ЕНЭС, руб./кВт.ч",
            "ВИЭ, ГТУ и неблочные ТЭС – 0.",
            "Все остальные технологии – 0,33.",
        ],
        "СКО": [
            "Среднеквадратическое отклонение.",
            "ВИЭ – 0,2.",
            "Все остальные технологии – 0.",
        ],
        "Ред., МВт": [
            "Ред., МВт",
            f"АЭС. Эквивалентная (средняя) мощность действующих агрегатов, действующих в текущем году и сохраняющих Руст > 0 в {quantity_year} году.",
            f"Блочные технологии. Эквивалентная (средняя) мощность агрегатов с Руст > 0 в {quantity_year} году.",
            "Неблочные технологии. 1 МВт.",
        ],
        "мин.": [
            "Мин.",
            f"АЭС. Количество агрегатов, действующих в текущем году и сохраняющих Руст > 0 в {quantity_year} году.",
            f"ГЭС, ГАЭС и ВИЭ. Учитываются агрегаты, действующие в текущем году и сохраняющие Руст > 0 в {quantity_year} году. Для технологий с единицей мощности 1 МВт используется суммарная мощность в МВт. Для планируемых вводов – 0.",
            f"Блочные ТЭС. Количество агрегатов с Руст > 0 в {quantity_year} году, в штуках.",
            f"Неблочные ТЭС. Суммарная мощность с Руст > 0 в {quantity_year} году, в МВт.",
        ],
        "мод.": [
            "Мод.",
            "Блочные ТЭС. Количество агрегатов с Руст > 0 на конец СиПР минус первый и второй ресурсы, в штуках.",
            "Неблочные ТЭС. Мощность на конец СиПР минус мощность первого и второго ресурсов, в МВт.",
            "Ресурсы берутся из листа «Состав генерирующего оборудования» на 2024 год. Для агрегата с двумя событиями учитывается только более раннее.",
            "Все остальные технологии. 0.",
        ],
        "макс.": [
            "Макс.",
            f"АЭС. Количество агрегатов с положительной Руст в {quantity_year} году, включая планируемые вводы.",
            f"ГЭС и ГАЭС. Суммарная мощность агрегатов с положительной Руст в {quantity_year} году по этой строке, в МВт.",
            f"ВИЭ. Суммарная мощность агрегатов ВЭС и СЭС с положительной Руст в {quantity_year} году, в МВт.",
            "Доступность «закрытая». Мин. + мод.",
            "Остальные технологии. Значение задается вручную.",
        ],
    }
    for label, texts in expected.items():
        match = re.search(r'title="([^"]*)" aria-label="Формула для столбца ' + re.escape(label) + r'"', html)
        assert match is not None
        blocks = re.findall(r'<(?:p|li)\b[^>]*>(.*?)</(?:p|li)>', match.group(1))
        assert [unescape(re.sub(r'<[^>]*>', '', block)) for block in blocks] == texts


def test_optimization_parameters_page_renders_editable_two_column_table(calculation_database, http_client, monkeypatch):
    from flask.templating import render_template
    from app.rational_structure.routes import calculation_parameters_routes

    monkeypatch.setattr(calculation_parameters_routes, "render_template", render_template)
    client, _ = http_client
    response = client.get("/rational_structure/calculation_parameters")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "Параметры оптимизации" in html
    assert "Параметр</th><th scope=\"col\">Значение" in html
    assert "Кол-во циклов расчета" in html
    assert 'name="parameter_gsOptimisationMainParametersKd"' in html
    assert 'value="100"' in html
    assert 'class="table table-bordered table-striped table-hover rs-data-table rs-optimization-table rs-optimization-parameters-table"' in html
    assert 'class="form-control rs-cell-input rs-number-input rs-optimization-input"' in html
    assert 'class="d-flex justify-content-end gap-2 w-100 mb-2"' in html
    assert 'class="rs-optimization-toolbar"' in html
    assert "Данные для расчета" in html
    assert "Данные для расчета рациональной структуры" in html
    assert 'class="rs-optimization-tables-grid"' in html
    assert html.index("Параметры оптимизации") < html.index("Функционалы")
    assert html.index('id="functionals-title"') < html.index('id="energy-zones-title"')
    assert html.index('id="energy-zones-title"') < html.index("Матрица МСК")
    assert html.index("Матрица МСК") < html.index("Технологии")
    assert "ПР, МВт" not in html
    assert "ОБР, МВт" not in html
    assert 'data-save-table="functional" data-row-id=' in html
    assert 'data-field="name"' not in html
    assert 'data-field="unit"' not in html
    assert "Функционалы" in html
    assert "Энергозоны" in html
    assert "Цена ущерба" in html
    assert "МДП(обр)" in html
    assert "Отн. недоотпуск" in html
    assert 'data-save-table="functional"' in html
    assert 'data-save-table="zone"' in html
    assert "Матрица МСК" in html
    assert "Матрица МСК не заполнена для этого расчета." in html
    assert "Матрица МСК и МДП не заполнена для этого расчета." not in html
    assert "Технологии" in html
    assert 'rs-technology-formula-info' in html
    assert 'включая планируемые вводы' in html
    assert 'rs-technology-populate-button' not in html
    assert 'data-populate-field="unit_power"' not in html
    assert 'data-populate-field="quantity_min"' not in html
    assert "createdAt" not in html
    assert "serialVersionUID" not in html
    assert "gsZonesName" not in html
    assert "Номер расчета:" not in html
    assert "calculation_parameters_live_save.js" in html
    assert 'id="calculation-energy-zones-toggle"' in html
    assert 'aria-expanded="false" aria-pressed="false" aria-controls="calculation-energy-zone-tables"' in html
    assert 'id="calculation-energy-zone-tables" hidden' in html
    assert 'id="calculation-parameters-toggle"' in html
    assert 'aria-expanded="false" aria-pressed="false" aria-controls="calculation-parameters-tables"' in html
    assert 'id="calculation-parameters-tables" hidden' in html
    assert html.index('id="calculation-energy-zones-toggle"') < html.index('id="calculation-parameters-toggle"')
    parameters_start = html.index('id="calculation-parameters-tables"')
    energy_zone_start = html.index('id="calculation-energy-zone-tables"')
    technology_start = html.index('<section class="rs-optimization-panel rs-optimization-panel--full"')
    parameters_panel = html[parameters_start:energy_zone_start]
    energy_zone_panel = html[energy_zone_start:technology_start]
    assert "Параметры оптимизации" in parameters_panel and "Функционалы" in parameters_panel
    assert "Энергозоны" not in parameters_panel and "Матрица МСК" not in parameters_panel
    assert "Энергозоны" in energy_zone_panel and "Матрица МСК" in energy_zone_panel
    assert "Параметры оптимизации" not in energy_zone_panel and "Функционалы" not in energy_zone_panel
    assert '</div>\n\n        <section class="rs-optimization-panel rs-optimization-panel--full" aria-labelledby="technologies-title">' in html
    assert html.index("Версия БД:") < html.index("Создать новый расчет") < html.index("Параметры расчета")
    assert "Создать новый расчет" in html


def test_transfer_section_names_render_arrows(calculation_database, http_client, monkeypatch):
    from app.rational_structure.routes import calculation_parameters_routes
    from app.rational_structure.services.calculation_parameters_services import build_calculation_parameters_context

    monkeypatch.setattr(calculation_parameters_routes, "render_template", render_template)
    client, _ = http_client
    calculation = build_calculation_parameters_context(1)["calculation"]
    db.session.add(RationalStructureCalculationTransferSection(
        calculation_id=calculation.id, name="1--3", source_row=1,
    ))
    db.session.commit()

    response = client.get(f"/rational_structure/calculation_parameters?calculation_id={calculation.id}")
    html = response.get_data(as_text=True)
    assert response.status_code == 200
    assert "<th scope=\"row\">1→3</th>" in html
    assert "<th scope=\"row\">1--3</th>" not in html


def test_calculation_technology_formula_tooltips_are_structured(calculation_database, http_client, monkeypatch):
    from flask.templating import render_template
    from app.rational_structure.routes import calculation_parameters_routes

    monkeypatch.setattr(calculation_parameters_routes, "render_template", render_template)
    original_context_builder = calculation_parameters_routes.build_calculation_parameters_context

    def context_with_zone_rows(*args, **kwargs):
        context = original_context_builder(*args, **kwargs)
        context["technology_rows"] = [
            {"id": 101, "energy_zone_id": 1, "zone_number": "1", "name": "ТЭС 1", "technology_number": 1, "is_closed": False, "numeric_values": {}},
            {"id": 102, "energy_zone_id": 1, "zone_number": "1", "name": "ТЭС 2", "technology_number": 2, "is_closed": True, "numeric_values": {}},
            {"id": 103, "energy_zone_id": 2, "zone_number": "2", "name": "ГЭС", "technology_number": 1, "is_closed": False, "numeric_values": {}},
        ]
        return context

    monkeypatch.setattr(calculation_parameters_routes, "build_calculation_parameters_context", context_with_zone_rows)
    client, _ = http_client
    response = client.get("/rational_structure/calculation_parameters")

    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert html.count('class="btn btn-link p-0 border-0 bi bi-info-circle text-primary rs-technology-formula-info"') == 14
    assert 'aria-label="Как рассчитывается эмиссия CO₂"' in html
    assert "Расчет эмиссии СО₂" in html
    assert "Расчет КИУМ" in html
    assert "Формулы расчета вероятности простоя" in html
    assert "Для планируемых АЭС значения берутся из карточки ТЭП." in html
    assert "одноименных полей таблицы «Относительная продолжительность плановых простоев» карточки ТЭП." in html
    assert "ОЗП = ВЛП = вероятность аварийного простоя + относительная продолжительность планового простоя." in html
    assert "ОЗП = вероятность аварийного простоя + относительная продолжительность планового простоя / 2" in html
    assert "ВЛП = вероятность аварийного простоя + относительная продолжительность планового простоя × 1,5." in html
    assert "<strong>Остальные технологии.</strong> ОЗП = ВЛП = 0." in html
    assert "&lt;strong&gt;АЭС и ТЭС:&lt;/strong&gt; 1." in html
    assert "&lt;strong&gt;ВЭС:&lt;/strong&gt; 0,28." in html
    assert "&lt;strong&gt;СЭС:&lt;/strong&gt; 0,17." in html
    assert "&lt;strong&gt;Энергозоны с комбинированным размещением ВЭС и СЭС:&lt;/strong&gt; средний КИУМ ВЭС и СЭС" in html
    assert "Расчет удельных капитальных затрат" in html
    assert "Удельные капиталовложения * территориальный коэффициент * коэффициент удорожания." in html
    assert "исходных параметров LCOE" in html
    assert "Значение берется из строки «Удельные затраты на модернизацию (продление ресурса)» страницы исходных параметров для расчета." in html
    assert "ОЗП, ТЭЦ." in html
    assert "ОЗП, КЭС." in html
    assert "ВЛП, ТЭЦ и КЭС." in html
    assert "Заполняются только для АЭС и ТЭС. Для остальных технологий – 0." in html
    assert "строки «Удельная топливная составляющая» таблицы исходных параметров LCOE" in html
    assert "по группе оборудования, например ВВЭР-1200 (1100)" in html
    assert "Для АЭС с закрытой технологией" in html
    assert "Значения ОЗП и ВЛП берутся из строки «Удельная топливная составляющая» таблицы исходных параметров LCOE." in html
    assert "При мощности менее 1000 МВт используется столбец «АЭС-600», при мощности 1000 МВт и выше – столбец «АЭС-1200»" in html
    assert "&lt;strong&gt;Для ТЭС:&lt;/strong&gt;" in html
    assert "Для технологий с «ТЭЦ» в названии: расход топлива из строки «на отпуск электроэнергии в теплофикационном цикле» таблицы исходных параметров LCOE" in html
    assert "Удельный расход топлива на отпуск электрической энергии в кондесационном цикле" in html
    assert "для газа – цена из строки «Средняя цена газа», для угля – цена из строки «Средняя цена угля» таблицы исходных данных территории для своей энергозоны" in html
    assert "за последний год Генеральной схемы." in html
    assert "/ 1 000 000" not in html
    assert html.count('data-bs-html="true"') == 14
    assert html.count('data-bs-custom-class="rs-calculation-formula-tooltip"') == 14
    assert 'aria-label="Формула для столбца Pmin, о.е."' in html
    assert 'aria-label="Формула для столбца мод."' in html
    assert 'aria-label="Как рассчитываются топливные затраты"' in html
    assert html.count("<ul class='rs-formula-tip__list'>") == 8
    assert 'aria-label="Формулы расчета вероятности простоя"' in html
    assert 'Все остальные технологии</strong> – 0.' in html
    assert 'aria-label="Формула для столбца СКО"' in html
    assert "<p class='rs-formula-tip__heading'>Среднеквадратическое отклонение.</p>" in html
    assert '<li><strong>ВИЭ</strong> – 0,2.</li>' in html
    assert 'Доступность «закрытая».</strong> Мин. + мод.' in html
    assert 'class="rs-energy-zone-divider"' not in html
    assert html.count("rs-energy-zone-last-row") == 2
    row_101_start = html.rfind('<tr', 0, html.index('data-row-id="101"'))
    row_101_end = html.index('</tr>', html.index('data-row-id="101"'))
    row_102_start = html.rfind('<tr', 0, html.index('data-row-id="102"'))
    row_102_end = html.index('</tr>', html.index('data-row-id="102"'))
    assert "rs-energy-zone-last-row" in html[row_102_start:row_102_end]
    row_103_start = html.rfind('<tr', 0, html.index('data-row-id="103"'))
    row_103_end = html.index('</tr>', html.index('data-row-id="103"'))
    assert "rs-energy-zone-last-row" in html[row_103_start:row_103_end]
    assert 'class="rs-technology-open"' in html[row_101_start:row_101_end]
    assert 'class="rs-technology-closed rs-energy-zone-last-row"' in html[row_102_start:row_102_end]
    assert 'class="rs-technology-open rs-energy-zone-last-row"' in html[row_103_start:row_103_end]


def test_removed_territory_technologies_page_and_cell_route_return_not_found(calculation_database, http_client):
    client, _ = http_client
    page = client.get("/rational_structure/territory_technologies?sheet=transfers&rounding_digits=1")
    cell = client.patch("/rational_structure/territory_technologies/cell", json={})
    assert page.status_code == 404
    assert cell.status_code == 404


def test_calculation_selection_uses_current_version_when_url_has_other_version_id(calculation_database, http_client, monkeypatch):
    from flask.templating import render_template
    from app.rational_structure.routes import calculation_parameters_routes
    from app.rational_structure.services.calculation_parameters_services import build_calculation_parameters_context

    monkeypatch.setattr(calculation_parameters_routes, "render_template", render_template)
    monkeypatch.setattr(calculation_parameters_routes, "get_current_db_version_id", lambda: 2)
    client, _ = http_client
    other_version_calculation = build_calculation_parameters_context(1)["calculation"]

    response = client.get(
        f"/rational_structure/calculation_parameters?calculation_id={other_version_calculation.id}"
    )
    assert response.status_code == 302
    target = response.headers["Location"]
    assert "calculation_id=" in target
    assert client.get(target).status_code == 200
    current_version_calculation = build_calculation_parameters_context(2)["calculation"]
    assert f"calculation_id={current_version_calculation.id}" in target


def test_optimization_parameter_autosave_endpoint(calculation_database, http_client, monkeypatch):
    import re
    from flask.templating import render_template
    from app.rational_structure.routes import calculation_parameters_routes
    from app.rational_structure.services.calculation_parameters_services import build_calculation_parameters_context
    from app.rational_structure.services import calculation_parameters_services

    from app.refdata.models.refdata_for_stations.technologies.technology_type_model import TechnologyType

    TechnologyType.__table__.create(db.engine, checkfirst=True)
    db.session.execute(TechnologyType.__table__.insert(), {
        "id": 501, "name": "ГЭС", "display_order": 1, "database_version_id": 1,
    })
    monkeypatch.setattr(calculation_parameters_services, "_technology_quantity_year", lambda _version_id: None)
    monkeypatch.setattr(
        calculation_parameters_routes,
        "_technology_modernization_cost_for_row",
        lambda *_args: Decimal("0"),
    )
    monkeypatch.setattr(calculation_parameters_routes, "render_template", render_template)
    client, _ = http_client
    calculation = build_calculation_parameters_context(1)["calculation"]
    section = RationalStructureCalculationTransferSection(
        calculation_id=calculation.id, name="Сечение API", source_row=1,
    )
    calculation.transfer_sections.append(section)
    db.session.flush()
    transfer_cell = RationalStructureCalculationTransferCell(
        energy_zone_id=1, membership=0,
    )
    section.cells.append(transfer_cell)
    technology = RationalStructureCalculationTechnology(
        energy_zone_id=1, name="Технология API", technology_number=3,
        technology_type_id=501, source_row=1,
        numeric_values={
            "unit_power": 2335.2,
            "capital_cost": 158.3707942611767,
            "capital_cost_manual": True,
        },
    )
    calculation.technologies.append(technology)
    db.session.commit()
    assert len(build_calculation_parameters_context(1, calculation.id)["technology_rows"]) == 1
    response = client.get(f"/rational_structure/calculation_parameters?calculation_id={calculation.id}")
    token = re.search(r'name="csrf_token" type="hidden" value="([^"]+)"', response.get_data(as_text=True))
    assert token is not None
    page = response.get_data(as_text=True)
    assert "Матрица МСК" in page
    assert "Технология API" in page
    assert 'data-save-table="transfer_cell"' in page
    assert 'data-save-table="transfer_section"' not in page
    assert 'data-save-table="technology"' in page
    capital_cost_input = re.search(r'<input[^>]*data-field="capital_cost"[^>]*>', page)
    assert capital_cost_input is not None
    assert "readonly" not in capital_cost_input.group(0)
    assert 'min="0"' in capital_cost_input.group(0)
    assert 'value="158.4"' in capital_cost_input.group(0)
    modernization_cost_input = re.search(r'<input[^>]*data-field="modernization_cost"[^>]*>', page)
    assert modernization_cost_input is not None
    assert "readonly" not in modernization_cost_input.group(0)
    assert 'min="0"' in modernization_cost_input.group(0)
    assert 'value="0"' in modernization_cost_input.group(0)
    fuel_cost_input = re.search(r'<input[^>]*data-field="fuel_cost_winter"[^>]*>', page)
    assert fuel_cost_input is not None
    assert "readonly" not in fuel_cost_input.group(0)
    assert 'value="0"' in fuel_cost_input.group(0)
    assert "КИУМ / I" in page
    assert 'value="2335"' in page
    assert 'value="2 335.2"' not in page
    for field in ("co2_per_fuel", "co2_per_energy"):
        co2_input = re.search(rf'<input[^>]*data-field="{field}"[^>]*>', page)
        assert co2_input is not None
        assert "readonly" not in co2_input.group(0)
        assert 'step="1"' in co2_input.group(0)
        assert 'min="0"' in co2_input.group(0)

    saved = client.post(
        f"/rational_structure/calculation_parameters?calculation_id={calculation.id}",
        json={
            "database_version_id": "1",
            "parameter_key": "gsOptimisationMainParametersDelta",
            "value": "1.35",
        },
        headers={"X-CSRFToken": token.group(1), "X-Requested-With": "XMLHttpRequest"},
    )
    assert saved.status_code == 200
    assert saved.json == {"ok": True, "value": "1.35"}

    invalid = client.post(
        f"/rational_structure/calculation_parameters?calculation_id={calculation.id}",
        json={
            "database_version_id": "1",
            "parameter_key": "gsOptimisationMainParametersKp",
            "value": "1.5",
        },
        headers={"X-CSRFToken": token.group(1), "X-Requested-With": "XMLHttpRequest"},
    )
    assert invalid.status_code == 400
    assert invalid.json["ok"] is False

    for field, value in (("co2_per_fuel", "100"), ("co2_per_energy", "101")):
        co2_field_saved = client.post(
            f"/rational_structure/calculation_parameters?calculation_id={calculation.id}",
            json={
                "database_version_id": "1",
                "table": "technology",
                "row_id": technology.id,
                "field": field,
                "value": value,
            },
            headers={"X-CSRFToken": token.group(1), "X-Requested-With": "XMLHttpRequest"},
        )
        assert co2_field_saved.status_code == 200
        assert co2_field_saved.json == {"ok": True, "value": value}

    fractional_co2_rejected = client.post(
        f"/rational_structure/calculation_parameters?calculation_id={calculation.id}",
        json={
            "database_version_id": "1",
            "table": "technology",
            "row_id": technology.id,
            "field": "co2_per_energy",
            "value": "100.5",
        },
        headers={"X-CSRFToken": token.group(1), "X-Requested-With": "XMLHttpRequest"},
    )
    assert fractional_co2_rejected.status_code == 400

    table_context = build_calculation_parameters_context(1, calculation.id)
    technology_values = table_context["technology_rows"][0]["audit_numeric_values"]
    assert technology_values["co2_per_fuel"] == "100"
    assert technology_values["co2_per_energy"] == "101"
    functional = table_context["functional_rows"][0]
    zone = table_context["zone_rows"][0]
    functional_name_rejected = client.post(
        f"/rational_structure/calculation_parameters?calculation_id={calculation.id}",
        json={
            "database_version_id": "1",
            "table": "functional",
            "row_id": functional["id"],
            "field": "name",
            "value": "Измененное название",
        },
        headers={"X-CSRFToken": token.group(1), "X-Requested-With": "XMLHttpRequest"},
    )
    assert functional_name_rejected.status_code == 400

    functional_unit_rejected = client.post(
        f"/rational_structure/calculation_parameters?calculation_id={calculation.id}",
        json={
            "database_version_id": "1",
            "table": "functional",
            "row_id": functional["id"],
            "field": "unit",
            "value": "Измененная единица",
        },
        headers={"X-CSRFToken": token.group(1), "X-Requested-With": "XMLHttpRequest"},
    )
    assert functional_unit_rejected.status_code == 400

    functional_saved = client.post(
        f"/rational_structure/calculation_parameters?calculation_id={calculation.id}",
        json={
            "database_version_id": "1",
            "table": "functional",
            "row_id": functional["id"],
            "field": "maximum",
            "value": "-2.75",
        },
        headers={"X-CSRFToken": token.group(1), "X-Requested-With": "XMLHttpRequest"},
    )
    assert functional_saved.status_code == 200
    assert functional_saved.json == {"ok": True, "value": "-2.75"}

    zone_saved = client.post(
        f"/rational_structure/calculation_parameters?calculation_id={calculation.id}",
        json={
            "database_version_id": "1",
            "table": "zone",
            "row_id": zone["id"],
            "field": "slope",
            "value": "0.75",
        },
        headers={"X-CSRFToken": token.group(1), "X-Requested-With": "XMLHttpRequest"},
    )
    assert zone_saved.status_code == 200
    assert zone_saved.json == {"ok": True, "value": "0.75"}

    invalid_status = client.post(
        f"/rational_structure/calculation_parameters?calculation_id={calculation.id}",
        json={
            "database_version_id": "1",
            "table": "functional",
            "row_id": functional["id"],
            "field": "status",
            "value": "2",
        },
        headers={"X-CSRFToken": token.group(1), "X-Requested-With": "XMLHttpRequest"},
    )
    assert invalid_status.status_code == 400

    transfer_saved = client.post(
        f"/rational_structure/calculation_parameters?calculation_id={calculation.id}",
        json={
            "database_version_id": "1", "table": "transfer_cell", "row_id": transfer_cell.id,
            "field": "membership", "value": "1",
        },
        headers={"X-CSRFToken": token.group(1), "X-Requested-With": "XMLHttpRequest"},
    )
    assert transfer_saved.status_code == 200
    assert transfer_saved.json == {"ok": True, "value": "1"}

    technology_saved = client.post(
        f"/rational_structure/calculation_parameters?calculation_id={calculation.id}",
        json={
            "database_version_id": "1", "table": "technology", "row_id": technology.id,
            "field": "capacity_factor_1", "value": "125.5",
        },
        headers={"X-CSRFToken": token.group(1), "X-Requested-With": "XMLHttpRequest"},
    )
    assert technology_saved.status_code == 200
    assert technology_saved.json == {"ok": True, "value": "125.5"}
    assert technology.numeric_values["capacity_factor_1_manual"] is True

    fuel_cost_saved = client.post(
        f"/rational_structure/calculation_parameters?calculation_id={calculation.id}",
        json={
            "database_version_id": "1", "table": "technology", "row_id": technology.id,
            "field": "fuel_cost_winter", "value": "1.23",
        },
        headers={"X-CSRFToken": token.group(1), "X-Requested-With": "XMLHttpRequest"},
    )
    assert fuel_cost_saved.status_code == 200
    assert fuel_cost_saved.json == {"ok": True, "value": "1.23"}
    assert technology.numeric_values["fuel_cost_winter_manual"] is True

    fixed_cost_saved = client.post(
        f"/rational_structure/calculation_parameters?calculation_id={calculation.id}",
        json={
            "database_version_id": "1", "table": "technology", "row_id": technology.id,
            "field": "fixed_cost", "value": "7.32",
        },
        headers={"X-CSRFToken": token.group(1), "X-Requested-With": "XMLHttpRequest"},
    )
    assert fixed_cost_saved.status_code == 200
    assert fixed_cost_saved.json == {"ok": True, "value": "7.32"}
    assert technology.numeric_values["fixed_cost_manual"] is True

    capital_cost_saved = client.post(
        f"/rational_structure/calculation_parameters?calculation_id={calculation.id}",
        json={
            "database_version_id": "1", "table": "technology", "row_id": technology.id,
            "field": "capital_cost", "value": "99.9",
        },
        headers={"X-CSRFToken": token.group(1), "X-Requested-With": "XMLHttpRequest"},
    )
    assert capital_cost_saved.status_code == 200
    assert capital_cost_saved.json == {
        "ok": True,
        "value": "99.9",
        "updates": {"modernization_cost": "0"},
    }
    assert technology.numeric_values["capital_cost"] == 99.9
    assert technology.numeric_values["capital_cost_manual"] is True
    assert "modernization_cost" not in technology.numeric_values
    modernization_cost_rejected = client.post(
        f"/rational_structure/calculation_parameters?calculation_id={calculation.id}",
        json={
            "database_version_id": "1", "table": "technology", "row_id": technology.id,
            "field": "modernization_cost", "value": "12.3",
        },
        headers={"X-CSRFToken": token.group(1), "X-Requested-With": "XMLHttpRequest"},
    )
    assert modernization_cost_rejected.status_code == 400
    negative_capital_cost = client.post(
        f"/rational_structure/calculation_parameters?calculation_id={calculation.id}",
        json={
            "database_version_id": "1", "table": "technology", "row_id": technology.id,
            "field": "capital_cost", "value": "-0.1",
        },
        headers={"X-CSRFToken": token.group(1), "X-Requested-With": "XMLHttpRequest"},
    )
    assert negative_capital_cost.status_code == 400

    monkeypatch.setattr(
        calculation_parameters_routes,
        "populate_calculation_technology_field",
        lambda _version_id, _calculation_id, _field, _username: {str(technology.id): "125.5"},
    )
    populated = client.post(
        f"/rational_structure/calculation_parameters?calculation_id={calculation.id}",
        json={
            "database_version_id": "1",
            "action": "populate_technology_field",
            "field": "unit_power",
        },
        headers={"X-CSRFToken": token.group(1), "X-Requested-With": "XMLHttpRequest"},
    )
    assert populated.status_code == 200
    assert populated.json == {"ok": True, "values": {str(technology.id): "125.5"}, "count": 1}

    refreshed = build_calculation_parameters_context(1, calculation.id)
    assert refreshed["values"]["gsOptimisationMainParametersDelta"] == "1.35"
    assert refreshed["functional_rows"][0]["maximum"] == "-2.75"
    assert refreshed["zone_rows"][0]["slope"] == "0.75"
    assert refreshed["transfer_rows"][0]["cells"][1]["membership"] == 1
    assert refreshed["technology_rows"][0]["numeric_values"]["capacity_factor_1"] == "125.50"
    assert refreshed["technology_rows"][0]["numeric_values"]["unit_power"] == "2335"
    assert refreshed["technology_rows"][0]["numeric_values"]["capital_cost"] == "99.9"
    assert refreshed["technology_rows"][0]["numeric_values"]["fuel_cost_winter"] == "1.23"


def test_thermal_modernization_cost_tracks_capital_cost_and_accepts_manual_override(
    calculation_database, http_client, monkeypatch,
):
    import re

    from flask.templating import render_template
    from app.rational_structure.routes import calculation_parameters_routes
    from app.rational_structure.services import calculation_parameters_services
    from app.rational_structure.services.calculation_parameters_services import build_calculation_parameters_context

    monkeypatch.setattr(calculation_parameters_routes, "render_template", render_template)
    monkeypatch.setattr(calculation_parameters_services, "_technology_quantity_year", lambda _version: None)
    client, _ = http_client
    context = build_calculation_parameters_context(1)
    calculation = context["calculation"]
    technology = RationalStructureCalculationTechnology(
        energy_zone_id=context["energy_zones"][0].id,
        name="бл. ПГУ-КЭС газ",
        technology_number=900,
        source_row=900,
        numeric_values={"capital_cost": 100.0, "capital_cost_manual": True},
    )
    calculation.technologies.append(technology)
    db.session.commit()

    response = client.get(f"/rational_structure/calculation_parameters?calculation_id={calculation.id}")
    page = response.get_data(as_text=True)
    token = re.search(r'name="csrf_token" type="hidden" value="([^"]+)"', page)
    modernization_input = re.search(
        rf'<input[^>]*data-row-id="{technology.id}"[^>]*data-field="modernization_cost"[^>]*>',
        page,
    )
    assert response.status_code == 200
    assert token is not None
    assert modernization_input is not None
    assert "readonly" not in modernization_input.group(0)
    assert 'min="0"' in modernization_input.group(0)
    assert 'value="60.0"' in modernization_input.group(0)
    assert "modernization_cost" not in technology.numeric_values

    saved = client.post(
        f"/rational_structure/calculation_parameters?calculation_id={calculation.id}",
        json={
            "database_version_id": "1", "table": "technology", "row_id": technology.id,
            "field": "capital_cost", "value": "123.45",
        },
        headers={"X-CSRFToken": token.group(1), "X-Requested-With": "XMLHttpRequest"},
    )
    assert saved.status_code == 200
    assert saved.json == {
        "ok": True,
        "value": "123.45",
        "updates": {"modernization_cost": "74.1"},
    }
    assert "modernization_cost" not in technology.numeric_values

    manual_override = client.post(
        f"/rational_structure/calculation_parameters?calculation_id={calculation.id}",
        json={
            "database_version_id": "1", "table": "technology", "row_id": technology.id,
            "field": "modernization_cost", "value": "81.25",
        },
        headers={"X-CSRFToken": token.group(1), "X-Requested-With": "XMLHttpRequest"},
    )
    assert manual_override.status_code == 200
    assert manual_override.json == {"ok": True, "value": "81.25"}
    assert technology.numeric_values["modernization_cost_manual"] is True
    refreshed = build_calculation_parameters_context(
        1, calculation.id, refresh_automatic_values=False
    )
    refreshed_thermal_row = next(
        row for row in refreshed["technology_rows"] if row["id"] == technology.id
    )
    assert refreshed_thermal_row["numeric_values"]["modernization_cost"] == "81.3"


@pytest.mark.parametrize("builder,args", [
    (build_equipment_runtime_context, {"energy_zone": "999"}),
    (build_equipment_runtime_context, {"sheet": "invalid"}),
    (build_marginal_price_context, {"territory": "invalid"}),
    (build_marginal_price_context, {"year": "1900"}),
    (build_marginal_price_context, {"start_year": "1900"}),
    (build_marginal_price_context, {"end_year": "not-a-year"}),
])
def test_invalid_filters_return_bad_request(calculation_database, builder, args):
    from werkzeug.exceptions import BadRequest
    with pytest.raises(BadRequest):
        builder(MultiDict(args), 1)


@pytest.mark.parametrize("path,expected", [
    ("equipment_runtime", "ТЭЦ Альфа"), ("equipment_runtime?sheet=summary", "Первый ресурс"),
    ("marginal_price?territory=east&year=2042", "Восток станция"),
])
def test_real_templates_render_source_values_and_styles(calculation_database, http_client, monkeypatch, path, expected):
    from app.rational_structure.routes import equipment_runtime_routes, marginal_price_routes
    monkeypatch.setattr(equipment_runtime_routes, "render_template", render_template)
    monkeypatch.setattr(marginal_price_routes, "render_template", render_template)
    client, _ = http_client
    response = client.get("/rational_structure/" + path)
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert expected in html
    assert 'class="table-success"' in html
    if path.startswith('equipment_runtime'):
        assert 'Источник и особенности расчета' not in html
        assert '<details' not in html
    else:
        assert "Источник и особенности расчета" not in html
        assert "Версия БД:" not in html
        assert "Годовая энергия:" not in html
        assert "Загруженный файл:" not in html
        assert "Дата загрузки:" not in html
        assert "Все пять территорий и расчетные годы" not in html
        assert 'data-bs-target="#marginal-price-import"' in html
        assert 'class="collapse mb-3" id="marginal-price-import"' in html
        assert 'Выгрузить в Excel' in html
    if path == "equipment_runtime":
        import json
        import re
        from html import unescape

        assert "#N/A" not in html
        assert 'class="alert alert-warning"' not in html
        headers = re.search(r"<thead.*?</thead>", html, re.S).group()
        station_options = re.search(
            r'data-filter-param="column_G"[^>]*data-refdata-filter-options="([^"]*)"', headers,
        ).group(1)
        assert {label for _, label in json.loads(unescape(station_options))} == {"ТЭЦ Альфа", "ТЭЦ Бета"}


def test_marginal_territory_buttons_replace_calculation_navigation(calculation_database, http_client, monkeypatch):
    import re
    from urllib.parse import parse_qs, urlsplit
    from app.rational_structure.routes import marginal_price_routes

    monkeypatch.setattr(marginal_price_routes, "render_template", render_template)
    client, _ = http_client
    html = client.get("/rational_structure/marginal_price?territory=east&start_year=2041&end_year=2042&rounding_digits=6&price_rounding_digits=3").get_data(as_text=True)
    navs = re.findall(r'<nav\b[^>]*aria-label="Территории расчета замыкающей цены"[^>]*>(.*?)</nav>', html, re.S)
    assert len(navs) == 1
    links = re.findall(r'<a\b([^>]*)>(.*?)</a>', navs[0], re.S)
    assert [label for _, label in links] == ['Европейская часть', 'Юг', 'Урал', 'Сибирь', 'Восток']
    for (attributes, _), slug in zip(links, TERRITORY_SHEETS):
        assert 'fs-5 text-nowrap flex-shrink-0' in attributes
        href = re.search(r'href="([^"]+)"', attributes).group(1).replace('&amp;', '&')
        assert parse_qs(urlsplit(href).query) == {'territory': [slug], 'start_year': ['2041'], 'end_year': ['2042'], 'rounding_digits': ['6'], 'price_rounding_digits': ['3']}
        assert ('aria-current="page"' in attributes) == (slug == 'east')
    assert html.index(navs[0]) < html.index('<h1')
    assert not re.search(r'<a\b[^>]*>\s*Расчет (?:наработки ЕГО|замыкающей цены)\s*</a>', html)
    assert 'Модуль «Рациональная структура»' in html


@pytest.mark.parametrize('args,expected_years,bounds', [
    ({}, [2042, 2042, 2041], (2041, 2042)),
    ({'start_year': '2041', 'end_year': '2042'}, [2042, 2042, 2041], (2041, 2042)),
    ({'start_year': '2042', 'end_year': '2042'}, [2042, 2042], (2042, 2042)),
    ({'start_year': '2041', 'end_year': '2041'}, [2041], (2041, 2041)),
    ({'start_year': '2042', 'end_year': '2041'}, [2042, 2042, 2041], (2041, 2042)),
    ({'start_year': '2042'}, [2042, 2042], (2042, 2042)),
    ({'end_year': '2041'}, [2041], (2041, 2041)),
    ({'year': '2041', 'start_year': '2042', 'end_year': '2042'}, [2042, 2042], (2042, 2042)),
])
def test_marginal_period_keeps_file_order_and_includes_boundaries(calculation_database, args, expected_years, bounds):
    context = build_marginal_price_context(MultiDict(args), 1)
    assert [row['values']['A'] for row in context['rows']] == expected_years
    assert (context['start_year'], context['end_year']) == bounds
    assert context['total'] == len(expected_years)
    assert [row['source_row'] for row in context['rows']] == sorted(row['source_row'] for row in context['rows'])


def test_marginal_period_controls_above_header_and_vertical_years(calculation_database, http_client, monkeypatch):
    import re
    from app.rational_structure.routes import marginal_price_routes

    monkeypatch.setattr(marginal_price_routes, 'render_template', render_template)
    client, _ = http_client
    html = client.get('/rational_structure/marginal_price?start_year=2041&end_year=2042').get_data(as_text=True)
    assert 'Год начала:' in html and 'Год конца:' in html
    assert 'Расчетный год:' not in html
    for field, year in [('start_year', 2041), ('end_year', 2042)]:
        select = re.search(r'<select[^>]*name="' + field + r'"[^>]*>(.*?)</select>', html, re.S).group(1)
        assert re.search(r'<option value="' + str(year) + r'"\s+selected', select)
        assert html.index('id="' + field + '"') < html.index('<thead')
    tbody = re.search(r'<tbody>(.*?)</tbody>', html, re.S).group(1)
    rows = re.findall(r'<tr\b[^>]*>(.*?)</tr>', tbody, re.S)
    headings = re.findall(r'<tr class="rs-year-heading"><th scope="rowgroup" colspan="(\d+)"><strong>(\d+)</strong></th></tr>', tbody)
    visible_columns = re.findall(r'data-column-key="([^"]+)"', html)
    assert [year for _, year in headings] == ['2042', '2041']
    assert all(int(span) == len(visible_columns) for span, _ in headings)
    assert 'A' not in visible_columns
    data_rows = [row for row in rows if '<td' in row]
    values = [re.sub(r'\s+', '', re.search(r'<td\b[^>]*>(.*?)</td>', row, re.S).group(1)) for row in data_rows]
    assert values == ['1', '2', '1']
    assert [len(re.findall(r'<td\b', row)) for row in data_rows] == [len(visible_columns), len(visible_columns) - 1, len(visible_columns)]
    assert re.findall(r'rowspan="(\d+)" data-annual-energy-year="(\d+)"', tbody) == [('2', '2042'), ('1', '2041')]
    assert 'aria-label="Формула: Годовая энергия, млн кВт·ч"' in html
    assert 'text-end' not in tbody
    assert tbody.index('<strong>2042</strong>') < tbody.index('<td') < tbody.index('<strong>2041</strong>')
    assert html.index('id="calculation-filter-form"') < html.index('Найдено строк:')
    assert re.search(r'<option value="-1"\s+selected>Целое число</option>', html)
    assert html.count('form="calculation-filter-form"') >= 2


@pytest.mark.parametrize('args,expected', [({}, -1), ({'rounding_digits': '3'}, 3), ({'rounding_digits': '0'}, 0)])
def test_marginal_display_rounding_and_hidden_year_do_not_change_saved_data(calculation_database, args, expected):
    context = build_marginal_price_context(MultiDict(args), 1)
    assert context['rounding_digits'] == expected
    assert 'A' not in {column['key'] for column in context['table']['columns']}
    saved = context['workbook'].data['europe']
    assert 'A' in {column['key'] for column in saved['columns']}
    assert context['rows'][0]['values']['A'] == 2042
    assert context['rows'][0]['values']['C'] == Decimal('1.23456789')
    assert saved['rows'][0]['values']['C'] == '1.23456789'


def test_hub_groups_report_analysis_input_and_result_buttons(http_client):
    import re
    client, _ = http_client
    html = client.get("/rational_structure/").get_data(as_text=True)
    sections = re.findall(r"<section\b[^>]*>(.*?)</section>", html, re.S)
    assert len(sections) == 3
    assert "Анализ данных" in sections[0] and sections[0].count("<a ") == 4
    assert '/equipment_runtime"' in sections[0] and '/marginal_price"' in sections[0]
    assert "Суточные графики" in sections[0] and '/daily_graphs"' in sections[0]
    assert "Данные по территориям" in sections[0]
    assert "Исходные значения для расчета" in sections[1] and sections[1].count("<a ") == 1
    assert "Данные для расчета рациональной структуры" in sections[1]
    assert '/calculation_parameters"' in sections[1]
    assert "Данные для расчета</h2>" not in html
    assert "Рассчитанные значения" in sections[2] and sections[2].count("<a ") == 2
    assert "<table " not in sections[2]
    assert "<button " not in sections[2]
    assert '/calculated_values/technologies"' in sections[2]
    assert '/calculated_values/powers"' in sections[2]
    assert html.index("Данные по территориям") < html.index("Исходные значения для расчета")
    assert html.index("<hr ") > html.index("Расчет замыкающей цены")
    assert html.index("<hr ") < html.index('aria-label="Исходные значения для расчета"')
