from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


def test_shared_column_filter_assets_are_loaded_on_all_refdata_pages():
    base_template = (ROOT / "app/templates/base.html").read_text(encoding="utf-8")

    assert "request.path.startswith('/refdata/')" in base_template
    assert "endswith('/equipment_group')" not in base_template
    assert "css/refdata/column_filters.css" in base_template
    assert "js/refdata/refdata_column_filters.js" in base_template
    assert 'id="refdata-column-filter-options"' in base_template
    assert "pagination.refdata_filter_options|tojson" in base_template


def test_refdata_column_filters_use_project_dropdown_controls_and_filter_table_rows():
    script = (ROOT / "app/static/js/refdata/refdata_column_filters.js").read_text(encoding="utf-8")

    assert 'toggle.setAttribute("aria-haspopup", "true")' in script
    assert 'menu.className = "dropdown-menu p-2 excel-filter-menu refdata-filter-menu"' in script
    assert "input.name = groupName" in script
    assert 'checkbox.checked ? "Да" : "Нет"' in script
    assert 'toggle.classList.toggle("btn-primary", hasActiveFilter)' in script
    assert "hasActiveFilter = selected.size < options.length" in script
    assert "document.body.appendChild(menu)" in script
    assert 'const readLegacyFilter = (dropdown) =>' in script
    assert 'const legacyDropdown = header.querySelector(".dropdown");' in script
    assert 'legacyDropdown?.remove();' in script
    assert 'options.set(key, {value: key, label: text || "(Пусто)", displayOrder});' in script
    assert "refdata-filterable-header-has-dropdown" not in script
    assert "header.dataset.refdataFilterOptions" in script
    assert 'document.getElementById("refdata-column-filter-options")' in script
    assert "fullOptions?.[columnIndex]" in script
    assert "params.has(serverFilter.filterKey)" in script
    assert 'data-refdata-clear-all-filters' in script
    assert 'params.set(filterKey, JSON.stringify(selectedValues))' in script
    assert 'if (table.querySelector("[data-column-filter]")) return;' not in script
    assert "if (!headerRow) return;" in script
    assert "if (!rows.length) return;" not in script
    assert 'label: "(Пусто)"' in script
    assert 'menu.classList.add("show")' in script
    assert 'if (!wrapper.contains(event.target) && !menu.contains(event.target)) closeMenu()' in script
    assert 'toggle.title = `Фильтр: ${headerLabel}`' in script
    assert 'search.setAttribute("aria-label", `Поиск значений столбца «${headerLabel}»`)' in script
    assert 'normalize(label) === "№"' in script
    assert 'a[href*="sort_by=number"]' in script
    assert 'menu.style.top = `${Math.max(margin, Math.min(top, maxTop))}px`' in script
    assert "Выбрать все" in script
    assert "Применить" in script
    assert "Сбросить" in script
    assert 'row.hidden = filteredColumns.some' in script
    assert 'const query = normalize(search.value);' in script
    assert 'const selected = column.appliedInputs;' in script
    assert 'normalize(option.closest("label")?.textContent).includes(query)' in script
    assert 'options.forEach((option) => { option.checked = selectedOptionSet.has(option); });' in script
    assert 'search.dispatchEvent(new Event("input", {bubbles: true}));' in script
    assert 'label.includes("порядок отображения") || label.includes("display_order")' in script
    assert 'Number.isFinite(Number(orderText))' in script
    assert 'left.displayOrder - right.displayOrder' in script
    assert r"\/refdata\/equipment_group" not in script


def test_legacy_filter_sources_keep_full_reference_lists():
    district_route = (ROOT / "app/refdata/routes/territories/regional_district_routes.py").read_text(encoding="utf-8")
    district_template = (ROOT / "app/templates/refdata/territories/regional_district/regional_district.html").read_text(encoding="utf-8")
    energy_area_template = (ROOT / "app/templates/refdata/energy_systems/energy_area/energy_area.html").read_text(encoding="utf-8")

    assert "energy_zones = get_energy_zone_list_full()" in district_route
    assert "energy_zone_list = [(ez.id, ez.number, ez.name) for ez in energy_zones]" in district_route
    assert "{% for id, number, name in energy_zone_list %}" in district_template
    assert "{{ number }} ({{ name }})" in district_template
    assert "{% for regional_district_id, regional_district_name in regional_district_list %}" in energy_area_template


def test_shared_filter_payloads_support_multi_value_server_filters():
    from app.refdata.services.filter_values import parse_multi_filter, parse_multi_filter_ids

    assert parse_multi_filter('["alpha", "beta"]') == ["alpha", "beta"]
    assert parse_multi_filter_ids('["3", "7"]') == [3, 7]
    assert parse_multi_filter_ids("[]") == []
    assert parse_multi_filter("alpha") is None


def test_common_dropdown_search_preserves_refdata_filter_option_order():
    script = (ROOT / "app/static/js/common/excel_filter_dropdown_search.js").read_text(encoding="utf-8")

    assert 'if (!menu.matches(".refdata-filter-menu")) sortOptionRows(entries);' in script


def test_active_refdata_filter_icon_keeps_bootstrap_primary_background():
    stylesheet = (ROOT / "app/static/css/refdata/column_filters.css").read_text(encoding="utf-8")

    assert ".refdata-filter-toggle:not(.btn-primary)" in stylesheet
    assert ".refdata-filterable-header-has-dropdown" not in stylesheet
    assert "background-color: var(--bs-body-bg, #fff)" in stylesheet
