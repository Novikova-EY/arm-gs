from openpyxl import load_workbook

from app.generation.services.lcoe_calculation_parameters_export_services import (
    export_lcoe_calculation_parameters_to_excel,
)
from app.rational_structure.services.calculation_technology_columns import TECHNOLOGY_COLUMNS
from app.rational_structure.services.calculation_technology_export_services import (
    export_calculation_technologies_to_excel,
)


def test_lcoe_export_contains_table_columns_sections_and_numeric_values():
    parameters = {
        "columns": [
            {
                "key": "aes-1200",
                "label": "АЭС-1200",
                "category": "АЭС",
                "availability": "open",
                "availability_label": "Открытая",
            },
            {
                "key": "aes-600",
                "label": "АЭС-600",
                "category": "АЭС",
                "availability": "closed",
                "availability_label": "Закрытая",
            },
        ],
        "rows": [
            {"type": "section", "indicator": "Показатели"},
            {
                "type": "parameter",
                "indicator": "Удельный показатель",
                "unit": "МВт",
                "display_values": {"aes-1200": "1,25", "aes-600": "2,5"},
            },
        ],
    }

    workbook = load_workbook(export_lcoe_calculation_parameters_to_excel(parameters), data_only=True)
    try:
        sheet = workbook.active
        assert sheet.title == "Параметры LCOE"
        assert [sheet.cell(1, column).value for column in range(1, 5)] == [
            "Показатель", "Ед. изм.", "АЭС-1200 (Открытая)", "АЭС-600 (Закрытая)",
        ]
        assert sheet["A2"].value == "Показатели"
        assert sheet["C3"].value == 1.25
        assert sheet["D3"].value == 2.5
        assert sheet["A1"].fill.fgColor.rgb == "FFE9ECEF"
        assert sheet["C1"].fill.fgColor.rgb == "FFD9F2DF"
        assert sheet["D1"].fill.fgColor.rgb == "FFF8DDDD"
        assert sheet["C3"].fill.fgColor.rgb == "FFD9F2DF"
        assert sheet["D3"].fill.fgColor.rgb == "FFF8DDDD"
        assert sheet.freeze_panes == "C2"
    finally:
        workbook.close()


def test_technology_export_contains_selected_table_values_as_numbers():
    context = {
        "technology_columns": [
            (field, label.format(year=2045))
            for field, label in TECHNOLOGY_COLUMNS
        ],
        "technology_quantity_year": 2045,
        "technology_rows": [
            {
                "name": "ТЭС",
                "technology_number": 3,
                "zone_number": 2,
                "energy_zone_id": 2,
                "is_closed": False,
                "numeric_values": {"unit_power": "125.5"},
            },
            {
                "name": "АЭС",
                "technology_number": 4,
                "zone_number": 3,
                "energy_zone_id": 3,
                "is_closed": True,
                "numeric_values": {"unit_power": "200"},
            },
        ],
    }

    workbook = load_workbook(export_calculation_technologies_to_excel(context), data_only=True)
    try:
        sheet = workbook.active
        assert sheet.title == "Технологии"
        assert [sheet.cell(1, column).value for column in range(1, 5)] == [
            "Тип", None, "№ энерго-зоны", "Ред., МВт",
        ]
        assert [sheet.cell(2, column).value for column in range(1, 5)] == ["Название", "№", None, None]
        assert [sheet.cell(3, column).value for column in range(1, 5)] == ["ТЭС", 3, 2, 125.5]
        assert sheet["D1"].fill.fgColor.rgb == "FFD1E7DD"
        assert sheet["D3"].fill.fgColor.rgb == "FFE5F3E8"
        assert sheet["D4"].fill.fgColor.rgb == "FFF8E3E3"
        assert sheet["A3"].border.bottom.style == "medium"
        assert sheet.freeze_panes == "D3"
    finally:
        workbook.close()
