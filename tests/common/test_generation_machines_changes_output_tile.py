from html.parser import HTMLParser
from pathlib import Path
from types import SimpleNamespace

from jinja2 import ChoiceLoader, DictLoader, Environment, FileSystemLoader


class _TileParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tiles = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if "home-outline__tile" in attrs.get("class", "").split():
            self.tiles.append(attrs)


def test_generation_machines_changes_tile_targets_versioned_json_api():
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
        if item["dataset"] == "generation_machines_changes"
    )
    html = env.get_template("output_documents_transfer.html").render(
        current_user=SimpleNamespace(is_authenticated=True, is_admin=False),
        versions=[],
        selected_version_id=46,
        json_groups=[{"column": 1, "title": "common", "files": [item]}],
        url_for=lambda endpoint, **kwargs: (
            "/exchange_api_bp.get_dataset_by_version/"
            f"{kwargs.get('database_version', '')}/"
            f"{kwargs.get('dataset', '')}"
        ),
    )

    parser = _TileParser()
    parser.feed(html)
    tile = parser.tiles[-1]
    assert item["kind"] == "dataset"
    assert item["enabled"] is True
    assert tile["href"] == (
        "/exchange_api_bp.get_dataset_by_version/"
        "46/generation_machines_changes"
    )
    assert tile["data-dataset"] == "generation_machines_changes"
    assert "Скоро" not in html
