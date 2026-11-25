(() => {
    "use strict";

    const root = document.getElementById("lcoe-parameters-root");
    const table = root?.querySelector("#lcoe-calculation-parameters-table");
    if (!root || !table) return;

    const status = document.getElementById("lcoe-parameters-status");
    const tableScroller = root.querySelector(".lcoe-parameters-scroll");
    const fixedScroller = root.querySelector(".lcoe-parameters-scrollbar");
    const fixedScrollerSpacer = fixedScroller?.querySelector(".lcoe-parameters-scrollbar-spacer");
    const dataRows = Array.from(table.querySelectorAll("tbody tr[data-source-row]"));
    const sections = Array.from(table.querySelectorAll("tbody tr.lcoe-parameter-section"));
    const columnHeaders = Array.from(table.querySelectorAll("thead .lcoe-parameter-value-heading"));
    const filterButtons = Array.from(table.querySelectorAll("[data-filter-button]"));
    const filtersByKind = {};
    let closeActiveMenu = null;

    const normalize = value => String(value ?? "")
        .normalize("NFKC")
        .replace(/\s+/g, " ")
        .trim()
        .toLocaleLowerCase("ru-RU");

    if (tableScroller && fixedScroller && fixedScrollerSpacer) {
        const updateFixedScroller = () => {
            const bounds = tableScroller.getBoundingClientRect();
            const contentWidth = table.scrollWidth;
            const viewportWidth = tableScroller.clientWidth;
            fixedScroller.style.left = `${bounds.left}px`;
            fixedScroller.style.width = `${viewportWidth}px`;
            fixedScrollerSpacer.style.width = `${contentWidth}px`;
            fixedScroller.hidden = contentWidth <= viewportWidth;
            if (!fixedScroller.hidden) fixedScroller.scrollLeft = tableScroller.scrollLeft;
        };

        tableScroller.addEventListener("scroll", () => {
            if (fixedScroller.scrollLeft !== tableScroller.scrollLeft) {
                fixedScroller.scrollLeft = tableScroller.scrollLeft;
            }
        }, {passive: true});
        fixedScroller.addEventListener("scroll", () => {
            if (tableScroller.scrollLeft !== fixedScroller.scrollLeft) {
                tableScroller.scrollLeft = fixedScroller.scrollLeft;
            }
        }, {passive: true});

        const resizeObserver = new ResizeObserver(updateFixedScroller);
        resizeObserver.observe(table);
        resizeObserver.observe(tableScroller);
        window.addEventListener("resize", updateFixedScroller);
        updateFixedScroller();
    }

    for (const row of dataRows) {
        row.dataset.groupCollapsed = String(row.hidden);
    }

    function updateDerivedModernizationValues() {
        for (const field of table.querySelectorAll("[data-derived-from-row]")) {
            const columnCell = field.closest("td[data-column-index]");
            const sourceRow = table.querySelector(`tr[data-source-row="${field.dataset.derivedFromRow}"]`);
            const sourceCell = sourceRow?.querySelector(`td[data-column-index="${columnCell?.dataset.columnIndex}"]`);
            const sourceField = sourceCell?.querySelector(".lcoe-parameter-input");
            const sourceText = sourceField && sourceField.value !== sourceField.dataset.initial
                ? sourceField.value
                : (sourceField?.dataset.rawValue ?? sourceField?.value ?? "");
            const sourceValue = Number(String(sourceText).trim().replace(/\s/g, "").replace(",", "."));
            field.value = sourceText.trim() && Number.isFinite(sourceValue)
                ? String(Math.round(sourceValue * 0.6))
                : "";
        }
    }

    function applyFilters() {
        const rowFilter = filtersByKind.rows;
        if (rowFilter) {
            const rowFilterActive = rowFilter.selected.size !== rowFilter.options.length;
            const selectedRows = new Set(
                rowFilter.options
                    .filter(option => rowFilter.selected.has(option.value))
                    .flatMap(option => option.rowKeys),
            );
            for (const row of dataRows) {
                const visible = selectedRows.has(row.dataset.sourceRow);
                const collapsed = row.dataset.groupCollapsed === "true" && !rowFilterActive;
                row.hidden = !visible || collapsed;
            }

            for (const section of sections) {
                let hasVisibleRow = false;
                for (let row = section.nextElementSibling; row && !row.classList.contains("lcoe-parameter-section"); row = row.nextElementSibling) {
                    if (!row.hidden) {
                        hasVisibleRow = true;
                        break;
                    }
                }
                section.hidden = !hasVisibleRow;
            }

            for (const toggle of table.querySelectorAll(".lcoe-parameter-group-toggle")) {
                const groupRows = dataRows.filter(row => row.dataset.collapseGroup === toggle.dataset.groupId);
                const expanded = rowFilterActive
                    ? groupRows.some(row => !row.hidden)
                    : groupRows.some(row => row.dataset.groupCollapsed !== "true");
                toggle.disabled = rowFilterActive;
                toggle.setAttribute("aria-expanded", String(expanded));
                toggle.textContent = expanded ? "−" : "+";
                toggle.setAttribute(
                    "aria-label",
                    `${expanded ? "Свернуть" : "Раскрыть"} строки: ${toggle.dataset.groupLabel}`
                );
            }
        }

        const columnFilter = filtersByKind.columns;
        if (columnFilter) {
            for (const header of columnHeaders) {
                const visible = columnFilter.selected.has(header.dataset.columnIndex);
                const columnIndex = header.dataset.columnIndex;
                header.hidden = !visible;
                table.querySelectorAll(`[data-column-index="${columnIndex}"]`).forEach(cell => {
                    cell.hidden = !visible;
                });
            }
            const visibleColumnCount = columnFilter.selected.size;
            sections.forEach(section => {
                const heading = section.querySelector("th");
                if (heading) heading.colSpan = 2 + visibleColumnCount;
            });
        }
    }

    function rowFilterOptions() {
        const uniqueRows = new Map();
        dataRows.forEach(row => {
            const indicator = row.querySelector(".lcoe-parameter-indicator-cell")?.textContent.trim() || "";
            const unit = row.querySelector(".lcoe-parameter-unit-cell")?.textContent.trim() || "";
            const value = normalize(`${indicator} ${unit}`);
            if (!uniqueRows.has(value)) {
                uniqueRows.set(value, {
                    value,
                    label: unit ? `${indicator} (${unit})` : indicator,
                    searchText: `${indicator} ${unit}`,
                    rowKeys: [],
                });
            }
            uniqueRows.get(value).rowKeys.push(row.dataset.sourceRow);
        });
        return Array.from(uniqueRows.values());
    }

    function columnFilterOptions() {
        return columnHeaders.map(header => ({
            value: header.dataset.columnIndex,
            label: header.textContent.replace(/\s+/g, " ").trim(),
            searchText: `${header.dataset.filterText || ""} ${header.textContent}`,
        }));
    }

    function createFilterMenu(kind, label, options, button) {
        const menu = document.createElement("div");
        menu.className = "lcoe-parameter-filter-menu border rounded bg-body shadow p-3";
        menu.hidden = true;
        menu.setAttribute("role", "dialog");
        menu.setAttribute("aria-label", label);
        menu.id = `lcoe-parameter-${kind}-filter-menu`;
        button.setAttribute("aria-controls", menu.id);

        const title = document.createElement("div");
        title.className = "fw-bold mb-2";
        title.textContent = label;
        menu.appendChild(title);

        const search = document.createElement("input");
        search.type = "search";
        search.className = "form-control form-control-sm mb-2";
        search.placeholder = "Поиск...";
        search.setAttribute("aria-label", `Поиск: ${label.toLocaleLowerCase("ru-RU")}`);
        menu.appendChild(search);

        const selectAllLabel = document.createElement("label");
        selectAllLabel.className = "d-flex align-items-center gap-2 mb-2";
        const selectAll = document.createElement("input");
        selectAll.type = "checkbox";
        selectAll.checked = true;
        selectAllLabel.append(selectAll, document.createTextNode("Выбрать все"));
        menu.appendChild(selectAllLabel);

        const list = document.createElement("div");
        list.className = "lcoe-parameter-filter-values d-flex flex-column gap-2 mb-3";
        const entries = options.map(option => {
            const optionLabel = document.createElement("label");
            optionLabel.className = "d-flex align-items-center gap-2";
            const checkbox = document.createElement("input");
            checkbox.type = "checkbox";
            checkbox.value = option.value;
            checkbox.checked = true;
            optionLabel.append(checkbox, document.createTextNode(option.label || "(Пустые)"));
            list.appendChild(optionLabel);
            return {
                ...option,
                labelElement: optionLabel,
                checkbox,
                searchValue: normalize(`${option.label} ${option.searchText}`),
            };
        });
        menu.appendChild(list);

        const noResults = document.createElement("div");
        noResults.className = "text-muted small";
        noResults.setAttribute("role", "status");
        noResults.textContent = "Ничего не найдено";
        noResults.hidden = true;
        menu.appendChild(noResults);

        const actions = document.createElement("div");
        actions.className = "d-flex justify-content-between gap-2";
        const reset = document.createElement("button");
        reset.type = "button";
        reset.className = "btn btn-sm btn-outline-secondary";
        reset.textContent = "Сбросить";
        const apply = document.createElement("button");
        apply.type = "button";
        apply.className = "btn btn-sm btn-primary";
        apply.textContent = "Применить";
        actions.append(reset, apply);
        menu.appendChild(actions);
        document.body.appendChild(menu);

        const filter = {
            options: entries,
            selected: new Set(entries.map(option => option.value)),
            button,
            menu,
            search,
            selectAll,
        };
        filtersByKind[kind] = filter;

        function visibleOptions() {
            return entries.filter(option => !option.labelElement.hidden);
        }

        function updateSelectAll() {
            const visible = visibleOptions();
            const checkedCount = visible.filter(option => option.checkbox.checked).length;
            selectAll.checked = visible.length > 0 && checkedCount === visible.length;
            selectAll.indeterminate = checkedCount > 0 && checkedCount < visible.length;
            selectAll.disabled = visible.length === 0;
            noResults.hidden = visible.length !== 0;
        }

        function close(restoreFocus = false) {
            menu.hidden = true;
            button.setAttribute("aria-expanded", "false");
            if (closeActiveMenu === close) closeActiveMenu = null;
            if (restoreFocus) button.focus({preventScroll: true});
        }

        function placeMenu() {
            const rect = button.getBoundingClientRect();
            menu.style.left = `${Math.max(8, Math.min(rect.left, window.innerWidth - menu.offsetWidth - 8))}px`;
            menu.style.top = `${Math.max(8, Math.min(rect.bottom + 4, window.innerHeight - menu.offsetHeight - 8))}px`;
        }

        function refreshButton() {
            const active = filter.selected.size !== entries.length;
            button.classList.toggle("btn-outline-primary", active);
            button.classList.toggle("btn-outline-secondary", !active);
            button.querySelector("i").className = active ? "bi bi-funnel-fill" : "bi bi-funnel";
            button.querySelector("span").textContent = active
                ? `Выбрано: ${filter.selected.size}`
                : (kind === "rows" ? "Все строки" : "Все столбцы");
        }

        function commitSelection() {
            filter.selected = new Set(entries.filter(option => option.checkbox.checked).map(option => option.value));
            refreshButton();
            applyFilters();
            close(true);
        }

        button.hidden = false;
        button.addEventListener("click", () => {
            if (!menu.hidden) {
                close();
                return;
            }
            if (closeActiveMenu) closeActiveMenu();
            search.value = "";
            entries.forEach(option => {
                option.checkbox.checked = filter.selected.has(option.value);
                option.labelElement.hidden = false;
            });
            updateSelectAll();
            menu.hidden = false;
            closeActiveMenu = close;
            button.setAttribute("aria-expanded", "true");
            placeMenu();
            search.focus({preventScroll: true});
        });
        search.addEventListener("input", () => {
            const query = normalize(search.value);
            entries.forEach(option => {
                option.labelElement.hidden = !option.searchValue.includes(query);
            });
            updateSelectAll();
            placeMenu();
        });
        search.addEventListener("keydown", event => event.stopPropagation());
        selectAll.addEventListener("change", () => {
            visibleOptions().forEach(option => { option.checkbox.checked = selectAll.checked; });
            updateSelectAll();
        });
        entries.forEach(option => option.checkbox.addEventListener("change", updateSelectAll));
        apply.addEventListener("click", commitSelection);
        reset.addEventListener("click", () => {
            filter.selected = new Set(entries.map(option => option.value));
            refreshButton();
            applyFilters();
            close(true);
        });
        menu.addEventListener("keydown", event => {
            if (event.key === "Escape") {
                event.preventDefault();
                close(true);
            }
        });
        document.addEventListener("click", event => {
            if (!menu.hidden && !menu.contains(event.target) && !button.contains(event.target)) close();
        });
        document.addEventListener("focusin", event => {
            if (!menu.hidden && !menu.contains(event.target) && !button.contains(event.target)) close();
        });
        window.addEventListener("resize", () => close());
        window.addEventListener("scroll", event => {
            if (!menu.hidden && !menu.contains(event.target)) placeMenu();
        }, true);

        return refreshButton;
    }

    const refreshButtons = [];
    filterButtons.forEach(button => {
        const kind = button.dataset.filterButton;
        const isRows = kind === "rows";
        const options = isRows ? rowFilterOptions() : columnFilterOptions();
        refreshButtons.push(createFilterMenu(
            kind,
            isRows ? "Фильтр по строкам" : "Фильтр по столбцам",
            options,
            button,
        ));
    });
    refreshButtons.forEach(refreshButton => refreshButton());
    applyFilters();

    table.addEventListener("click", event => {
        const toggle = event.target.closest(".lcoe-parameter-group-toggle");
        if (!toggle || !table.contains(toggle)) return;

        const expanded = toggle.getAttribute("aria-expanded") !== "true";
        const groupId = toggle.dataset.groupId;
        for (const row of dataRows) {
            if (row.dataset.collapseGroup === groupId) {
                row.dataset.groupCollapsed = String(!expanded);
            }
        }
        applyFilters();
        toggle.setAttribute("aria-expanded", String(expanded));
        toggle.textContent = expanded ? "−" : "+";
        toggle.setAttribute(
            "aria-label",
            `${expanded ? "Свернуть" : "Раскрыть"} строки: ${toggle.dataset.groupLabel}`
        );
    });

    async function saveCell(field) {
        const original = field.dataset.initial ?? "";
        if (field.value === original) return;

        field.setAttribute("aria-busy", "true");
        field.classList.remove("is-save-success", "is-save-error");
        if (status) status.textContent = "Сохранение изменения…";

        try {
            const response = await fetch(root.dataset.saveUrl, {
                method: "POST",
                credentials: "same-origin",
                headers: {
                    "Content-Type": "application/json",
                    "X-CSRFToken": root.dataset.csrfToken || "",
                    "X-Requested-With": "XMLHttpRequest",
                },
                body: JSON.stringify({
                    source_row: field.dataset.sourceRow,
                    source_column: field.dataset.sourceColumn,
                    source_columns: field.dataset.sourceColumns?.split(",").filter(Boolean),
                    energy_zone_id: field.dataset.energyZoneId || null,
                    power_range: field.dataset.powerRange || null,
                    value: field.value,
                }),
            });
            const result = await response.json().catch(() => null);
            if (!response.ok || !result || !result.ok) {
                throw new Error(result?.error || "Не удалось сохранить значение.");
            }

            const displayValue = result.display_value ?? result.value;
            field.value = displayValue;
            field.dataset.initial = displayValue;
            field.dataset.rawValue = result.value ?? displayValue;
            if (field.dataset.sourceRow === "1023" || field.dataset.sourceRow === "2049") {
                updateDerivedModernizationValues();
            }
            field.classList.add("is-save-success");
            if (status) status.textContent = "Изменение сохранено.";
        } catch (error) {
            field.classList.add("is-save-error");
            if (status) status.textContent = error.message || "Не удалось сохранить значение.";
        } finally {
            field.removeAttribute("aria-busy");
        }
    }

    table.addEventListener("input", event => {
        if (!event.target.matches(".lcoe-parameter-input")) return;
        if (event.target.dataset.sourceRow === "1023" || event.target.dataset.sourceRow === "2049") {
            event.target.dataset.rawValue = event.target.value;
            updateDerivedModernizationValues();
        }
        event.target.classList.remove("is-save-success", "is-save-error");
        if (status) status.textContent = "Изменение ожидает сохранения.";
    });

    table.addEventListener("focusout", event => {
        const field = event.target.closest(".lcoe-parameter-input");
        if (field) saveCell(field);
    });

    table.addEventListener("keydown", event => {
        const field = event.target.closest(".lcoe-parameter-input");
        if (!field || event.key !== "Enter" || event.isComposing) return;
        event.preventDefault();
        field.blur();
    });
})();
