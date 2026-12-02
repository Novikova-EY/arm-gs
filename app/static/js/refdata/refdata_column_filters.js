(() => {
    const payloadElement = document.getElementById("refdata-column-filter-options");
    let fullOptions = null;
    try {
        fullOptions = payloadElement ? JSON.parse(payloadElement.textContent) : null;
    } catch (error) {
        fullOptions = null;
    }

    const normalize = (value) => String(value ?? "")
        .normalize("NFKC")
        .replace(/\s+/g, " ")
        .trim()
        .toLocaleLowerCase("ru-RU");
    const readParams = () => new URLSearchParams(window.location.search);
    const legacyKeys = [
        "display_order_filter",
        "equipment_group_filter",
        "technology_type_filter",
        "technology_block_type_filter",
        "technology_availability_filter",
    ];

    const parseValues = (params, key) => {
        if (!params.has(key)) return null;
        const values = params.getAll(key);
        if (values.length === 1) {
            try {
                const decoded = JSON.parse(values[0]);
                if (Array.isArray(decoded)) return decoded.map(String);
            } catch (error) {
                // Legacy routes may submit one value per query parameter.
            }
        }
        return values.map(String);
    };

    const optionValues = (option) => {
        if (Array.isArray(option.values)) return option.values.map(String);
        return [String(option.value ?? "")];
    };

    const readLegacyFilter = (dropdown) => {
        const header = dropdown?.closest?.("th") || dropdown?.header || null;
        const key = header?.dataset.refdataFilterKey;
        if (!key?.startsWith("column_")) return null;
        const columnIndex = Number(key.slice("column_".length));
        const legacyKey = legacyKeys[columnIndex];
        const params = readParams();
        if (!legacyKey || !params.has(legacyKey)) return null;
        const value = params.get(legacyKey) || "";
        let optionList = [];
        try {
            optionList = JSON.parse(header.dataset.refdataFilterOptions || "[]");
        } catch (error) {
            return [];
        }
        return optionList.filter((option) => {
            const label = normalize(option.label ?? option.value);
            if (value === "__empty__") return optionValues(option).includes("");
            if (columnIndex === 1 || ((columnIndex === 2 || columnIndex === 4) && !/^\d+$/.test(value))) {
                return label.includes(normalize(value));
            }
            return optionValues(option).includes(value);
        }).flatMap(optionValues);
    };

    const toOptionEntries = (sourceOptions, headerLabel = "") => {
        const options = new Map();
        (Array.isArray(sourceOptions) ? sourceOptions : []).forEach((option) => {
            const key = String(option.value ?? "");
            const emptyOption = {label: "(Пусто)"};
            const text = String(option.label ?? option.value ?? "") || emptyOption.label;
            const displayOrder = Number.isFinite(Number(option.display_order)) ? Number(option.display_order) : null;
            options.set(key, {value: key, label: text || "(Пусто)", displayOrder});
            options.get(key).values = optionValues(option);
        });
        const entries = [...options.values()];
        const label = normalize(headerLabel);
        if (label.includes("порядок отображения") || label.includes("display_order")) {
            entries.sort((left, right) => {
                const orderText = left.displayOrder;
                if (Number.isFinite(Number(orderText)) && left.displayOrder !== right.displayOrder) {
                    if (left.displayOrder === null) return 1;
                    if (right.displayOrder === null) return -1;
                    return left.displayOrder - right.displayOrder;
                }
                if (left.displayOrder !== null) return -1;
                if (right.displayOrder !== null) return 1;
                return left.label.localeCompare(right.label, "ru", {numeric: true, sensitivity: "base"});
            });
        }
        return entries;
    };

    const applyTableFilters = (table) => {
        const headerRow = table.tHead?.rows[0];
        if (!headerRow) return;
        const filteredColumns = [...headerRow.cells]
            .map((header, index) => header._refdataFilterState ? {header, index, ...header._refdataFilterState} : null)
            .filter(Boolean);
        if (!filteredColumns.length) return;
        const rows = [...table.querySelectorAll("tbody tr")];
        rows.forEach((row) => {
            row.hidden = filteredColumns.some((column) => {
                const selected = column.appliedInputs;
                if (selected.length === column.inputs.length) return false;
                if (!selected.length) return true;
                const cell = row.cells[column.index];
                if (!cell) return false;
                const stationTypeLabel = cell.querySelector(".station-type-picker-label");
                const checkbox = cell.querySelector("input[type='checkbox']");
                const select = cell.querySelector("select");
                const textInput = cell.querySelector("input:not([type='checkbox']):not([type='hidden'])");
                const stationTypeText = stationTypeLabel?.textContent.trim();
                const text = normalize(stationTypeLabel
                    ? (stationTypeText === stationTypeLabel.dataset.emptyLabel ? "" : stationTypeText)
                    : checkbox
                        ? (checkbox.checked ? "Да" : "Нет")
                        : select?.selectedOptions[0]?.textContent || textInput?.value || cell.textContent);
                return !selected.some((option) => {
                    let optionValues = [];
                    try {
                        optionValues = JSON.parse(option.dataset.optionValues || "[]").map(String);
                    } catch (error) {
                        optionValues = [option.value];
                    }
                    const isEmptyOption = option.value === "" || optionValues.includes("");
                    const isEmptyCell = !text
                        || Boolean(select && select.value === "")
                        || /^[\s\p{Pd}]*$/u.test(text);
                    return isEmptyOption ? isEmptyCell : text.includes(normalize(option.dataset.optionLabel));
                });
            });
        });
    };

    const attachFilter = (table, header, entries, filterKey) => {
        if (!entries.length || header._refdataFilterState) return;
        const headerLabel = normalize(header.textContent.replace(/[▲▼]/g, ""));
        const numberSortLink = header.querySelector('a[href*="sort_by=number"]');
        if ((normalize(headerLabel) === "№" && !table.classList.contains("technology-availability-table")) || numberSortLink) return;

        const legacyDropdown = header.querySelector(".dropdown");
        const params = readParams();
        let selectedValues = parseValues(params, filterKey);
        const legacySelection = readLegacyFilter(legacyDropdown || {header});
        if (selectedValues === null && legacySelection !== null) selectedValues = legacySelection;
        legacyDropdown?.remove();

        const wrapper = document.createElement("span");
        wrapper.className = "refdata-column-filter";
        header.classList.add("refdata-filterable-header");
        const toggle = document.createElement("button");
        toggle.type = "button";
        toggle.className = "btn btn-sm btn-outline-secondary refdata-filter-toggle";
        toggle.setAttribute("aria-haspopup", "true");
        toggle.setAttribute("aria-expanded", "false");
        toggle.setAttribute("aria-label", `Фильтр: ${headerLabel}`);
        toggle.title = `Фильтр: ${headerLabel}`;
        toggle.innerHTML = '<i class="bi bi-funnel" aria-hidden="true"></i>';
        wrapper.appendChild(toggle);
        header.appendChild(wrapper);

        const menu = document.createElement("div");
        menu.className = "dropdown-menu p-2 excel-filter-menu refdata-filter-menu";
        menu.setAttribute("role", "dialog");
        menu.setAttribute("aria-label", `Фильтр: ${headerLabel}`);
        const search = document.createElement("input");
        search.type = "search";
        search.className = "form-control form-control-sm mb-2";
        search.placeholder = "Поиск...";
        search.setAttribute("aria-label", `Поиск значений столбца «${headerLabel}»`);
        search.autocomplete = "off";

        const selectAllLabel = document.createElement("label");
        selectAllLabel.className = "excel-filter-option fw-semibold";
        const selectAll = document.createElement("input");
        selectAll.type = "checkbox";
        selectAll.className = "form-check-input";
        const selectAllText = document.createElement("span");
        selectAllText.textContent = "Выбрать все";
        selectAllLabel.append(selectAll, selectAllText);

        const valuesContainer = document.createElement("div");
        valuesContainer.className = "excel-filter-values refdata-filter-values";
        const groupName = `refdata-filter-${filterKey}`;
        const inputs = entries.map((entry, index) => {
            const label = document.createElement("label");
            label.className = "excel-filter-option refdata-filter-option";
            const input = document.createElement("input");
            input.type = "checkbox";
            input.className = "form-check-input";
            input.name = groupName;
            input.value = entry.value;
            input.dataset.optionValues = JSON.stringify(entry.values);
            input.dataset.optionLabel = entry.label || "(Пусто)";
            input.id = `${groupName}-${index}`;
            label.htmlFor = input.id;
            const text = document.createElement("span");
            text.className = "form-check-label";
            text.textContent = entry.label || "(Пусто)";
            label.append(input, text);
            valuesContainer.appendChild(label);
            return input;
        });

        const actions = document.createElement("div");
        actions.className = "d-flex excel-filter-actions mt-2";
        const apply = document.createElement("button");
        apply.type = "button";
        apply.className = "btn btn-primary btn-sm flex-grow-1";
        apply.textContent = "Применить";
        const clear = document.createElement("button");
        clear.type = "button";
        clear.className = "btn btn-outline-secondary btn-sm";
        clear.textContent = "Сбросить";
        actions.append(apply, clear);
        menu.append(search, selectAllLabel, valuesContainer, actions);
        document.body.appendChild(menu);

        const options = inputs;
        const selectedOptionSet = selectedValues === null
            ? new Set(options)
            : new Set(inputs.filter((option) => {
                let values = [];
                try {
                    values = JSON.parse(option.dataset.optionValues || "[]");
                } catch (error) {
                    values = [option.value];
                }
                return values.some((value) => selectedValues.includes(String(value)))
                    || selectedValues.includes(option.value);
            }));
        options.forEach((option) => { option.checked = selectedOptionSet.has(option); });

        const syncSelection = () => {
            const selected = new Set(inputs.filter((option) => option.checked));
            selectAll.checked = selected.size === inputs.length;
            selectAll.indeterminate = selected.size > 0 && selected.size < inputs.length;
        };
        const syncAppliedSelection = () => {
            const query = normalize(search.value);
            const selected = new Set(inputs.filter((option) =>
                option.checked && normalize(option.dataset.optionLabel).includes(query)));

            header._refdataFilterState.appliedInputs = [...selected];
            const hasActiveFilter = selected.size < options.length;
            toggle.classList.toggle("btn-primary", hasActiveFilter);
            toggle.classList.toggle("btn-outline-secondary", !hasActiveFilter);
            applyTableFilters(table);
        };
        const closeMenu = () => {
            if (!menu.classList.contains("show")) return;
            menu.classList.remove("show");
            toggle.setAttribute("aria-expanded", "false");
            const applied = header._refdataFilterState.appliedInputs;
            inputs.forEach((option) => { option.checked = applied.includes(option); });
            search.value = "";
            search.dispatchEvent(new Event("input", {bubbles: true}));
            syncSelection();
        };
        const positionMenu = () => {
            const bounds = toggle.getBoundingClientRect();
            const margin = 8;
            const width = Math.min(288, window.innerWidth - margin * 2);
            const left = Math.max(margin, Math.min(bounds.right - width, window.innerWidth - width - margin));
            const top = bounds.bottom + 4;
            const maxTop = Math.max(margin, window.innerHeight - (menu.offsetHeight || 384) - margin);
            menu.style.position = "fixed";
            menu.style.left = `${left}px`;
            menu.style.top = `${Math.max(margin, Math.min(top, maxTop))}px`;
            menu.style.width = `${width}px`;
            menu.style.zIndex = "1080";
        };
        const filterOptionsBySearch = () => {
            const query = normalize(search.value);
            inputs.forEach((option) => {
                option.closest("label").hidden = query !== ""
                    && !normalize(option.closest("label")?.textContent).includes(query);
            });
        };

        header._refdataFilterState = {inputs, appliedInputs: [...selectedOptionSet], filterKey, entries, closeMenu};
        syncSelection();
        syncAppliedSelection();
        toggle.addEventListener("click", (event) => {
            event.preventDefault();
            event.stopPropagation();
            if (menu.classList.contains("show")) {
                closeMenu();
                return;
            }
            document.querySelectorAll("th").forEach((otherHeader) => {
                otherHeader._refdataFilterState?.closeMenu();
            });
            menu.classList.add("show");
            toggle.setAttribute("aria-expanded", "true");
            positionMenu();
            search.focus();
        });
        menu.addEventListener("click", (event) => event.stopPropagation());
        document.addEventListener("click", (event) => {
            if (!wrapper.contains(event.target) && !menu.contains(event.target)) closeMenu();
        });
        document.addEventListener("keydown", (event) => {
            if (event.key === "Escape") closeMenu();
        }, true);
        window.addEventListener("resize", () => { if (menu.classList.contains("show")) positionMenu(); });
        window.addEventListener("scroll", () => { if (menu.classList.contains("show")) positionMenu(); }, true);
        search.addEventListener("input", filterOptionsBySearch);
        inputs.forEach((option) => option.addEventListener("change", syncSelection));
        selectAll.addEventListener("change", () => {
            inputs.forEach((option) => { option.checked = selectAll.checked; });
            syncSelection();
        });
        apply.addEventListener("click", () => {
            syncAppliedSelection();
            closeMenu();
            const selected = header._refdataFilterState.appliedInputs;
            const params = readParams();
            params.delete(filterKey);
            if (selected.length < inputs.length) {
                const selectedValues = selected.flatMap((option) => {
                    try {
                        return JSON.parse(option.dataset.optionValues || "[]").map(String);
                    } catch (error) {
                        return [option.value];
                    }
                });
                if (filterKey.startsWith("column_")) {
                    (selectedValues.length ? selectedValues : ["__equipment_group_no_match__"]).forEach((value) => params.append(filterKey, value));
                } else {
                    params.set(filterKey, JSON.stringify(selectedValues));
                }
            }
            legacyKeys.forEach((key) => params.delete(key));
            params.set("page", "1");
            window.location.assign(`${window.location.pathname}?${params.toString()}`);
        });
        clear.addEventListener("click", () => {
            inputs.forEach((option) => { option.checked = true; });
            search.value = "";
            search.dispatchEvent(new Event("input", {bubbles: true}));
            syncSelection();
            syncAppliedSelection();
            closeMenu();
            const params = readParams();
            params.delete(filterKey);
            if (filterKey.startsWith("column_")) {
                const legacyKey = legacyKeys[Number(filterKey.slice("column_".length))];
                if (legacyKey) params.delete(legacyKey);
            }
            params.set("page", "1");
            window.location.assign(`${window.location.pathname}?${params.toString()}`);
        });
    };

    const initialize = () => {
        document.querySelectorAll("table").forEach((table) => {
            const headerRow = table.tHead?.rows[0];
            if (!headerRow) return;
            const headers = [...headerRow.cells];
            const annotatedHeaders = headers.filter((header) => header.dataset.refdataFilterKey);
            if (annotatedHeaders.length) {
                annotatedHeaders.forEach((header) => {
                    let sourceOptions = [];
                    try {
                        sourceOptions = JSON.parse(header.dataset.refdataFilterOptions || "[]");
                    } catch (error) {
                        sourceOptions = [];
                    }
                    attachFilter(table, header, toOptionEntries(sourceOptions, header.textContent), header.dataset.refdataFilterKey);
                });
            }
            if (!fullOptions) return;
            const numberHeaderIndex = headers.findIndex((header) => {
                const label = normalize(header.textContent.replace(/[▲▼]/g, ""));
                return normalize(label) === "№";
            });
            Object.entries(fullOptions).forEach(([columnIndex, serverFilter]) => {
                const filterHeaderIndex = Number(columnIndex);
                const headerIndex = numberHeaderIndex >= 0 ? filterHeaderIndex : filterHeaderIndex - 1;
                const header = headers[headerIndex];
                if (!header || header.dataset.refdataFilterKey) return;
                const options = fullOptions?.[columnIndex]?.options || serverFilter?.options;
                if (!Array.isArray(options)) return;
                const filterKey = serverFilter.filterKey || `refdata_column_${columnIndex}`;
                const params = readParams();
                if (params.has(serverFilter.filterKey)) header.dataset.refdataFilterActive = "true";
                header.dataset.refdataFilterKey = filterKey;
                const entries = toOptionEntries(options, header.textContent);
                attachFilter(table, header, entries, filterKey);
            });
        });

        document.querySelectorAll("[data-refdata-clear-all-filters]").forEach((button) => {
            button.addEventListener("click", () => {
                const params = readParams();
                [...params.keys()].forEach((key) => {
                    if (/^(column_|refdata_column_)\d+$/.test(key) || legacyKeys.includes(key)) params.delete(key);
                });
                params.set("page", "1");
                window.location.assign(`${window.location.pathname}?${params.toString()}`);
            });
        });
    };

    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", initialize, {once: true});
    else initialize();
})();
