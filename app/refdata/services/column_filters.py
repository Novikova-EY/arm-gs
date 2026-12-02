"""Full column options and filtering before reference-data pagination."""

from flask import has_request_context, request
from sqlalchemy import inspect

from app.refdata.services.filter_values import parse_multi_filter


FILTER_PREFIX = "refdata_column_"


def _column_values(row, field, mapper):
    if field == "__row_number__":
        value = getattr(row, "_refdata_display_number", None)
        return [("" if value is None else str(value), None)]

    if "." in field:
        value = row
        for part in field.split("."):
            value = getattr(value, part, None) if value is not None else None
        if value is None:
            return [("", None)]
        label = getattr(value, "name", value)
        return [(str(label or ""), getattr(row, "display_order", None))]

    value = getattr(row, field)
    relation = mapper.relationships.get(field)
    if field in mapper.column_attrs or (
        relation is None and (value is None or not hasattr(value, "name"))
    ):
        return [("" if value is None else str(value), getattr(row, "display_order", None))]

    related_rows = value if relation is not None and relation.uselist else [value]
    values = []
    for related in related_rows:
        if related is None:
            continue
        label = related.name
        if field == "energy_zone":
            label = f"{related.number} ({label})"
        values.append((str(label or ""), getattr(related, "display_order", None)))
    return values or [("", None)]


def filter_refdata_query(query, fields, *, rows=None):
    """Use the same column selections for paginated tables and exports."""
    if not has_request_context() or not request.path.startswith("/refdata/"):
        return query
    selected = {}
    start_index = 0 if fields and fields[0] == "__row_number__" else 1
    for index, field in enumerate(fields, start=start_index):
        key = f"{FILTER_PREFIX}{index}"
        if key in request.args:
            selected[field] = set(map(str, parse_multi_filter(request.args[key]) or []))
    if not selected:
        return query

    model = query.column_descriptions[0]["entity"]
    mapper = inspect(model)
    if rows is None:
        rows = query.all()
    ids = [row.id for row in rows if all(
        any(value in allowed for value, _ in _column_values(row, field, mapper))
        for field, allowed in selected.items()
    )]
    return query.filter(model.id.in_(ids))


def paginate_refdata(query, fields, *, page, per_page):
    """Build options from the version-scoped query, then filter and paginate it.

    Fields follow the table's columns after the ordinal column. Keeping this at
    the query boundary prevents options from depending on the rendered page.
    """
    if not has_request_context() or not request.path.startswith("/refdata/"):
        return query.paginate(page=page, per_page=per_page, error_out=False)

    model = query.column_descriptions[0]["entity"]
    mapper = inspect(model)
    rows = query.all()
    options = {}
    start_index = 0 if fields and fields[0] == "__row_number__" else 1
    for index, field in enumerate(fields, start=start_index):
        key = f"{FILTER_PREFIX}{index}"
        values = {}
        for row in rows:
            for value, order in _column_values(row, field, mapper):
                existing = values.get(value)
                if existing is None:
                    values[value] = {"value": value, "label": value or "(Пусто)", "display_order": order}
                elif order is not None and (existing["display_order"] is None or order < existing["display_order"]):
                    existing["display_order"] = order
        options[index] = {"filterKey": key, "options": list(values.values())}

    query = filter_refdata_query(query, fields, rows=rows)
    pagination = query.paginate(page=page, per_page=per_page, error_out=False)
    pagination.refdata_filter_options = options
    return pagination
