from pathlib import Path
from types import SimpleNamespace
from html.parser import HTMLParser

import pytest
from jinja2 import ChoiceLoader, DictLoader, Environment, FileSystemLoader


class TileParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tiles = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if "home-outline__tile" in attrs.get("class", "").split():
            self.tiles.append(attrs)


@pytest.mark.parametrize("dataset", ["daymonth_info", "hour_info", "month_info", "rational_struct_functionals", "rational_struct_k0", "rational_struct_zones", "rational_struct_base", "line_capital_investments"])
@pytest.mark.parametrize("version_id", [37, None])
def test_dataset_tile_status_and_style(dataset, version_id):
    templates = Path(__file__).resolve().parents[2] / "app" / "templates"
    env = Environment(
        loader=ChoiceLoader([
            DictLoader({"hub_base.html": "{% block extra_head %}{% endblock %}{% block content %}{% endblock %}"}),
            FileSystemLoader(templates),
        ]),
        autoescape=True,
    )
    html = env.get_template("output_documents_transfer.html").render(
        current_user=SimpleNamespace(is_authenticated=True, is_admin=False),
        versions=[],
        selected_version_id=version_id,
        json_groups=[{
            "column": 1,
            "title": "common",
            "files": [{"dataset": dataset, "filename": dataset + ".json", "kind": "dataset", "enabled": True}],
        }],
        url_for=lambda endpoint, **kwargs: "/" + endpoint,
    )
    parser = TileParser()
    parser.feed(html)
    tile = parser.tiles[-1]

    if dataset in ("rational_struct_functionals", "rational_struct_k0", "rational_struct_zones"):
        assert "output-doc-future" not in tile["class"].split()
        assert "output-doc-2027" not in tile["class"].split()
        assert "Скоро" not in html
        if dataset == "rational_struct_zones" and version_id:
            assert tile["href"] == "/exchange_api_bp.get_dataset_by_version"
    elif dataset == "rational_struct_base":
        assert "output-doc-future" not in tile["class"].split()
        assert "output-doc-2027" not in tile["class"].split()
        assert "Скоро" in html
        assert "bi-clock" in html
        assert "Скоро будет разработано" in html
        assert ">2027</span>" not in html
        assert "Перспектива" not in html
    else:
        assert "output-doc-future" in tile["class"].split()
        if dataset == "line_capital_investments":
            assert "output-doc-2027" not in tile["class"].split()
            assert "Перспектива" in html
            assert ">2027</span>" not in html
        else:
            assert "output-doc-2027" in tile["class"].split()
            assert "background: #e8e5d3;" in html
            assert "background: #dcd6b9;" in html
            assert ">2027</span>" in html
            assert "Разработка запланирована на 2027 год" in html
            assert "Перспектива" not in html
        assert "Скоро" not in html
        assert "background: #e8eaed;" in html
    if version_id:
        assert tile["data-dataset"] == dataset
        assert tile["href"] == "/exchange_api_bp.get_dataset_by_version"
    else:
        assert tile["aria-disabled"] == "true"


def test_power_energy_country_has_one_json_button_on_output_documents_page():
    from app.api.services.output_documents_catalog import build_output_document_groups

    templates = Path(__file__).resolve().parents[2] / "app" / "templates"
    env = Environment(
        loader=ChoiceLoader([
            DictLoader({"hub_base.html": "{% block content %}{% endblock %}"}),
            FileSystemLoader(templates),
        ]),
        autoescape=True,
    )
    item = next(
        item
        for group in build_output_document_groups()
        for item in group["files"]
        if item["dataset"] == "power_energy_export_import_country"
    )
    html = env.get_template("output_documents_transfer.html").render(
        current_user=SimpleNamespace(is_authenticated=True, is_admin=True),
        versions=[],
        selected_version_id=37,
        can_export_excel=True,
        json_groups=[{"column": 1, "title": "common", "files": [item]}],
        url_for=lambda endpoint, **kwargs: "/" + endpoint,
    )

    parser = TileParser()
    parser.feed(html)
    tile = next(
        tile for tile in parser.tiles
        if tile.get("data-dataset") == "power_energy_export_import_country"
    )
    assert tile["href"] == "/exchange_api_bp.get_dataset_by_version"
    assert html.count('data-dataset="power_energy_export_import_country"') == 2
    assert 'class="output-doc-excel-btn output-doc-excel"' in html
    assert 'href="/start.export_output_document_excel"' in html
    assert "Скоро" not in html
    assert item["enabled"] is True


@pytest.mark.parametrize("dataset", [
    "rational_struct_load_graf_import_to_java",
])
@pytest.mark.parametrize("version_id", [37, None])
def test_mock_tiles_use_default_blue_style(dataset, version_id):
    from app.api.services.output_documents_catalog import build_output_document_groups

    templates = Path(__file__).resolve().parents[2] / "app" / "templates"
    env = Environment(
        loader=ChoiceLoader([
            DictLoader({"hub_base.html": "{% block content %}{% endblock %}"}),
            FileSystemLoader(templates),
        ]),
        autoescape=True,
    )
    groups = build_output_document_groups(public_datasets=[])
    item = next(item for group in groups for item in group["files"] if item["dataset"] == dataset)
    assert item["kind"] == "mock"
    html = env.get_template("output_documents_transfer.html").render(
        current_user=SimpleNamespace(is_authenticated=True, is_admin=True),
        versions=[],
        selected_version_id=version_id,
        json_groups=[{"column": 3, "title": "rational_struct_calc", "files": [item]}],
        url_for=lambda endpoint, **kwargs: (
            "/static/" + kwargs["filename"] if endpoint == "static" else "/" + endpoint
        ),
    )
    parser = TileParser()
    parser.feed(html)
    tile = parser.tiles[-1]
    assert tile["class"].split() == [
        "home-outline__tile", "output-doc-dataset", "output-doc-mock-export"
    ]
    assert tile["href"] == "/daily_graphs_mock_export"
    assert tile["data-dataset"] == dataset
    assert "data-mock-export" in tile
    assert tile["target"] == "_blank"
    assert tile["rel"] == "noopener noreferrer"
    assert "Скоро" not in html
    assert "bi-clock" not in html
    assert 'class="output-doc-excel-btn output-doc-excel"' in html
    assert 'href="/start.export_output_document_excel"' in html
    assert "Выгрузить rational_struct_load_graf_import_to_java.json в Excel" in html


def test_tesfuel_export_year_bounds_include_planning_period_and_current_years():
    from app.start.routes.start_routes import _tesfuel_export_year_bounds

    assert _tesfuel_export_year_bounds({
        "current_year": 2024,
        "period_start": 2025,
        "period_end": 2030,
    }) == (2023, 2030)
    assert _tesfuel_export_year_bounds({
        "current_year": 2024,
        "period_start": 2021,
        "period_end": 2023,
    }) == (2021, 2024)
    assert _tesfuel_export_year_bounds(None) == (None, None)


def test_gs_sipr_contains_tesfuel_export_and_shows_selected_version_period():
    templates = Path(__file__).resolve().parents[2] / "app" / "templates"
    env = Environment(
        loader=ChoiceLoader([
            DictLoader({"hub_base.html": "{% block content %}{% endblock %}"}),
            FileSystemLoader(templates),
        ]),
        autoescape=True,
    )
    html = env.get_template("output_documents_transfer.html").render(
        current_user=SimpleNamespace(is_authenticated=True, is_admin=False),
        versions=[{
            "database_version": 37,
            "version_number": "СиПР 2025-2030",
            "planning_scheme": "sipr",
            "current_year": 2024,
            "period_start": 2025,
            "period_end": 2030,
        }],
        selected_version_id=37,
        selected_version={
            "database_version": 37,
            "planning_scheme": "sipr",
            "current_year": 2024,
            "period_start": 2025,
            "period_end": 2030,
        },
        tesfuel_start_year=2023,
        tesfuel_end_year=2030,
        json_groups=[{
            "column": 2,
            "title": "gs_sipr",
            "files": [{
                "dataset": "load_forecast",
                "filename": "load_forecast.json",
                "kind": "dataset",
                "enabled": True,
            }],
        }],
        url_for=lambda endpoint, **kwargs: "/" + endpoint + "?" + "&".join(
            f"{key}={value}" for key, value in kwargs.items()
        ),
    )

    assert "tesfuel_info.json" in html
    assert "Потребность ТЭС в топливе" not in html
    assert 'class="home-outline__tile output-doc-dataset"' in html
    assert 'data-tesfuel-json' in html
    assert 'data-planning-scheme="sipr"' in html
    assert 'data-period-start="2025"' in html
    assert 'data-tesfuel-export' in html
    assert "/fuel_bp.tesfuel_info_export" in html
    assert "/fuel_bp.tesfuel_info_export_excel" in html
    assert html.index("load_forecast.json") < html.index("tesfuel_info.json")
    assert 'if (link.hasAttribute("data-tesfuel-json")) return;' in html
    assert "2023" in html and "2030" in html


@pytest.mark.parametrize("key", ["powers", "technologies"])
@pytest.mark.parametrize("version_id", [37, None])
def test_result_tiles_link_to_external_api_and_interface(key, version_id):
    from app.api.services.output_documents_catalog import build_output_document_groups

    templates = Path(__file__).resolve().parents[2] / "app" / "templates"
    env = Environment(
        loader=ChoiceLoader([
            DictLoader({"hub_base.html": "{% block content %}{% endblock %}"}),
            FileSystemLoader(templates),
        ]),
        autoescape=True,
    )
    groups = build_output_document_groups(public_datasets=[])
    dataset = "rational_struct_export_from_java_" + key
    item = next(item for group in groups for item in group["files"] if item["dataset"] == dataset)
    assert item["kind"] == "external"
    assert item["enabled"] is True
    html = env.get_template("output_documents_transfer.html").render(
        current_user=SimpleNamespace(is_authenticated=True, is_admin=True),
        versions=[],
        selected_version_id=version_id,
        json_groups=groups,
        url_for=lambda endpoint, **kwargs: (
            "/rational_structure/calculated_values/" + kwargs["dataset_key"]
            if endpoint == "rational_structure_module_bp.calculated_values" else "/" + endpoint
        ),
    )
    parser = TileParser()
    parser.feed(html)
    api_url = "http://10.31.224.135:8080/api/v1/external-sync/views/ge_stage/v_" + dataset
    tile = next(tile for tile in parser.tiles if tile.get("href") == api_url)
    assert "output-doc-result" in tile["class"].split()
    assert "output-doc-mock" not in tile["class"].split()
    assert tile["target"] == "_blank"
    assert tile["rel"] == "noopener noreferrer"
    assert f'href="/rational_structure/calculated_values/{key}"' in html
    assert f"/static/mocks/{dataset}.json" not in html
