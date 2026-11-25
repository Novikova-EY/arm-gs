from pathlib import Path


def test_territories_blueprint_exposes_only_the_start_page(app):
    from app.territories.routes import territories_bp

    app.register_blueprint(territories_bp, url_prefix="/territories")

    endpoints = {
        rule.endpoint
        for rule in app.url_map.iter_rules()
        if rule.endpoint.startswith("territories_bp.")
    }

    assert endpoints == {"territories_bp.territories_start"}


def test_territories_start_template_has_no_power_transfers_tile():
    template = (
        Path(__file__).resolve().parents[2]
        / "app"
        / "templates"
        / "territories"
        / "territories_start.html"
    ).read_text(encoding="utf-8")

    assert "Перетоки" not in template
    assert "territories_bp.power_transfers" not in template
    assert "economics_bp.hub" in template
