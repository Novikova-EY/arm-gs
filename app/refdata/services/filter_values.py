"""Helpers for values submitted by the shared reference-data column filters."""

import json


def parse_multi_filter(value):
    """Return a decoded JSON list, or None when value is a legacy scalar filter."""
    if isinstance(value, (list, tuple)):
        return list(value)
    if not isinstance(value, str) or not value.startswith("["):
        return None
    try:
        parsed = json.loads(value)
    except (TypeError, ValueError):
        return None
    return parsed if isinstance(parsed, list) else None


def parse_multi_filter_ids(value):
    """Return an integer list for a shared filter payload, preserving empty selections."""
    values = parse_multi_filter(value)
    if values is None:
        return None
    try:
        return [int(item) for item in values]
    except (TypeError, ValueError):
        return []
