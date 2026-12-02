import types
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit


def _pagination(items=None):
    return types.SimpleNamespace(items=items or [], page=1, per_page=25, total=len(items or []), pages=1)


def test_equipment_group_list_shows_display_order_and_identity(client):
    route = "app.refdata.routes.refdata_for_stations.technologies.equipment_group_routes"
    with (
        patch(f"{route}.equipment_group_query") as query,
        patch(f"{route}.paginate_refdata", return_value=_pagination()) as paginate,
        patch(f"{route}.current_user", types.SimpleNamespace(has_admin=True)),
        patch(f"{route}.station_type_query", return_value=types.SimpleNamespace(all=lambda: [])),
        patch(f"{route}.render_template", return_value="rendered") as render,
    ):
        response = client.get("/refdata/equipment_group")

    assert response.status_code == 200
    assert query.call_args.kwargs["sort_by"] == "display_order"
    assert paginate.call_args.args[1] == ("__row_number__", "display_order", "name", "station_type")
    assert render.call_args.args[0].endswith("equipment_group/equipment_group.html")
    assert render.call_args.kwargs["station_types"] == [("", "–")]
    template = Path(
        "app/templates/refdata/refdata_for_stations/technologies/equipment_group/equipment_group.html"
    ).read_text(encoding="utf-8")
    assert "Тип группы оборудования" in template
    assert "Тип станции" in template
    assert "display_orders[]" in template
    assert "equipment_group.display_order" in template
    assert "Тип основного топлива" not in template
    assert "Доступность технологий" not in template
    assert "technology-availability-sticky-stack" in template
    assert "data-refdata-filter-options" not in template
    assert "name=\"per_page\"" in template


def test_equipment_group_post_updates_display_order_and_identity(client):
    route = "app.refdata.routes.refdata_for_stations.technologies.equipment_group_routes"
    with (
        patch(f"{route}.current_user", types.SimpleNamespace(has_admin=True)),
        patch(f"{route}.station_type_query", return_value=types.SimpleNamespace(all=lambda: [])),
        patch(f"{route}.update_equipment_group_identity_service") as update,
    ):
        response = client.post(
            "/refdata/equipment_group",
            data={
                "equipment_group_ids[]": ["10", "11"],
                "equipment_group_names[]": ["Группа А", "Группа Б"],
                "station_types[]": ["71", "72"],
                "display_orders[]": ["10", ""],
                "page": "1",
                "per_page": "25",
                "refdata_column_2": ["Группа А", "Группа Б"],
            },
        )

    assert response.status_code in (302, 303)
    redirected_filters = parse_qs(urlsplit(response.location).query)
    assert redirected_filters["refdata_column_2"] == ["Группа А", "Группа Б"]
    rows = update.call_args.args[0]
    assert rows == [
        {"equipment_group_id": "10", "name": "Группа А", "station_type_id": "71", "display_order": "10"},
        {"equipment_group_id": "11", "name": "Группа Б", "station_type_id": "72", "display_order": ""},
    ]


def test_add_equipment_group_creates_technology_profile_and_returns_to_technology_list(client):
    route = "app.refdata.routes.refdata_for_stations.technologies.equipment_group_routes"
    stations = [types.SimpleNamespace(id=71, name="ТЭС")]
    groups = [types.SimpleNamespace(name="Группа А")]
    availabilities = [types.SimpleNamespace(id=72, name="открытая")]
    with (
        patch(f"{route}.current_user", types.SimpleNamespace(has_admin=True)),
        patch(f"{route}.station_type_query", return_value=types.SimpleNamespace(all=lambda: stations)),
        patch(f"{route}.equipment_group_query", return_value=types.SimpleNamespace(all=lambda: groups)),
        patch(f"{route}.get_technology_availability_list_full", return_value=availabilities),
        patch(f"{route}.add_equipment_group_identity_service") as add,
    ):
        response = client.post(
            "/refdata/add_equipment_group",
            data={
                "name": "Группа А",
                "station_type": "71",
                "tes_type": "ТЭЦ",
                "technology_block_type": "Блочная",
                "main_fuel_type": "Газ",
                "technology_availability": "72",
                "return_to": "technology_availability",
            },
        )

    assert response.status_code in (302, 303)
    assert response.location.endswith("/refdata/technology_availability")
    assert add.call_args.args[0] == [{
        "name": "Группа А",
        "station_type_id": 71,
        "technology_availability_id": 72,
        "technology_block_type": "Блочная",
        "tes_type": "ТЭЦ",
        "main_fuel_type": "Газ",
    }]
    assert add.call_args.kwargs["all_versions"] is False


def test_add_technology_form_loads_reference_choices_and_cancel_target(client):
    route = "app.refdata.routes.refdata_for_stations.technologies.equipment_group_routes"
    stations = [types.SimpleNamespace(id=71, name="ТЭС")]
    groups = [types.SimpleNamespace(name="Группа А"), types.SimpleNamespace(name="Группа Б")]
    availabilities = [
        types.SimpleNamespace(id=72, name="–"),
        types.SimpleNamespace(id=73, name="открытая"),
    ]
    with (
        patch(f"{route}.station_type_query", return_value=types.SimpleNamespace(all=lambda: stations)),
        patch(f"{route}.equipment_group_query", return_value=types.SimpleNamespace(all=lambda: groups)),
        patch(f"{route}.get_technology_availability_list_full", return_value=availabilities),
        patch(f"{route}.render_template", return_value="rendered") as render,
    ):
        response = client.get("/refdata/add_equipment_group")

    assert response.status_code == 200
    form = render.call_args.kwargs["form"]
    assert form.name.choices == [
        ("", "Выберите тип группы оборудования"),
        ("Группа А", "Группа А"),
        ("Группа Б", "Группа Б"),
    ]
    assert (71, "ТЭС") in form.station_type.choices
    assert (73, "открытая") in form.technology_availability.choices
    assert form.technology_availability.choices[0] == ("", "–")
    assert render.call_args.kwargs["return_to"] == "technology_availability"
    assert render.call_args.kwargs["return_url"].endswith("/refdata/technology_availability")


def test_add_technology_form_omits_display_order_and_uses_reference_dropdowns():
    source = Path(
        "app/templates/refdata/refdata_for_stations/technologies/equipment_group/equipment_group_add.html"
    ).read_text(encoding="utf-8")

    assert "form.display_order" not in source
    assert 'form.name(class="form-select")' in source
    assert "form.tes_type" in source
    assert "form.technology_block_type" in source
    assert "form.main_fuel_type" in source
    assert "form.technology_availability" in source
    assert 'href="{{ return_url }}"' in source


def test_equipment_group_editor_has_no_fuel_characteristics_columns():
    source = Path(
        "app/templates/refdata/refdata_for_stations/technologies/equipment_group/equipment_group.html"
    ).read_text(encoding="utf-8")
    assert "Тип основного топлива" not in source
    assert "Тип блочности" not in source
    assert "Тип АЭС/ТЭС" not in source
    assert "Доступность технологий" not in source
    assert "equipment_group_names[]" in source
    assert "station_types[]" in source


def test_equipment_group_excel_export_includes_ref_uuid(client):
    from io import BytesIO

    from openpyxl import load_workbook

    route = "app.refdata.routes.refdata_for_stations.technologies.equipment_group_routes"
    equipment_group = types.SimpleNamespace(
        id=42,
        ref_uuid="reference-uuid-42",
        display_order=3,
        name="ТЭЦ-130 ата",
        station_type=types.SimpleNamespace(name="ТЭС"),
    )
    with (
        patch(f"{route}.equipment_group_query") as query,
        patch(
            f"{route}.filter_refdata_query",
            return_value=types.SimpleNamespace(all=lambda: [equipment_group]),
        ),
    ):
        query.return_value = object()
        response = client.get("/refdata/export_equipment_group")

    assert response.status_code == 200
    worksheet = load_workbook(BytesIO(response.data), data_only=True, read_only=True).active
    rows = list(worksheet.iter_rows(values_only=True))
    headers = rows[0]
    exported = rows[1]
    assert headers[headers.index("ref_uuid")] == "ref_uuid"
    assert exported[headers.index("ref_uuid")] == "reference-uuid-42"
