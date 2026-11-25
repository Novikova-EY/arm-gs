document.addEventListener("DOMContentLoaded", () => {
    const noMatchValue = "__modernization_ego_no_match__";
    const perPageSelect = document.getElementById("per_page_select");
    const periodButtons = [...document.querySelectorAll("[data-modernization-period-toggle]")];
    const columnToggleButtons = [...document.querySelectorAll("[data-modernization-column-toggle]")];
    const regionalSummaryToggle = document.querySelector("[data-modernization-regional-summary-toggle]");
    const regionalSummaryRows = [...document.querySelectorAll("[data-modernization-summary-row]")];
    const mainTable = document.querySelector(".modernization-ego-main-table");
    const tableColumns = mainTable
        ? [...mainTable.querySelectorAll("col[data-modernization-column-weight]")]
        : [];
    let compactColumnWidths = null;

    const captureCompactColumnWidths = () => {
        if (!mainTable || tableColumns.length === 0) return null;

        const visibleColumns = tableColumns.filter((column) => !column.hidden);
        const totalWeight = visibleColumns.reduce(
            (total, column) => total + Number(column.dataset.modernizationColumnWeight || 0),
            0,
        );
        const tableWidth = mainTable.getBoundingClientRect().width;
        const widthPerWeight = totalWeight > 0 ? tableWidth / totalWeight : 0;
        const firstRowCells = mainTable.tBodies[0]?.rows[0]?.cells;
        const hasOneCellPerColumn = firstRowCells?.length === tableColumns.length;
        const widths = new Map();

        visibleColumns.forEach((column) => {
            const columnIndex = tableColumns.indexOf(column);
            const measuredWidth = hasOneCellPerColumn
                ? firstRowCells[columnIndex].getBoundingClientRect().width
                : column.getBoundingClientRect().width;
            const weight = Number(column.dataset.modernizationColumnWeight || 0);
            widths.set(column, measuredWidth > 0 ? measuredWidth : weight * widthPerWeight);
        });

        const measuredTotal = [...widths.values()].reduce((total, width) => total + width, 0);
        const visibleYearWidths = [...widths]
            .filter(([column]) => column.hasAttribute("data-modernization-year-column"))
            .map(([column, width]) => ({ column, width }));
        const mediumYearWidths = visibleYearWidths
            .filter(({ column }) => column.dataset.modernizationPeriodColumn === "medium")
            .map(({ width }) => width);
        const yearWidths = mediumYearWidths.length > 0
            ? mediumYearWidths
            : visibleYearWidths.map(({ width }) => width);
        return {
            widths,
            widthPerWeight: totalWeight > 0 ? measuredTotal / totalWeight : widthPerWeight,
            yearWidth: yearWidths.length > 0
                ? yearWidths.reduce((total, width) => total + width, 0) / yearWidths.length
                : null,
        };
    };

    const updateMainTableLayout = () => {
        if (!mainTable || tableColumns.length === 0) return;

        const longPeriodButton = periodButtons.find((button) => button.dataset.modernizationPeriodToggle === "long");
        const longPeriodVisible = longPeriodButton?.getAttribute("aria-pressed") === "true";
        mainTable.classList.toggle("modernization-ego-with-long-period", longPeriodVisible);

        if (longPeriodVisible) {
            tableColumns.forEach((column) => {
                if (column.hidden) {
                    column.style.width = "";
                    return;
                }
                const weight = Number(column.dataset.modernizationColumnWeight || 0);
                const width = compactColumnWidths?.widths.get(column)
                    ?? (column.hasAttribute("data-modernization-year-column")
                        ? compactColumnWidths?.yearWidth
                        : null)
                    ?? weight * (compactColumnWidths?.widthPerWeight || 0);
                column.style.width = `${width}px`;
            });
            return;
        }

        tableColumns.forEach((column) => { column.style.width = ""; });
        const visibleColumns = tableColumns.filter((column) => !column.hidden);
        const totalWeight = visibleColumns.reduce(
            (total, column) => total + Number(column.dataset.modernizationColumnWeight || 0),
            0,
        );
        visibleColumns.forEach((column) => {
            const weight = Number(column.dataset.modernizationColumnWeight || 0);
            column.style.width = `${(weight / totalWeight) * 100}%`;
        });
    };

    const updatePeriodTotalVisibility = () => {
        const isVisible = (period) => periodButtons.find(
            (button) => button.dataset.modernizationPeriodToggle === period,
        )?.getAttribute("aria-pressed") === "true";
        const mediumVisible = isVisible("medium");
        const longVisible = isVisible("long");

        document.querySelectorAll("[data-modernization-medium-total]").forEach((column) => {
            column.hidden = !mediumVisible;
        });
        document.querySelectorAll("[data-modernization-final-total]").forEach((column) => {
            column.hidden = !mediumVisible || !longVisible;
        });
    };

    const persistDisplayState = (parameter, visible) => {
        const params = new URLSearchParams(window.location.search);
        if (visible) {
            params.set(parameter, "1");
        } else {
            params.delete(parameter);
        }
        const query = params.toString();
        window.history.replaceState(
            null,
            "",
            `${window.location.pathname}${query ? `?${query}` : ""}`,
        );
    };

    if (regionalSummaryToggle) {
        const setRegionalSummaryVisibility = (visible) => {
            regionalSummaryRows.forEach((row) => { row.hidden = !visible; });
            regionalSummaryToggle.setAttribute("aria-expanded", String(visible));
            regionalSummaryToggle.classList.toggle("btn-primary", visible);
            regionalSummaryToggle.classList.toggle("btn-outline-primary", !visible);
        };

        setRegionalSummaryVisibility(regionalSummaryToggle.getAttribute("aria-expanded") === "true");
        regionalSummaryToggle.addEventListener("click", () => {
            const visible = regionalSummaryToggle.getAttribute("aria-expanded") !== "true";
            setRegionalSummaryVisibility(visible);
            persistDisplayState("show_totals", visible);
        });
    }

    const setPeriodVisibility = (period, visible, button, captureWidths = true) => {
        if (period === "long" && captureWidths) {
            compactColumnWidths = visible ? captureCompactColumnWidths() : null;
        }
        document.querySelectorAll(`[data-modernization-period-column="${period}"]`).forEach((column) => {
            column.hidden = !visible;
        });
        button.classList.toggle("btn-warning", visible);
        button.classList.toggle("btn-outline-warning", !visible);
        button.setAttribute("aria-pressed", String(visible));
        updatePeriodTotalVisibility();
        updateMainTableLayout();
    };

    const initialPeriodVisibility = new Map(periodButtons.map((button) => [
        button.dataset.modernizationPeriodToggle,
        button.getAttribute("aria-pressed") === "true",
    ]));
    const mediumPeriodButton = periodButtons.find(
        (button) => button.dataset.modernizationPeriodToggle === "medium",
    );
    const longPeriodButton = periodButtons.find(
        (button) => button.dataset.modernizationPeriodToggle === "long",
    );

    if (mediumPeriodButton && longPeriodButton) {
        setPeriodVisibility("medium", true, mediumPeriodButton, false);
        setPeriodVisibility("long", false, longPeriodButton, false);
        compactColumnWidths = initialPeriodVisibility.get("long")
            ? captureCompactColumnWidths()
            : null;
        periodButtons.forEach((button) => {
            const period = button.dataset.modernizationPeriodToggle;
            setPeriodVisibility(period, initialPeriodVisibility.get(period), button, false);
        });
    } else {
        periodButtons.forEach((button) => {
            const period = button.dataset.modernizationPeriodToggle;
            setPeriodVisibility(period, initialPeriodVisibility.get(period), button, false);
        });
    }

    periodButtons.forEach((button) => {
        const period = button.dataset.modernizationPeriodToggle;
        button.addEventListener("click", () => {
            const visible = button.getAttribute("aria-pressed") !== "true";
            const params = new URLSearchParams(window.location.search);
            const defaultVisibility = period === "medium";
            if (visible === defaultVisibility) {
                params.delete(`period_${period}`);
            } else {
                params.set(`period_${period}`, visible ? "1" : "0");
            }
            params.set("page", "1");
            const query = params.toString();
            window.location.href = `${window.location.pathname}${query ? `?${query}` : ""}`;
        });
    });

    const setColumnGroupVisibility = (group, visible, button) => {
        document.querySelectorAll(`[data-modernization-display-column="${group}"]`).forEach((column) => {
            column.hidden = !visible;
        });
        if (group === "regions") {
            document.querySelectorAll("[data-modernization-summary-label]").forEach((label) => {
                label.colSpan = visible ? 7 : 9;
            });
            document.querySelectorAll("[data-modernization-summary-spacer]").forEach((cell) => {
                cell.hidden = !visible;
            });
        }
        const activeClass = group === "pgu" ? "btn-primary" : "btn-secondary";
        const inactiveClass = group === "pgu" ? "btn-outline-primary" : "btn-outline-secondary";
        button.classList.toggle(activeClass, visible);
        button.classList.toggle(inactiveClass, !visible);
        button.setAttribute("aria-pressed", String(visible));
        updateMainTableLayout();
    };

    columnToggleButtons.forEach((button) => {
        const group = button.dataset.modernizationColumnToggle;
        setColumnGroupVisibility(group, button.getAttribute("aria-pressed") === "true", button);
        button.addEventListener("click", () => {
            const visible = button.getAttribute("aria-pressed") !== "true";
            setColumnGroupVisibility(group, visible, button);
            if (group === "pgu" || group === "regions") {
                persistDisplayState(group === "pgu" ? "show_pgu" : "show_regions", visible);
            }
        });
    });

    const exportButton = document.querySelector("[data-modernization-ego-export]");
    if (exportButton) {
        exportButton.addEventListener("click", () => {
            const params = new URLSearchParams(window.location.search);
            params.delete("page");
            params.set("per_page", "all");
            const exportUrl = `${exportButton.dataset.modernizationEgoExportUrl}${params.toString() ? `?${params.toString()}` : ""}`;
            window.armGsExportExcel(exportButton, exportUrl);
        });
    }

    const updateSelectAll = (columnIndex) => {
        const options = [...document.querySelectorAll(`[data-column-filter="${columnIndex}"]`)];
        const selectAll = document.querySelector(`[data-select-all="${columnIndex}"]`);
        if (selectAll) {
            selectAll.checked = options.length === 0 || options.every((option) => option.checked);
            selectAll.indeterminate = options.some((option) => option.checked) && !selectAll.checked;
        }
    };

    const navigateWithFilters = (page = 1) => {
        const params = new URLSearchParams(window.location.search);
        [...params.keys()].forEach((key) => {
            if (key.startsWith("column_") || key === "q") {
                params.delete(key);
            }
        });

        const indexes = new Set(
            [...document.querySelectorAll("[data-column-filter]")].map((input) => input.dataset.columnFilter),
        );
        indexes.forEach((index) => {
            const options = [...document.querySelectorAll(`[data-column-filter="${index}"]`)];
            const selected = options.filter((option) => option.checked);
            if (selected.length === 0) {
                params.append(`column_${index}`, noMatchValue);
            } else if (selected.length < options.length) {
                selected.forEach((option) => params.append(`column_${index}`, option.value));
            }
        });

        params.set("page", String(page));
        if (perPageSelect) {
            params.set("per_page", perPageSelect.value);
        }
        const query = params.toString();
        window.location.href = `${window.location.pathname}${query ? `?${query}` : ""}`;
    };

    document.querySelectorAll("[data-select-all]").forEach((input) => {
        input.addEventListener("change", () => {
            document.querySelectorAll(`[data-column-filter="${input.dataset.selectAll}"]`).forEach((option) => {
                option.checked = input.checked;
            });
            input.indeterminate = false;
        });
    });

    document.querySelectorAll("[data-column-filter]").forEach((input) => {
        input.addEventListener("change", () => updateSelectAll(input.dataset.columnFilter));
    });

    document.querySelectorAll("[data-filter-apply]").forEach((button) => {
        button.addEventListener("click", () => navigateWithFilters());
    });

    document.querySelectorAll("[data-filter-clear]").forEach((button) => {
        button.addEventListener("click", () => {
            const columnIndex = button.dataset.filterClear;
            document.querySelectorAll(`[data-column-filter="${columnIndex}"]`).forEach((option) => {
                option.checked = true;
            });
            updateSelectAll(columnIndex);
            navigateWithFilters();
        });
    });

    document.getElementById("modernizationClearFilters")?.addEventListener("click", () => {
        const params = new URLSearchParams(window.location.search);
        [...params.keys()].forEach((key) => {
            if (key.startsWith("column_") || key === "q") {
                params.delete(key);
            }
        });
        params.set("page", "1");
        const query = params.toString();
        window.location.href = `${window.location.pathname}${query ? `?${query}` : ""}`;
    });

    document.querySelectorAll("[data-page]").forEach((link) => {
        link.addEventListener("click", (event) => {
            event.preventDefault();
            if (!link.closest(".page-item")?.classList.contains("disabled")) {
                const params = new URLSearchParams(window.location.search);
                params.set("page", link.dataset.page);
                window.location.href = `${window.location.pathname}?${params.toString()}`;
            }
        });
    });

    perPageSelect?.addEventListener("change", () => navigateWithFilters());

    document.querySelectorAll(".modernization-ego-column-filter").forEach((dropdown) => {
        dropdown.addEventListener("show.bs.dropdown", () => {
            const button = dropdown.querySelector("[data-bs-toggle='dropdown']");
            const menu = dropdown.querySelector(".dropdown-menu");
            if (!button || !menu) return;
            const bounds = button.getBoundingClientRect();
            const menuWidth = 288;
            const left = Math.max(8, Math.min(bounds.left, window.innerWidth - menuWidth - 8));
            menu.style.position = "fixed";
            menu.style.top = `${Math.max(8, Math.min(bounds.bottom + 4, window.innerHeight - 392))}px`;
            menu.style.left = `${left}px`;
            menu.style.zIndex = "1080";
            menu.style.transform = "none";
        });
    });
});
