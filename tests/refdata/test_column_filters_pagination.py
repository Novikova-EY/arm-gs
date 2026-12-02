import ast
import json
from pathlib import Path

import pytest
from flask import Flask
from flask_sqlalchemy.query import Query
from sqlalchemy import Column, ForeignKey, Integer, String, create_engine
from sqlalchemy.orm import Session, declarative_base, relationship

from app.refdata.services.column_filters import paginate_refdata


@pytest.fixture
def reference_query():
    base = declarative_base()

    class District(base):
        __tablename__ = "districts"
        id = Column(Integer, primary_key=True)
        name = Column(String)
        display_order = Column(Integer)
        record_id = Column(ForeignKey("records.id"))

    class Record(base):
        __tablename__ = "records"
        id = Column(Integer, primary_key=True)
        version_id = Column(Integer)
        name = Column(String)
        name_rp = Column(String)
        display_order = Column(Integer)
        districts = relationship(District)

        @property
        def first_district(self):
            return self.districts[0] if self.districts else None

    engine = create_engine("sqlite://")
    base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add_all([
            Record(id=1, version_id=1, name="Alpha", name_rp="First", display_order=4,
                   districts=[District(name="North", display_order=2)]),
            Record(id=2, version_id=1, name="Beta", name_rp="Second", display_order=3,
                   districts=[District(name="South", display_order=1)]),
            Record(id=3, version_id=1, name="Gamma", name_rp="Third", display_order=2,
                   districts=[District(name="North", display_order=2), District(name="East", display_order=3)]),
            Record(id=4, version_id=1, name="Delta", name_rp="Fourth", display_order=1),
            Record(id=5, version_id=1, name="Other", name_rp=None, display_order=None),
            Record(id=6, version_id=2, name="Hidden version", name_rp="Hidden", display_order=0),
        ])
        session.commit()
        yield Flask(__name__), Query(Record, session=session).filter(Record.version_id == 1).order_by(Record.id)
    engine.dispose()


FIELDS = ("name", "name_rp", "display_order", "districts")


def paginate(reference_query, filters=None, page=1, per_page=2):
    app, query = reference_query
    args = {f"refdata_column_{index}": json.dumps(values) for index, values in (filters or {}).items()}
    with app.test_request_context("/refdata/regional_energy_system", query_string=args):
        return paginate_refdata(query, FIELDS, page=page, per_page=per_page)


def test_options_include_every_page_and_remain_version_scoped(reference_query):
    first = paginate(reference_query)
    last = paginate(reference_query, page=3)

    assert [row.name_rp for row in first.items] == ["First", "Second"]
    assert first.total == 5
    assert first.refdata_filter_options == last.refdata_filter_options
    assert {option["value"] for option in first.refdata_filter_options[2]["options"]} == {
        "First", "Second", "Third", "Fourth", "",
    }
    assert first.refdata_filter_options[2]["filterKey"] == "refdata_column_2"


def test_multi_selection_filters_before_pagination_and_keeps_full_options(reference_query):
    result = paginate(reference_query, {2: ["First", "Third", "Fourth"]}, page=2)

    assert result.total == 3
    assert [row.name_rp for row in result.items] == ["Fourth"]
    assert len(result.refdata_filter_options[2]["options"]) == 5


@pytest.mark.parametrize("values", [[], ["No such value"], ["Hidden"]])
def test_no_matches_still_expose_full_options(reference_query, values):
    result = paginate(reference_query, {2: values})

    assert result.total == 0
    assert result.items == []
    assert len(result.refdata_filter_options[2]["options"]) == 5


def test_blank_values_are_selectable(reference_query):
    result = paginate(reference_query, {2: [""]})

    assert [row.name for row in result.items] == ["Other"]
    empty = next(option for option in result.refdata_filter_options[2]["options"] if option["value"] == "")
    assert empty["label"] == "(Пусто)"


def test_filters_intersect_columns_and_match_any_related_value(reference_query):
    result = paginate(reference_query, {2: ["Second", "Third"], 4: ["North"]})

    assert [row.name for row in result.items] == ["Gamma"]
    options = {option["value"]: option["display_order"] for option in result.refdata_filter_options[4]["options"]}
    assert options == {"North": 2, "South": 1, "East": 3, "": None}


def test_scalar_options_keep_display_order(reference_query):
    result = paginate(reference_query)
    options = {option["value"]: option["display_order"] for option in result.refdata_filter_options[2]["options"]}

    assert options == {"First": 4, "Second": 3, "Third": 2, "Fourth": 1, "": None}


def test_unmapped_scalar_properties_are_filterable_values():
    from types import SimpleNamespace

    from app.refdata.services.column_filters import _column_values

    row = SimpleNamespace(display_order=7)
    mapper = SimpleNamespace(column_attrs=(), relationships={})

    assert _column_values(row, "display_order", mapper) == [("7", 7)]


def test_technology_availability_options_use_display_names():
    from types import SimpleNamespace

    from app.refdata.services.column_filters import _column_values

    profile = SimpleNamespace(
        technology_availability=SimpleNamespace(name="открытая"),
        display_order=4,
    )
    mapper = SimpleNamespace(
        column_attrs=(),
        relationships={"technology_availability": SimpleNamespace(uselist=False)},
    )

    assert _column_values(profile, "technology_availability", mapper) == [("открытая", None)]


def test_ordinal_and_nested_relation_columns_support_filters(reference_query):
    import json

    app, query = reference_query
    rows = query.all()
    for index, row in enumerate(rows, start=1):
        row._refdata_display_number = index
    with app.test_request_context(
        "/refdata/example",
        query_string={
            "refdata_column_0": json.dumps(["3"]),
            "refdata_column_1": json.dumps(["North"]),
        },
    ):
        result = paginate_refdata(
            query,
            ("__row_number__", "first_district.name"),
            page=1,
            per_page=10,
        )

    assert [row.name for row in result.items] == ["Gamma"]
    assert {option["value"] for option in result.refdata_filter_options[0]["options"]} == {
        "1", "2", "3", "4", "5",
    }
    assert result.refdata_filter_options[1]["filterKey"] == "refdata_column_1"


def test_computed_related_properties_use_names_not_object_representations(reference_query):
    app, query = reference_query
    with app.test_request_context("/refdata/energy_area", query_string={"refdata_column_1": '["North"]'}):
        result = paginate_refdata(query, ("first_district",), page=1, per_page=2)

    assert [row.name for row in result.items] == ["Alpha", "Gamma"]
    assert {option["value"] for option in result.refdata_filter_options[1]["options"]} == {"North", "South", ""}


def test_options_deduplicate_values_and_keep_the_lowest_order(reference_query):
    app, query = reference_query
    rows = query.all()
    rows[2].name_rp = "First"
    with app.test_request_context("/refdata/regional_energy_system"):
        result = paginate_refdata(query, FIELDS, page=1, per_page=2)

    options = result.refdata_filter_options[2]["options"]
    first = [option for option in options if option["value"] == "First"]
    assert len(first) == 1
    assert first[0]["display_order"] == 2


def test_non_refdata_callers_keep_regular_pagination(reference_query):
    app, query = reference_query
    with app.test_request_context("/generation/example?refdata_column_2=[]"):
        result = paginate_refdata(query, FIELDS, page=1, per_page=2)

    assert result.total == 5
    assert len(result.items) == 2
    assert not hasattr(result, "refdata_filter_options")


def test_excel_export_uses_the_same_full_dataset_selection(reference_query, monkeypatch):
    import pandas as pd
    from app.refdata.services.gen_companies import gen_company_services

    app, query = reference_query
    monkeypatch.setattr(gen_company_services, "gen_company_query", lambda **kwargs: query)
    monkeypatch.setattr(gen_company_services, "log_to_db", lambda *args, **kwargs: None)
    with app.test_request_context("/refdata/export_gen_company", query_string={"refdata_column_1": '["Gamma", "Delta"]'}):
        output = gen_company_services.export_gen_company_service("test")

    worksheet = pd.read_excel(output)
    assert worksheet["Наименование"].tolist() == ["Gamma", "Delta"]


def test_all_refdata_list_services_supply_columns_before_pagination():
    root = Path(__file__).resolve().parents[2]
    checked = []
    for path in (root / "app/refdata/services").rglob("*_services.py"):
        tree = ast.parse(path.read_text(encoding="utf-8-sig"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.FunctionDef) or not node.name.startswith("get_") or not node.name.endswith("_list"):
                continue
            calls = [call for call in ast.walk(node) if isinstance(call, ast.Call)]
            pagination_calls = [call for call in calls if isinstance(call.func, ast.Attribute) and call.func.attr == "paginate"]
            shared_calls = [call for call in calls if isinstance(call.func, ast.Name) and call.func.id == "paginate_refdata"]
            if not pagination_calls and not shared_calls:
                continue
            if "organizations" in path.parts:
                continue  # These services have no reference-data pages or registered routes.
            if path.name == "equipment_group_services.py":
                assert "def get_equipment_group_filter_options(" in path.read_text(encoding="utf-8")
                continue  # Equipment already supplies complete, ID-aware column options.
            assert not pagination_calls, str(path)
            assert len(shared_calls) == 1, str(path)
            assert shared_calls[0].args[1].id == "COLUMN_FILTER_FIELDS"
            field_assignment = next(statement for statement in tree.body
                                    if isinstance(statement, ast.Assign)
                                    and any(isinstance(target, ast.Name) and target.id == "COLUMN_FILTER_FIELDS"
                                            for target in statement.targets))
            fields = ast.literal_eval(field_assignment.value)
            assert fields and all(isinstance(field, str) for field in fields)
            exports = [function for function in tree.body if isinstance(function, ast.FunctionDef)
                       and function.name.startswith("export_") and not function.name.endswith("_mappings_service")]
            assert exports
            for function in exports:
                assert any(isinstance(call, ast.Call) and isinstance(call.func, ast.Name)
                           and call.func.id == "filter_refdata_query" for call in ast.walk(function)), function.name
            checked.append(path)
    assert len(checked) == 25
