document.addEventListener("DOMContentLoaded", () => {
    const noMatchValue = "__equipment_group_no_match__";
    const filterIndexes = new Set(
        [...document.querySelectorAll("[data-column-filter]")].map((input) => input.dataset.columnFilter),
    );

    const updateSelectAll = (columnIndex) => {
        const options = [...document.querySelectorAll(`[data-column-filter="${columnIndex}"]`)];
        const selectAll = document.querySelector(`[data-select-all="${columnIndex}"]`);
        if (!selectAll) return;
        selectAll.checked = options.length === 0 || options.every((option) => option.checked);
        selectAll.indeterminate = options.some((option) => option.checked) && !selectAll.checked;
    };

    const navigateWithFilters = (page = 1) => {
        const params = new URLSearchParams(window.location.search);
        [...params.keys()].forEach((key) => {
            if (/^column_\d+$/.test(key) || [
                "equipment_group_filter",
                "display_order_filter",
                "technology_type_filter",
                "technology_block_type_filter",
                "technology_availability_filter",
            ].includes(key)) {
                params.delete(key);
            }
        });

        filterIndexes.forEach((index) => {
            const options = [...document.querySelectorAll(`[data-column-filter="${index}"]`)];
            const selected = options.filter((option) => option.checked);
            if (selected.length === 0) {
                params.append(`column_${index}`, noMatchValue);
            } else if (selected.length < options.length) {
                selected.forEach((option) => params.append(`column_${index}`, option.value));
            }
        });

        params.set("page", String(page));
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
            document.querySelectorAll(`[data-column-filter="${button.dataset.filterClear}"]`).forEach((option) => {
                option.checked = true;
            });
            updateSelectAll(button.dataset.filterClear);
            navigateWithFilters();
        });
    });

    document.getElementById("equipmentGroupClearFilters")?.addEventListener("click", () => {
        const params = new URLSearchParams(window.location.search);
        [...params.keys()].forEach((key) => {
            if (/^column_\d+$/.test(key) || [
                "equipment_group_filter",
                "display_order_filter",
                "technology_type_filter",
                "technology_block_type_filter",
                "technology_availability_filter",
            ].includes(key)) {
                params.delete(key);
            }
        });
        params.set("page", "1");
        const query = params.toString();
        window.location.href = `${window.location.pathname}${query ? `?${query}` : ""}`;
    });

    document.querySelectorAll(".equipment-group-column-filter").forEach((dropdown) => {
        dropdown.addEventListener("show.bs.dropdown", () => {
            const button = dropdown.querySelector("[data-bs-toggle='dropdown']");
            const menu = dropdown.querySelector(".dropdown-menu");
            if (!button || !menu) return;
            const bounds = button.getBoundingClientRect();
            const menuWidth = Math.min(288, window.innerWidth - 16);
            const left = Math.max(8, Math.min(bounds.left, window.innerWidth - menuWidth - 8));
            menu.style.position = "fixed";
            menu.style.top = `${Math.max(8, Math.min(bounds.bottom + 4, window.innerHeight - 392))}px`;
            menu.style.left = `${left}px`;
            menu.style.zIndex = "1080";
            menu.style.transform = "none";
        });
    });
});
