(() => {
    const menuSelector = ".dropdown-menu, .numb1120-filter-menu, .norm-zv-filter-menu, .ot-territory-filter-menu";
    const groupsByInput = new WeakMap();
    const menuState = new WeakMap();
    const boundSearch = new WeakSet();
    let syncingCheckboxes = false;

    const normalize = (value) => String(value ?? "")
        .normalize("NFKC")
        .replace(/\s+/g, " ")
        .trim()
        .toLocaleLowerCase("ru-RU");

    const checkboxRow = (input, menu) => {
        const row = input.closest("li")
            || input.closest("label")
            || input.closest(".dropdown-item")
            || input.parentElement;
        return row && menu.contains(row) ? row : null;
    };

    const rowLabel = (row) => {
        const copy = row.cloneNode(true);
        copy.querySelectorAll("input, button, svg, i, .visually-hidden").forEach((element) => element.remove());
        return copy.textContent.replace(/\s+/g, " ").trim();
    };

    const isControlCheckbox = (input, label) => {
        const key = normalize(label);
        return input.hasAttribute("data-select-all")
            || input.hasAttribute("data-filter-all")
            || input.hasAttribute("data-territory-all")
            || input.hasAttribute("data-fuel-all")
            || key === "выбрать все"
            || key.startsWith("выбрать все ")
            || key === "select all";
    };

    const optionGroupKey = (input, label) => {
        const field = input.name
            || input.dataset.columnFilter
            || input.dataset.filterName
            || input.dataset.filterClear
            || "";
        return `${field}\u0000${normalize(label)}`;
    };

    function ensureSearch(menu) {
        let search = menu.querySelector(".excel-filter-search, input[type='search'], input[placeholder^='Поиск'], .numb1120-filter-menu input[type='text']");
        let container = search?.closest(".excel-filter-search-container") || null;
        if (!container && search?.parentElement?.parentElement === menu) container = search.parentElement;
        if (!container && search?.parentElement === menu) container = search;
        if (!search) {
            container = document.createElement(menu.matches("ul, ol") ? "li" : "div");
            container.className = "excel-filter-search-container";
            search = document.createElement("input");
            search.type = "search";
            search.className = "form-control form-control-sm excel-filter-search";
            search.placeholder = "Поиск...";
            search.setAttribute("aria-label", "Поиск значений фильтра");
            search.setAttribute("autocomplete", "off");
            container.appendChild(search);
            const firstChild = menu.firstElementChild;
            const insertBefore = firstChild?.matches(".fw-bold, .fw-semibold, .norm-zv-filter-hint")
                ? firstChild.nextSibling
                : firstChild;
            menu.insertBefore(container, insertBefore);
        }
        search.setAttribute("aria-label", search.getAttribute("aria-label") || "Поиск значений фильтра");
        return {search, container};
    }

    function ensureNoResults(menu, searchContainer) {
        let message = menu.querySelector(".excel-filter-no-results");
        if (!message) {
            message = document.createElement(menu.matches("ul, ol") ? "li" : "div");
            message.className = "excel-filter-no-results text-muted small";
            message.textContent = "Ничего не найдено";
            message.setAttribute("role", "status");
            message.setAttribute("aria-live", "polite");
            message.hidden = true;
            if (searchContainer?.parentElement === menu) {
                searchContainer.insertAdjacentElement("afterend", message);
            } else {
                menu.insertBefore(message, menu.firstChild);
            }
        }
        return message;
    }

    function sortOptionRows(entries) {
        const rowsByParent = new Map();
        entries.forEach((entry) => {
            const parent = entry.row.parentElement;
            if (!parent) return;
            if (!rowsByParent.has(parent)) rowsByParent.set(parent, new Map());
            rowsByParent.get(parent).set(entry.row, entry);
        });

        rowsByParent.forEach((rows, parent) => {
            const children = [...parent.children];
            let cursor = 0;
            while (cursor < children.length) {
                if (!rows.has(children[cursor])) {
                    cursor += 1;
                    continue;
                }
                const run = [];
                let end = cursor;
                while (end < children.length && rows.has(children[end])) {
                    // Hidden duplicates must move with the other options, or each
                    // observer pass promotes a different duplicate and sorts again.
                    run.push(rows.get(children[end]));
                    end += 1;
                }
                if (run.length > 1) {
                    const sorted = [...run].sort((left, right) =>
                        left.label.localeCompare(right.label, "ru", {numeric: true, sensitivity: "base"}),
                    );
                    const changed = sorted.some((entry, index) => entry.row !== run[index].row);
                    if (changed) {
                        const anchor = children[end] || null;
                        sorted.forEach((entry) => parent.insertBefore(entry.row, anchor));
                    }
                }
                cursor = end;
            }
        });
    }

    function applySearch(menu) {
        const state = menuState.get(menu);
        if (!state) return;
        const query = normalize(state.search.value);
        let matches = 0;
        state.groups.forEach((group) => {
            const visible = query === "" || group.labelKey.includes(query);
            group.entries.forEach((entry) => {
                entry.row.classList.toggle("excel-filter-search-hidden", !visible);
            });
            if (visible) matches += 1;
        });
        state.noResults.hidden = query === "" || matches > 0;
    }

    function enhanceMenu(menu) {
        const inputs = [...menu.querySelectorAll("input[type='checkbox']")];
        const groups = new Map();
        inputs.forEach((input) => {
            const row = checkboxRow(input, menu);
            if (!row) return;
            const label = rowLabel(row);
            if (!label || isControlCheckbox(input, label)) return;
            row.classList.remove("excel-filter-option-duplicate", "excel-filter-search-hidden");
            const key = optionGroupKey(input, label);
            if (!groups.has(key)) groups.set(key, {label, labelKey: normalize(label), entries: []});
            groups.get(key).entries.push({input, row, label});
        });
        if (!groups.size) return;

        const {search, container} = ensureSearch(menu);
        const hasCustomSearch = menu.matches(".numb1120-filter-menu");
        const noResults = hasCustomSearch
            ? menu.querySelector(".excel-filter-no-results")
            : ensureNoResults(menu, container);
        const entries = [];
        groups.forEach((group) => {
            group.entries.forEach((entry, index) => {
                groupsByInput.set(entry.input, group.entries.map((option) => option.input));
                if (index > 0) entry.row.classList.add("excel-filter-option-duplicate");
            });
            const selectedCount = group.entries.filter((entry) => entry.input.checked).length;
            const primary = group.entries[0].input;
            primary.checked = selectedCount === group.entries.length;
            primary.indeterminate = selectedCount > 0 && selectedCount < group.entries.length;
            entries.push(...group.entries);
        });
        if (!menu.matches(".refdata-filter-menu, [data-filter-preserve-order]")) {
            sortOptionRows(entries);
        }

        menuState.set(menu, {search, groups, noResults});
        if (!hasCustomSearch) {
            if (!boundSearch.has(search)) {
                search.addEventListener("input", () => applySearch(menu));
                search.addEventListener("keydown", (event) => event.stopPropagation());
                boundSearch.add(search);
            }
            applySearch(menu);
        }
    }

    function collectMenus(node, menus) {
        if (!(node instanceof Element)) return;
        if (node.matches(menuSelector)) menus.add(node);
        const parentMenu = node.closest(menuSelector);
        if (parentMenu) menus.add(parentMenu);
        node.querySelectorAll(menuSelector).forEach((menu) => menus.add(menu));
    }

    function initialize() {
        const menus = new Set(document.querySelectorAll(menuSelector));
        menus.forEach(enhanceMenu);

        const observer = new MutationObserver((records) => {
            const changedMenus = new Set();
            records.forEach((record) => {
                collectMenus(record.target, changedMenus);
                record.addedNodes.forEach((node) => collectMenus(node, changedMenus));
            });
            changedMenus.forEach(enhanceMenu);
        });
        observer.observe(document.body, {childList: true, subtree: true});
    }

    document.addEventListener("change", (event) => {
        const input = event.target;
        if (!(input instanceof HTMLInputElement) || syncingCheckboxes) return;
        const peers = groupsByInput.get(input);
        if (!peers || peers.length < 2) return;

        syncingCheckboxes = true;
        peers.forEach((peer) => {
            peer.indeterminate = false;
            if (peer === input || peer.checked === input.checked) return;
            peer.checked = input.checked;
            peer.dispatchEvent(new Event("change", {bubbles: true}));
        });
        syncingCheckboxes = false;
    });

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", initialize, {once: true});
    } else {
        initialize();
    }
})();
