import types
from unittest.mock import patch


def test_technology_type_list_get_ok(client):
    with patch("app.refdata.routes.refdata_for_stations.technologies.technology_type_routes.get_technology_type_list") as m_get_list, \
         patch("app.refdata.routes.refdata_for_stations.technologies.technology_type_routes.get_station_type_list_full", return_value=[]), \
         patch("app.refdata.routes.refdata_for_stations.technologies.technology_type_routes.render_template", return_value=""):
        m_get_list.return_value = types.SimpleNamespace(items=[], page=1, per_page=20, total=0)
        resp = client.get("/refdata/technology_type")
        assert resp.status_code == 200


def test_technology_type_post_delete_redirects(client):
    with patch("app.refdata.routes.refdata_for_stations.technologies.technology_type_routes.delete_technology_type_service") as m_delete, \
         patch("app.refdata.routes.refdata_for_stations.technologies.technology_type_routes.get_technology_type_list") as m_get_list:
        m_get_list.return_value = types.SimpleNamespace(items=[], page=1, per_page=20, total=0)
        form = {
            "technology_type_delete[]": ["1"],
            "page": "1",
            "per_page": "20",
        }
        resp = client.post("/refdata/technology_type", data=form, follow_redirects=False)
        assert resp.status_code in (302, 303)
        assert m_delete.called


def test_both_technology_type_tables_mark_each_data_column_for_filters():
    from pathlib import Path

    template = (
        Path(__file__).resolve().parents[2]
        / "app/templates/refdata/refdata_for_stations/technologies/technology_type/technology_type.html"
    )
    source = template.read_text(encoding="utf-8")
    for index in (1, 2, 3):
        assert source.count(f"pagination.refdata_filter_options[{index}].filterKey") == 2
        assert source.count(f"pagination.refdata_filter_options[{index}].options") == 2


def test_technology_type_update_submits_multiple_station_type_ids(client):
    service_path = "app.refdata.routes.refdata_for_stations.technologies.technology_type_routes.update_technology_type_service"
    with patch(service_path) as m_update:
        response = client.post(
            "/refdata/technology_type",
            data={
                "technology_ids[]": ["6"],
                "technology_type_names[]": ["ВИЭ"],
                "display_orders[]": ["1"],
                "station_type_ids[6][]": ["2", "5"],
            },
        )

    assert response.status_code in (302, 303)
    assert m_update.call_args.args[0] == [{
        "technology_type_id": 6,
        "name": "ВИЭ",
        "display_order": 1,
        "station_type_ids": ["2", "5"],
    }]


def test_add_technology_type_form_populates_multiple_station_choices(client):
    station_types = [types.SimpleNamespace(id=2, name="СЭС"), types.SimpleNamespace(id=5, name="ВЭС")]
    with patch(
        "app.refdata.routes.refdata_for_stations.technologies.technology_type_routes.get_station_type_list_full",
        return_value=station_types,
    ), patch(
        "app.refdata.routes.refdata_for_stations.technologies.technology_type_routes.render_template",
        return_value="",
    ) as m_render:
        response = client.get("/refdata/add_technology_type")

    assert response.status_code == 200
    form = m_render.call_args.kwargs["form"]
    assert form.station_type_ids.choices == [(2, "СЭС"), (5, "ВЭС")]


def test_export_technology_type_ok(client):
    from io import BytesIO
    with patch("app.refdata.routes.refdata_for_stations.technologies.technology_type_routes.export_technology_type_service") as m_export:
        m_export.return_value = BytesIO(b"PK\x03\x04dummy-xlsx")
        resp = client.get("/refdata/export_technology_type")
        assert resp.status_code == 200
        assert resp.headers.get("Content-Type").startswith(
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )














