from unittest.mock import Mock

from app.electrical_intensity.services import electrical_intensity_page_cache as page_cache


class MemoryCache:
    def __init__(self):
        self.values = {}

    def get(self, key):
        return self.values.get(key)

    def set(self, key, value, timeout=None):
        self.values[key] = value


def test_page_context_is_cached_by_parameters_and_data_revision(monkeypatch):
    monkeypatch.setattr(page_cache, "cache", MemoryCache())
    monkeypatch.setattr(page_cache, "get_current_version", lambda: 7)
    revision = [3]
    monkeypatch.setattr(
        page_cache,
        "get_electrical_intensity_data_revision",
        lambda: revision[0],
    )
    build = Mock(return_value={"years": [2024], "rows": []})
    monkeypatch.setattr(page_cache, "build_electrical_intensity_page_context", build)
    params = {
        "start_year": 2024,
        "end_year": 2024,
        "display_years": [2024],
        "fd_filter_ids": frozenset({2, 1}),
        "ved_filter_ids": frozenset(),
        "has_active_filters": False,
    }

    first = page_cache.get_cached_electrical_intensity_page_context(**params)
    first["route_only_value"] = True
    second = page_cache.get_cached_electrical_intensity_page_context(**params)

    assert second == {"years": [2024], "rows": []}
    build.assert_called_once()
    assert build.call_args.kwargs["version_id"] == 7

    revision[0] += 1
    page_cache.get_cached_electrical_intensity_page_context(**params)

    assert build.call_count == 2
