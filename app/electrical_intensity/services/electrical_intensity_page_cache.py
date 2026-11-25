"""Кэш контекста страницы электроемкости."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from flask import g, has_request_context

from app.common.services.database_version_services import get_current_version
from app.electrical_intensity.services.data_refresh_services import (
    get_electrical_intensity_data_revision,
)
from app.electrical_intensity.services.electrical_intensity_services import (
    build_electrical_intensity_page_context,
)
from app.extensions import cache

_PAGE_CONTEXT_CACHE_TIMEOUT = 300


def _cache_key(version_id: int | None, data_revision: int, page_kwargs: dict) -> str:
    payload = {
        key: sorted(value) if isinstance(value, (set, frozenset)) else value
        for key, value in page_kwargs.items()
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    digest = hashlib.sha256(encoded.encode("utf-8")).hexdigest()
    version_token = version_id if version_id is not None else "none"
    return f"electrical_intensity:page_context:v{version_token}:r{data_revision}:{digest}"


def _page_version_and_revision() -> tuple[int | None, int]:
    if has_request_context():
        page_revision = getattr(g, "electrical_intensity_page_revision", "")
        if ":data:" in page_revision:
            version_token, revision_token = page_revision.rsplit(":data:", 1)
            try:
                version_id = int(version_token) if version_token != "None" else None
                return version_id, int(revision_token)
            except ValueError:
                pass
    return get_current_version(), get_electrical_intensity_data_revision()


def get_cached_electrical_intensity_page_context(**page_kwargs: Any) -> dict[str, Any]:
    """Reuse calculated page data until its source revision or filters change."""
    version_id, data_revision = _page_version_and_revision()
    key = _cache_key(version_id, data_revision, page_kwargs)
    cached = cache.get(key)
    if cached is not None:
        return dict(cached)

    context = build_electrical_intensity_page_context(
        version_id=version_id,
        **page_kwargs,
    )
    cache.set(key, dict(context), timeout=_PAGE_CONTEXT_CACHE_TIMEOUT)
    return context
