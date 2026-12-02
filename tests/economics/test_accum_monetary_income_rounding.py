from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.common.services import economics_fd_data_cache
from app.economics.services import accum_monetary_income_services as service


@pytest.mark.parametrize(
    "rounding_digits,expected",
    [
        (-1, "1"),
        (0, "1,2345"),
        (1, "1,2"),
        (2, "1,23"),
        (3, "1,235"),
    ],
)
def test_editable_cell_value_uses_selected_rounding(rounding_digits, expected):
    assert service._format_cell_input_value(Decimal("1.2345"), rounding_digits) == expected


def test_page_context_applies_rounding_to_editable_values(monkeypatch):
    district = SimpleNamespace(
        id=1,
        name="Центральный федеральный округ",
        name_full="Центральный федеральный округ",
        name_abr="ЦФО",
    )
    monkeypatch.setattr(service, "get_current_version", lambda: 1)
    monkeypatch.setattr(
        service,
        "federal_districts_for_accum_monetary_income_page",
        lambda: [district],
    )
    monkeypatch.setattr(
        service,
        "_load_values_by_fd_year",
        lambda **kwargs: {2025: Decimal("1.2345")},
    )
    monkeypatch.setattr(service, "get_federal_district_list_full", lambda: [])
    monkeypatch.setattr(service, "get_year_feature_dict", lambda: {})

    context = service.build_accum_monetary_income_page_context(
        rounding_digits=1,
        start_year=2025,
        end_year=2025,
        display_years=[2025],
        filter_year_list=[2025],
        coeff_base_year=2025,
        summary_include_medium_years=False,
        summary_include_long_years=False,
        fd_filter_ids=frozenset(),
        has_active_filters=False,
    )

    row = context["accum_monetary_income_rows"][0]
    assert row["cells_input"][2025] == "1,2"
    assert row["cell_tooltips"][2025] == "1,2345"


class FormData:
    def getlist(self, key):
        return {
            "fd_id[]": ["1"],
            "cell_year[]": ["2025"],
            "cell_value[]": ["1,2"],
        }[key]


@pytest.mark.parametrize("old_value", [Decimal("1.2345"), Decimal("1.2000")])
def test_saving_rounded_unchanged_cell_preserves_stored_precision(monkeypatch, old_value):
    row = SimpleNamespace(
        accum_monetary_income_mln_rub=old_value,
        modified_by=None,
    )
    monkeypatch.setattr(service, "get_current_version", lambda: 1)
    monkeypatch.setattr(service, "_username", lambda: "tester")
    monkeypatch.setattr(service, "_get_or_create_fd_row", lambda *args: row)
    monkeypatch.setattr(
        service,
        "log_accum_monetary_income_cell_change",
        lambda *args, **kwargs: pytest.fail("unexpected change log"),
    )
    monkeypatch.setattr(
        economics_fd_data_cache,
        "invalidate_economics_fd_data_cache",
        lambda *args: pytest.fail("unexpected cache invalidation"),
    )

    updated, skipped = service.save_accum_monetary_income_from_post(
        FormData(), rounding_digits=1
    )

    assert (updated, skipped) == (0, 1)
    assert row.accum_monetary_income_mln_rub == old_value


def test_saving_changed_rounded_cell_writes_the_new_value(monkeypatch):
    row = SimpleNamespace(
        accum_monetary_income_mln_rub=Decimal("1.2345"),
        modified_by=None,
    )
    logged = []
    invalidated = []
    monkeypatch.setattr(service, "get_current_version", lambda: 1)
    monkeypatch.setattr(service, "_username", lambda: "tester")
    monkeypatch.setattr(service, "_get_or_create_fd_row", lambda *args: row)
    monkeypatch.setattr(service, "_territory_label_for_log", lambda fd_id: "ЦФО")
    monkeypatch.setattr(
        service,
        "log_accum_monetary_income_cell_change",
        lambda *args, **kwargs: logged.append(args),
    )
    monkeypatch.setattr(
        economics_fd_data_cache,
        "invalidate_economics_fd_data_cache",
        lambda *args: invalidated.append(args),
    )

    class ChangedFormData(FormData):
        def getlist(self, key):
            fields = super().getlist(key)
            return ["1,3"] if key == "cell_value[]" else fields

    updated, skipped = service.save_accum_monetary_income_from_post(
        ChangedFormData(), rounding_digits=1
    )

    assert (updated, skipped) == (1, 0)
    assert row.accum_monetary_income_mln_rub == Decimal("1.3")
    assert logged
    assert invalidated == [(1, "accum_monetary_income")]
