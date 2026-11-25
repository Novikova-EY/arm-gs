"""Server-rendered source columns must align with the header and year columns."""
from html.parser import HTMLParser
from pathlib import Path
from types import SimpleNamespace

import pytest
from werkzeug.datastructures import MultiDict
from jinja2 import Environment

SOURCE = Path("app/templates/power_demand/power_demand_summary.html").read_text(encoding="utf-8")


class Tags(HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.tags = []
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))

    def find(self, tag):
        return [attrs for name, attrs in self.tags if name == tag]


@pytest.mark.parametrize("years", [[], [2026, 2032]])
def test_header_and_colgroup_have_two_sources_and_matching_total_width(years):
    start = SOURCE.index("<colgroup>")
    end = SOURCE.index("</thead>", start) + len("</thead>")
    rendered = Environment().from_string(SOURCE[start:end]).render(
        years=years, summary_route_variant="coeff", coeff_base_year=2025,
        show_perimeter_variant_column=True, show_hist_col=False,
        coeff_period_header_groups=[{"key": "medium", "label": "План", "colspan": 2 * len(years)}] if years else [],
        active_summary="oes", year_features={}, request=SimpleNamespace(args=MultiDict()),
    )
    parsed = Tags(rendered)
    source_cols = [attrs for attrs in parsed.find("col") if attrs.get("class") == "summary-col-coeff-mixin-source"]
    assert [attrs["data-coeff-source-period"] for attrs in source_cols] == ["medium", "long"]
    source_headers = [attrs for attrs in parsed.find("th") if "data-coeff-source-period" in attrs]
    assert [attrs["data-coeff-source-period"] for attrs in source_headers] == ["medium", "long"]
    assert "k СиПР" in rendered
    assert "k ГС" in rendered
    assert "Выбор коэффициента" not in rendered
    group = next(attrs for attrs in parsed.find("th") if "power-demand-coeff-mixin-group-th" in attrs.get("class", ""))
    assert group["colspan"] == "6"
    assert len(parsed.find("col")) == 11 + len(years)


@pytest.mark.parametrize("coefficient_row", [True, False])
@pytest.mark.parametrize("key,mixin_ui,cz_total", [
    ("combined_on_oes", True, False), ("max_power", False, False),
    ("peak_datetime", False, False), ("cz_total_example", False, True),
])
def test_all_row_types_reserve_seven_coefficient_cells(coefficient_row, key, mixin_ui, cz_total):
    if coefficient_row:
        start = SOURCE.rindex("{% if _pd_coeff_mixin_ui %}")
        end = SOURCE.index("{% set coeff_k_map", start)
    else:
        start = SOURCE.index("{% if summary_route_variant == 'coeff' %}\n                    {% if _pd_coeff_mixin_ui %}")
        end = SOURCE.index("{% set _pd_south_without_nt_manual", start)
    rendered = Environment().from_string(SOURCE[start:end]).render(
        summary_route_variant="coeff", _pd_coeff_mixin_ui=mixin_ui, _cz_fo_tot=cz_total,
        row={"parameter_key": key},
    )
    cells = Tags(rendered).find("td")
    assert len(cells) == 7
    if mixin_ui or not coefficient_row:
        assert [cell.get("data-coeff-source-period") for cell in cells[-2:]] == ["medium", "long"]
