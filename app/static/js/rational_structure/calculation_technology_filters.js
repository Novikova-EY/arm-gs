(() => {
    "use strict";

    const TABLE_SELECTOR = ".rs-calculation-technologies-table";
    const FILTER_HEADER_SELECTOR = "th[data-technology-filter-column]";
    const FILTERED_ROWS_MESSAGE = "Нет строк по выбранным фильтрам";
    const EMPTY_OPTION_LABEL = "(пусто)";

    const normalize = (value) => String(value ?? "")
        .normalize("NFKC")
        .replace(/\s+/g, " ")
        .trim()
        .toLocaleLowerCase("ru-RU");

    function headerLabel(header) {
        const copy = header.cloneNode(true);
        copy.querySelectorAll("button, .rs-technology-column-filter").forEach((element) => element.remove());
        return copy.textContent.replace(/\s+/g, " ").trim();
    }

    function cellValue(cell) {
        const input = cell.querySelector("input, select, textarea");
        if (input) return String(input.value ?? "").trim();

        const copy = cell.cloneNode(true);
        copy.querySelectorAll("button, .dropdown, .rs-technology-column-filter").forEach((element) => element.remove());
        const value = copy.textContent.replace(/\s+/g, " ").trim();
        return value === "–" ? "" : value;
    }

    function rowsForFiltering(table, columnCount) {
        return [...table.tBodies].flatMap((body) => [...body.rows])
            .filter((row) => row.cells.length === columnCount);
    }

    function buildOptionList(state, values) {
        state.optionsContainer.replaceChildren();
        state.inputs = [];
        state.values = values;

        const sortedValues = [...values].sort((left, right) =>
            left.localeCompare(right, "ru", {numeric: true, sensitivity: "base"}),
        );
        sortedValues.forEach((value, index) => {
            const label = document.createElement("label");
            label.className = "excel-filter-option";
            const checkbox = document.createElement("input");
            checkbox.type = "checkbox";
            checkbox.className = "form-check-input";
            checkbox.name = `${state.id}-values`;
            checkbox.checked = state.selectedValues.has(value);
            checkbox.value = value;
            checkbox.id = `${state.id}-option-${index}`;

            const text = document.createElement("span");
            text.className = "form-check-label";
            text.textContent = value || EMPTY_OPTION_LABEL;
            label.htmlFor = checkbox.id;
            label.append(checkbox, text);
            state.optionsContainer.appendChild(label);
            state.inputs.push(checkbox);
            checkbox.addEventListener("change", () => {
                if (checkbox.checked) state.draftValues.add(value);
                else state.draftValues.delete(value);
                syncFilter(state);
            });
        });
    }

    function applyFilters(table, rows, filters, columnCount) {
        let visibleRows = 0;
        rows.forEach((row) => {
            const matches = [...filters.values()].every((filter) => {
                if (filter.selectedValues.size === filter.values.size) return true;
                const cell = row.cells[filter.columnIndex];
                return cell && filter.selectedValues.has(cellValue(cell));
            });
            row.hidden = !matches;
            if (matches) visibleRows += 1;
        });

        let emptyRow = table.tBodies[0]?.querySelector(".rs-technology-filter-empty");
        if (!emptyRow && rows.length) {
            emptyRow = document.createElement("tr");
            emptyRow.className = "rs-technology-filter-empty";
            const cell = document.createElement("td");
            cell.colSpan = columnCount;
            cell.className = "text-center text-muted";
            cell.textContent = FILTERED_ROWS_MESSAGE;
            emptyRow.appendChild(cell);
            table.tBodies[0].appendChild(emptyRow);
        }
        if (emptyRow) emptyRow.hidden = visibleRows > 0;
    }

    function syncFilter(state) {
        const selectedCount = state.draftValues.size;
        const allSelected = selectedCount === state.values.size;
        state.selectAll.checked = allSelected;
        state.selectAll.indeterminate = selectedCount > 0 && !allSelected;
        const active = state.selectedValues.size < state.values.size;
        state.toggle.classList.toggle("btn-primary", active);
        state.toggle.classList.toggle("btn-outline-secondary", !active);
    }

    function positionMenu(state) {
        const bounds = state.toggle.getBoundingClientRect();
        const margin = 8;
        const width = Math.min(288, window.innerWidth - margin * 2);
        const left = Math.max(margin, Math.min(bounds.right - width, window.innerWidth - width - margin));
        const top = bounds.bottom + 4;
        const maxTop = Math.max(margin, window.innerHeight - state.menu.offsetHeight - margin);
        state.menu.style.left = `${left}px`;
        state.menu.style.top = `${Math.max(margin, Math.min(top, maxTop))}px`;
        state.menu.style.width = `${width}px`;
    }

    function closeMenu(state) {
        if (!state.menu.classList.contains("show")) return;
        state.menu.classList.remove("show");
        state.toggle.setAttribute("aria-expanded", "false");
        state.draftValues = new Set(state.selectedValues);
        state.inputs.forEach((input) => { input.checked = state.selectedValues.has(input.value); });
        state.search.value = "";
        state.search.dispatchEvent(new Event("input", {bubbles: true}));
        syncFilter(state);
    }

    function commitFilter(state) {
        state.selectedValues = new Set(state.draftValues);
        syncFilter(state);
        applyFilters(state.table, state.rows, state.filters, state.columnCount);
        closeMenu(state);
    }

    function createFilter(table, header, rows, filters, columnCount, filterNumber) {
        const columnIndex = Number(header.dataset.technologyFilterColumn);
        if (!Number.isInteger(columnIndex) || columnIndex < 0 || columnIndex >= columnCount) return;

        const values = new Set(rows.map((row) => cellValue(row.cells[columnIndex])));
        const label = headerLabel(header) || `Столбец ${columnIndex + 1}`;
        const id = `technology-filter-${filterNumber}`;
        const toggle = document.createElement("button");
        toggle.type = "button";
        toggle.className = "btn btn-sm btn-outline-secondary rs-technology-column-filter";
        toggle.innerHTML = '<i class="bi bi-funnel" aria-hidden="true"></i>';
        toggle.title = `Фильтр: ${label}`;
        toggle.setAttribute("aria-label", `Фильтр по столбцу «${label}»`);
        toggle.setAttribute("aria-haspopup", "dialog");
        toggle.setAttribute("aria-expanded", "false");
        toggle.setAttribute("aria-controls", `${id}-menu`);

        const wrapper = document.createElement("span");
        wrapper.className = "rs-technology-column-filter-wrapper";
        wrapper.appendChild(toggle);
        header.classList.add("rs-technology-filterable-header");
        header.appendChild(wrapper);

        const menu = document.createElement("div");
        menu.id = `${id}-menu`;
        menu.className = "dropdown-menu p-2 excel-filter-menu rs-technology-filter-menu";
        menu.setAttribute("role", "dialog");
        menu.setAttribute("aria-label", `Фильтр по столбцу «${label}»`);

        const search = document.createElement("input");
        search.type = "search";
        search.className = "form-control form-control-sm mb-2 excel-filter-search";
        search.placeholder = "Поиск...";
        search.setAttribute("aria-label", `Поиск значений столбца «${label}»`);
        search.autocomplete = "off";

        const selectAllLabel = document.createElement("label");
        selectAllLabel.className = "excel-filter-option fw-semibold rs-technology-filter-select-all";
        const selectAll = document.createElement("input");
        selectAll.type = "checkbox";
        selectAll.className = "form-check-input";
        selectAll.checked = true;
        selectAll.dataset.selectAll = "true";
        selectAll.setAttribute("aria-label", "Выбрать все значения");
        const selectAllText = document.createElement("span");
        selectAllText.textContent = "Выбрать все";
        selectAllLabel.append(selectAll, selectAllText);

        const optionsContainer = document.createElement("div");
        optionsContainer.className = "excel-filter-values rs-technology-filter-values";
        const actions = document.createElement("div");
        actions.className = "d-flex excel-filter-actions mt-2";
        const apply = document.createElement("button");
        apply.type = "button";
        apply.className = "btn btn-primary btn-sm flex-grow-1";
        apply.textContent = "Применить";
        const reset = document.createElement("button");
        reset.type = "button";
        reset.className = "btn btn-outline-secondary btn-sm";
        reset.textContent = "Сбросить";
        actions.append(apply, reset);
        menu.append(search, selectAllLabel, optionsContainer, actions);
        document.body.appendChild(menu);

        const state = {
            id,
            table,
            rows,
            filters,
            columnCount,
            columnIndex,
            values,
            selectedValues: new Set(values),
            draftValues: new Set(values),
            optionsContainer,
            inputs: [],
            selectAll,
            toggle,
            menu,
            search,
        };
        filters.set(columnIndex, state);
        buildOptionList(state, values);
        syncFilter(state);

        toggle.addEventListener("click", (event) => {
            event.preventDefault();
            event.stopPropagation();
            const opening = !menu.classList.contains("show");
            filters.forEach((filter) => {
                if (filter.menu.classList.contains("show")) closeMenu(filter);
            });
            if (!opening) return;
            menu.classList.add("show");
            toggle.setAttribute("aria-expanded", "true");
            positionMenu(state);
            search.focus();
        });

        menu.addEventListener("click", (event) => event.stopPropagation());
        search.addEventListener("input", () => {
            const query = normalize(search.value);
            optionsContainer.querySelectorAll(".excel-filter-option").forEach((option) => {
                option.hidden = query !== "" && !normalize(option.textContent).includes(query);
            });
        });
        search.addEventListener("keydown", (event) => event.stopPropagation());
        selectAll.addEventListener("change", () => {
            state.draftValues = selectAll.checked ? new Set(state.values) : new Set();
            state.inputs.forEach((input) => { input.checked = selectAll.checked; });
            syncFilter(state);
        });
        apply.addEventListener("click", () => {
            const query = normalize(search.value);
            state.draftValues = new Set(state.inputs
                .filter((input) => input.checked && normalize(input.value || EMPTY_OPTION_LABEL).includes(query))
                .map((input) => input.value));
            commitFilter(state);
        });
        reset.addEventListener("click", () => {
            state.draftValues = new Set(state.values);
            commitFilter(state);
        });

        document.addEventListener("click", (event) => {
            if (!wrapper.contains(event.target) && !menu.contains(event.target)) closeMenu(state);
        });
        document.addEventListener("keydown", (event) => {
            if (event.key === "Escape") closeMenu(state);
        }, true);
        window.addEventListener("resize", () => {
            if (menu.classList.contains("show")) positionMenu(state);
        });
        window.addEventListener("scroll", () => {
            if (menu.classList.contains("show")) positionMenu(state);
        }, true);
    }

    function initialize(table) {
        const headerCells = [...table.querySelectorAll(FILTER_HEADER_SELECTOR)];
        if (!headerCells.length) return;
        const columnCount = Math.max(...headerCells.map((header) => Number(header.dataset.technologyFilterColumn))) + 1;
        const rows = rowsForFiltering(table, columnCount);
        const filters = new Map();
        headerCells.forEach((header, index) => createFilter(table, header, rows, filters, columnCount, index));
        applyFilters(table, rows, filters, columnCount);
    }

    document.querySelectorAll(TABLE_SELECTOR).forEach(initialize);
})();
