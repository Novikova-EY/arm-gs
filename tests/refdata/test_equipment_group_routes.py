import types
from pathlib import Path
from unittest.mock import patch


def test_equipment_group_list_get_ok(client):
    with patch("app.refdata.routes.refdata_for_stations.technologies.equipment_group_routes.get_equipment_group_filter_options", return_value=[[], [], [], [], [], [], []]), \
         patch("app.refdata.routes.refdata_for_stations.technologies.equipment_group_routes.get_equipment_group_list") as m_get_list, \
         patch("app.refdata.routes.refdata_for_stations.technologies.equipment_group_routes.station_type_query", return_value=types.SimpleNamespace(all=lambda: [])), \
         patch("app.refdata.routes.refdata_for_stations.technologies.equipment_group_routes.get_technology_availability_list_full", return_value=[]), \
         patch("app.refdata.routes.refdata_for_stations.technologies.equipment_group_routes.render_template", return_value="rendered") as m_render:
        m_get_list.return_value = types.SimpleNamespace(items=[], page=1, per_page=20, total=0)
        resp = client.get("/refdata/equipment_group")
        assert resp.status_code == 200
        assert m_render.call_args.kwargs["technology_block_type_choices"] == [
            ("", "–"), ("Блочная", "Блочная"), ("Неблочная", "Неблочная")
        ]
        assert m_render.call_args.kwargs["station_type_ids"] == set()
        assert m_render.call_args.kwargs["equipment_group_filter_options"] == [[], [], [], [], [], [], []]
        assert m_render.call_args.kwargs["tes_type_choices"] == [
            ("", "–"), ("КЭС", "КЭС"), ("ТЭЦ", "ТЭЦ"), ("АЭС-1200", "АЭС-1200"), ("АЭС-600", "АЭС-600")
        ]
        assert m_render.call_args.kwargs["main_fuel_type_choices"] == [
            ("", "–"), ("Газ", "Газ"), ("Уголь", "Уголь"), ("Прочее", "Прочее")
        ]
        assert m_render.call_args.kwargs["equipment_group_column_filters"] == {
            0: None, 1: None, 2: None, 3: None, 4: None, 5: None, 6: None,
        }


def test_add_equipment_group_does_not_require_subtype_data(client):
    stations = [
        types.SimpleNamespace(id=71, name="ТЭС"),
        types.SimpleNamespace(id=72, name="АЭС"),
    ]
    with patch("app.refdata.routes.refdata_for_stations.technologies.equipment_group_routes.get_equipment_group_filter_options", return_value=[[], [], [], [], [], [], []]), \
         patch("app.refdata.routes.refdata_for_stations.technologies.equipment_group_routes.station_type_query", return_value=types.SimpleNamespace(all=lambda: stations)), \
         patch("app.refdata.routes.refdata_for_stations.technologies.equipment_group_routes.get_technology_availability_list_full", return_value=[]), \
         patch("app.refdata.routes.refdata_for_stations.technologies.equipment_group_routes.render_template", return_value="rendered") as m_render:
        response = client.get("/refdata/add_equipment_group")

    assert response.status_code == 200
    assert "tes_station_type_ids" not in m_render.call_args.kwargs


def test_equipment_group_json_filter_payload_selects_all_ids_for_a_duplicate_label(client):
    options = [
        [],
        [],
        [{"value": "290,359", "values": ["290", "359"], "label": "АЭС"}],
        [],
        [],
        [],
        [],
    ]
    with patch("app.refdata.routes.refdata_for_stations.technologies.equipment_group_routes.get_equipment_group_filter_options", return_value=options), \
         patch("app.refdata.routes.refdata_for_stations.technologies.equipment_group_routes.get_equipment_group_list") as m_get_list, \
         patch("app.refdata.routes.refdata_for_stations.technologies.equipment_group_routes.station_type_query", return_value=types.SimpleNamespace(all=lambda: [])), \
         patch("app.refdata.routes.refdata_for_stations.technologies.equipment_group_routes.get_technology_availability_list_full", return_value=[]), \
         patch("app.refdata.routes.refdata_for_stations.technologies.equipment_group_routes.render_template", return_value="rendered"):
        m_get_list.return_value = types.SimpleNamespace(items=[], page=1, per_page=25, total=0)
        response = client.get("/refdata/equipment_group", query_string={"column_2": '["359"]'})

    assert response.status_code == 200
    assert m_get_list.call_args.kwargs["column_filters"][2] == ("290,359",)


def test_equipment_group_post_updates_without_subtype_fields(client):
    with patch("app.refdata.routes.refdata_for_stations.technologies.equipment_group_routes.get_equipment_group_filter_options", return_value=[[], [], [], [], [], [], []]), \
         patch("app.refdata.routes.refdata_for_stations.technologies.equipment_group_routes.update_equipment_group_service") as m_update:
        response = client.post(
            "/refdata/equipment_group",
            data={
                "equipment_group_ids[]": ["10", "11"],
                "display_orders[]": ["1", "2"],
                "equipment_group_names[]": ["Group A", "Group B"],
                "station_types[]": ["71", "72"],
                "technology_availabilities[]": ["", ""],
                "technology_block_types[]": ["", ""],
                "tes_types[]": ["КЭС", "АЭС-1200"],
                "main_fuel_types[]": ["Газ", "Уголь"],
            },
        )

    assert response.status_code in (302, 303)
    rows = m_update.call_args.args[0]
    assert [row["station_type_id"] for row in rows] == [71, 72]
    assert [row["tes_type"] for row in rows] == ["КЭС", "АЭС-1200"]
    assert [row["main_fuel_type"] for row in rows] == ["Газ", "Уголь"]


def test_equipment_group_editor_selects_empty_or_preserves_unavailable_technology(app):
    path = Path("app/templates/refdata/refdata_for_stations/technologies/equipment_group/equipment_group.html")
    source = path.read_text(encoding="utf-8")
    select_start = source.index('<select name="station_types[]"')
    select_end = source.index("</select>", select_start) + len("</select>")
    select_template = app.jinja_env.from_string(source[select_start:select_end])
    current_technology = types.SimpleNamespace(id=71, name="ТЭС", ref_uuid="shared-type")
    context = {
        "station_types": [("", "–"), (71, "ТЭС")],
        "station_type_ids": {71},
        "station_type_by_id": {71: current_technology},
        "station_type_by_ref_uuid": {"shared-type": current_technology},
    }

    empty_html = select_template.render(
        **context,
        equipment_group=types.SimpleNamespace(id_station_type=None, station_type=None),
        current_station_type=None,
    )
    cross_version_html = select_template.render(
        **context,
        equipment_group=types.SimpleNamespace(
            id_station_type=999,
            station_type=types.SimpleNamespace(
                name="ТЭС (старая версия)",
                ref_uuid="shared-type",
            ),
        ),
        current_station_type=current_technology,
    )
    missing_html = select_template.render(
        **context,
        equipment_group=types.SimpleNamespace(
            id_station_type=998,
            station_type=types.SimpleNamespace(name="Удаленный тип станции", ref_uuid="removed"),
        ),
        current_station_type=None,
    )

    assert 'value=""' in empty_html and "selected" in empty_html
    assert '<option value="71"' in empty_html
    assert empty_html.count("selected") == 1
    assert '<option value="71"' in cross_version_html
    assert 'value="71"' in cross_version_html and "selected" in cross_version_html
    assert "ТЭС (старая версия)" not in cross_version_html
    assert "Не в справочнике" not in cross_version_html
    assert 'value="998"' in missing_html and "selected" in missing_html
    assert "Не в справочнике (ID=998)" in missing_html
    assert "data-is-tes" not in empty_html
    assert "Удаленный тип станции" not in missing_html

    assert "station_type_by_ref_uuid.get(equipment_group.station_type.ref_uuid)" in source
    assert 'technology_subtype' not in source
    assert "{{ current_station_type.name if current_station_type else '–' }}" in source

def test_equipment_group_header_filters_reach_service(client):
    with patch("app.refdata.routes.refdata_for_stations.technologies.equipment_group_routes.get_equipment_group_filter_options", return_value=[[], [], [], [], [], [], []]), \
         patch("app.refdata.routes.refdata_for_stations.technologies.equipment_group_routes.get_equipment_group_list") as m_get_list, \
         patch("app.refdata.routes.refdata_for_stations.technologies.equipment_group_routes.station_type_query", return_value=types.SimpleNamespace(all=lambda: [])), \
         patch("app.refdata.routes.refdata_for_stations.technologies.equipment_group_routes.get_technology_availability_list_full", return_value=[]), \
         patch("app.refdata.routes.refdata_for_stations.technologies.equipment_group_routes.render_template", return_value="rendered"):
        m_get_list.return_value = types.SimpleNamespace(items=[], page=1, per_page=25, total=0)
        response = client.get(
            "/refdata/equipment_group",
            query_string={
            "column_0": ["17", "18"],
            "column_2": ["292", "293"],
            "column_3": ["Блочная"],
            "column_4": ["КЭС"],
            "column_5": [""],
            },
        )

        assert response.status_code == 200
        assert m_get_list.call_args.kwargs["column_filters"] == {
            0: ("17", "18"),
            1: None,
            2: ("292", "293"),
            3: ("Блочная",),
            4: ("КЭС",),
            5: ("",),
            6: None,
        }


def test_equipment_group_header_filter_macro_exposes_options_to_shared_filter(app):
    with app.test_request_context("/refdata/equipment_group"):
        path = Path("app/templates/refdata/refdata_for_stations/technologies/equipment_group/equipment_group.html")
        source = path.read_text(encoding="utf-8")
        assert "js/refdata/equipment_group_filters.js" not in source
        macro_start = source.index("{% macro equipment_group_header(")
        macro_end = source.index("{% endmacro %}", macro_start) + len("{% endmacro %}")
        template = app.jinja_env.from_string(source[macro_start:macro_end])
        module = template.make_module({
            "pagination": types.SimpleNamespace(page=1),
            "per_page": 25,
            "equipment_group_column_filters": {0: None, 1: None, 2: None, 3: ("Блочная",), 4: None},
            "equipment_group_filter_options": [
                [], [], [],
                [{"value": "Блочная", "label": "Блочная"}, {"value": "Неблочная", "label": "Неблочная"}],
                [],
            ],
            "sort_by": "technology_block_type",
            "sort_dir": "asc",
        })
        html = str(module.equipment_group_header("Тип блочности", "technology_block_type", 3))

    assert 'data-refdata-filter-key="column_3"' in html
    assert "data-refdata-filter-options=" in html
    assert "\\u0411\\u043b\\u043e\\u0447\\u043d\\u0430\\u044f" in html
    assert 'data-column-filter="2"' not in html
    assert 'class="dropdown' not in html


def test_equipment_group_post_delete_redirects(client):
    with patch("app.refdata.routes.refdata_for_stations.technologies.equipment_group_routes.get_equipment_group_filter_options", return_value=[[], [], [], [], [], [], []]), \
         patch("app.refdata.routes.refdata_for_stations.technologies.equipment_group_routes.delete_equipment_group_service") as m_delete, \
         patch("app.refdata.routes.refdata_for_stations.technologies.equipment_group_routes.get_equipment_group_list") as m_get_list:
        m_get_list.return_value = types.SimpleNamespace(items=[], page=1, per_page=20, total=0)
        form = {
            "equipment_group_delete[]": ["1"],
            "page": "1",
            "per_page": "20",
            "column_2": ["292", "293"],
        }
        resp = client.post("/refdata/equipment_group", data=form, follow_redirects=False)
        assert resp.status_code in (302, 303)
        assert "column_2=292" in resp.headers["Location"]
        assert "column_2=293" in resp.headers["Location"]
        assert m_delete.called


def test_export_equipment_group_ok(client):
    from io import BytesIO
    with patch("app.refdata.routes.refdata_for_stations.technologies.equipment_group_routes.get_equipment_group_filter_options", return_value=[[], [], [], [], [], [], []]), \
         patch("app.refdata.routes.refdata_for_stations.technologies.equipment_group_routes.export_equipment_group_service") as m_export:
        m_export.return_value = BytesIO(b"PK\x03\x04dummy-xlsx")
        resp = client.get("/refdata/export_equipment_group?column_0=12&column_0=13")
        assert resp.status_code == 200
        assert m_export.call_args.kwargs["column_filters"][0] == ("12", "13")
        assert resp.headers.get("Content-Type").startswith(
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
















def test_technology_subtype_routes_are_not_registered(app):
    endpoints = {rule.rule for rule in app.url_map.iter_rules()}
    assert "/refdata/technology_subtype" not in endpoints
    assert "/refdata/add_technology_subtype" not in endpoints
