from decimal import Decimal
from types import SimpleNamespace

from app.fuel.services.tesfuel_info_services import (
    FIELD_NAMES,
    build_tesfuel_info_document,
)


def test_tesfuel_info_builds_expected_ees_row_and_rules(monkeypatch):
    from app.fuel.services.equipment_groups import composite_hierarchy_enrich_services

    monkeypatch.setattr(
        composite_hierarchy_enrich_services,
        "resolve_composite_parents_by_numb",
        lambda rows, database_version_id=None: {},
    )
    monkeypatch.setattr(
        composite_hierarchy_enrich_services,
        "territorial_ids_for_equipment_group",
        lambda group, parent_by_numb: (group.energy_system_type_id, 10, 20),
    )

    ees_group = SimpleNamespace(id=1, energy_system_type_id=1, name="ТЭЦ", name_ext="ТЭЦ")
    tites_group = SimpleNamespace(id=2, energy_system_type_id=2, name="ТЭЦ", name_ext="ТЭЦ")
    boiler_group = SimpleNamespace(
        id=3,
        energy_system_type_id=1,
        name="Котельная ЕЭС",
        name_ext="Котельная ЕЭС",
    )
    ees_param = SimpleNamespace(
        year_number=2027,
        ved=2,
        e=Decimal("123.456"),
        q=Decimal("25"),
        b=Decimal("100"),
        gaz=Decimal("25"),
        mazut=Decimal("10"),
        ugol=Decimal("5"),
        proch=Decimal("10"),
        torf=Decimal("5"),
        eust=Decimal("40"),
        tust=Decimal("20"),
        don=Decimal("7"),
        podm=Decimal("1"),
        pech=Decimal("2"),
        kuzn=Decimal("3"),
        ural=Decimal("4"),
        kan=Decimal("5"),
        tung=Decimal("6"),
        hak=Decimal("7"),
        tuv=Decimal("8"),
        irkut=Decimal("9"),
        chit=Decimal("10"),
        yakut=Decimal("11"),
        amur=Decimal("12"),
        bur=Decimal("13"),
        sah=Decimal("14"),
        kazah=Decimal("15"),
    )
    other_param = SimpleNamespace(year_number=2027, ved=2, b=999)
    boiler_param = SimpleNamespace(year_number=2027, ved=2, q=Decimal("12"))
    coal_group = SimpleNamespace(id=4, energy_system_type_id=1, name="КЭС", name_ext="КЭС")
    coal_param = SimpleNamespace(
        year_number=2027,
        ved=2,
        e=Decimal("20"),
        gaz=Decimal("10"),
        ugol=Decimal("50"),
    )
    extra = SimpleNamespace(
        equipment_group_id=1,
        year_number=2027,
        gaz_prir=Decimal("12"),
        gazpp=Decimal("3"),
        disel=Decimal("2"),
        maztop=Decimal("1"),
        gtt=None,
        nft_proch=None,
        inoe=Decimal("4"),
        tvproch=Decimal("1"),
        isk_gaz=Decimal("2"),
        prochgaz=Decimal("1"),
        szh_gaz=None,
        kuzngd=Decimal("20"),
        kuznt=Decimal("2"),
        kuznss=None,
        kuznun=None,
        tugn=Decimal("8"),
        zyryan=Decimal("9"),
        chel=Decimal("10"),
        ogodj=Decimal("11"),
        bikin=Decimal("12"),
        hankai=Decimal("13"),
        neru=Decimal("14"),
        anad=Decimal("15"),
        kansk=Decimal("16"),
    )

    document = build_tesfuel_info_document(
        start_year=2027,
        end_year=2027,
        fuel_rows=[
            (ees_group, ees_param),
            (tites_group, other_param),
            (boiler_group, boiler_param),
            (coal_group, coal_param),
        ],
        extra_rows=[extra],
        ees_type_ids={1},
        rounding_digits=1,
    )

    assert document["dataset"] == "tesfuel_info"
    assert document["database_version"] is None
    assert document["version_number"] == ""
    assert document["version"] is None
    assert len(document["rows"]) == 1
    row = document["rows"][0]
    assert row["Год"] == 2027
    assert row["Название зоны для инф.топлива"] == "ЕЭС России"
    assert row["Производство эл. энергии на ТЭС, млн кВт∙ч (уголь)"] == 20
    assert row["Производство эл. энергии на ТЭС, млн кВт∙ч (газ)"] == 123.5
    assert row["Отпуск тепловой энергии от ТЭС и котельных, тыс. Гкал (всего)"] == 37
    assert row["Отпуск тепловой энергии от ТЭС и котельных, тыс. Гкал (ТЭС)"] == 25
    assert row["Потребность ТЭС и кот. в топл., тыс. т у.т. (прочее топливо)"] == 15
    assert row["Потребность ТЭС и кот. в топл., тыс. т у.т. (прочее: торф)"] == 5
    assert row["Потребность ТЭС и кот. в топл., тыс. % (прочее топливо)"] == 15
    assert row["Потребность ТЭС в орг.топл., % (на электроэнергию)"] == 66.7
    assert row["Потр. ТЭС в орг.топл. (бас.), тыс. т.у.т. (газ ест.)"] == 12
    assert row["Потр. ТЭС в орг.топл. (бас.), тыс. т.у.т. Кузнецкий"] == 3
    assert row["external_code"] == "–"
    assert tuple(key for key in row if key not in {"Год", "Название зоны для инф.топлива", "external_code"}) == FIELD_NAMES


def test_tesfuel_preview_shortens_repeated_field_prefixes():
    from app.fuel.routes.tesfuel_info_routes import _preview_field_label

    assert _preview_field_label(
        "Потребность ТЭС и кот. в топл., тыс. т у.т. (всего)"
    ) == "Потребность ТЭС и кот. в топл., тыс. т у.т., (всего), в том числе"
    assert _preview_field_label(
        "Потребность ТЭС и кот. в топл., тыс. т у.т. (газ)"
    ) == "газ"
    assert _preview_field_label(
        "Потребность ТЭС и кот. в топл., тыс. % (газ)"
    ) == "газ, %"
    assert _preview_field_label(
        "Потр. ТЭС в орг.топл. (бас.), тыс. т.у.т. (уголь)"
    ) == "уголь"
    assert _preview_field_label(
        "Производство эл. энергии на ТЭС, млн кВт∙ч (всего)"
    ) == "Выработка эл. энергии ТЭС, млн кВт∙ч, (всего), в том числе"
    assert _preview_field_label(
        "Производство эл. энергии на ТЭС, млн кВт∙ч (газ)"
    ) == "газ"
    assert _preview_field_label(
        "Отпуск тепловой энергии от ТЭС и котельных, тыс. Гкал (всего)"
    ) == "Отпуск тепла ТЭС и котельных, тыс. Гкал, (всего), в том числе"
    assert _preview_field_label(
        "Отпуск тепловой энергии от ТЭС и котельных, тыс. Гкал (ТЭС)"
    ) == "ТЭС"


def test_tesfuel_info_excel_export_contains_transposed_formatted_table():
    from openpyxl import load_workbook

    from app.fuel.services.tesfuel_info_excel_export_services import (
        build_tesfuel_info_excel,
    )

    workbook_file = build_tesfuel_info_excel(
        [2024, 2025],
        [
            {
                "label": "Потребность (всего), в том числе",
                "values": [12.3, 13.4],
                "is_total": True,
            },
            {"label": "газ", "values": [8.0, 9.0], "is_total": False},
            {"label": "external_code", "values": ["–", "–"], "is_total": False},
        ],
        year_features={2024: "факт"},
    )
    workbook = load_workbook(workbook_file, data_only=True)
    sheet = workbook.active

    assert sheet.title == "Потребность ТЭС в топливе"
    assert sheet.freeze_panes == "B2"
    assert [sheet.cell(row=1, column=column).value for column in range(1, 4)] == [
        "Показатель",
        "2024\nфакт",
        2025,
    ]
    assert sheet["A2"].value == "Потребность (всего), в том числе"
    assert sheet["B2"].value == 12.3
    assert sheet["A4"].value == "external_code"
    assert sheet["B4"].value == "–"
    assert sheet["A2"].font.bold is True
    assert sheet["A2"].fill.fgColor.rgb.endswith("E2E6EA")


def test_tesfuel_info_preserves_values_when_rounding_is_disabled(monkeypatch):
    from app.fuel.services.equipment_groups import composite_hierarchy_enrich_services

    monkeypatch.setattr(
        composite_hierarchy_enrich_services,
        "resolve_composite_parents_by_numb",
        lambda rows, database_version_id=None: {},
    )
    monkeypatch.setattr(
        composite_hierarchy_enrich_services,
        "territorial_ids_for_equipment_group",
        lambda group, parent_by_numb: (1, 10, 20),
    )
    group = SimpleNamespace(id=1)
    param = SimpleNamespace(year_number=2027, ved=1, e=Decimal("1.234567"))

    row = build_tesfuel_info_document(
        start_year=2027,
        end_year=2027,
        fuel_rows=[(group, param)],
        ees_type_ids={1},
        rounding_digits=0,
    )["rows"][0]

    assert row[FIELD_NAMES[0]] == 1.234567
    assert row[FIELD_NAMES[1]] is None
    assert row[FIELD_NAMES[2]] is None


def test_tesfuel_json_endpoint_returns_inline_response(monkeypatch):
    import json

    from flask import Flask

    from app.fuel.routes import tesfuel_info_routes

    document = {
        "dataset": "tesfuel_info",
        "version": "2024-07-01T00:00:00Z",
        "comment": "test",
        "rows": [{"Год": 2024}],
    }
    monkeypatch.setattr(
        tesfuel_info_routes,
        "_requested_database_version_id",
        lambda: 1,
    )
    monkeypatch.setattr(
        tesfuel_info_routes,
        "_tesfuel_info_document",
        lambda version_id: (document, 2024, 2024, 1),
    )

    app = Flask(__name__)
    with app.test_request_context("/fuel/tesfuel_info/export"):
        response = tesfuel_info_routes.tesfuel_info_export.__wrapped__()

    assert response.mimetype == "application/json"
    assert response.headers.get("Content-Disposition") is None
    assert json.loads(response.get_data(as_text=True)) == document
