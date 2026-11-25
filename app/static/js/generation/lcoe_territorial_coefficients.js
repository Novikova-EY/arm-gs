(() => {
    "use strict";

    const root = document.getElementById("lcoe-coefficients-root");
    const table = document.getElementById("lcoe-territorial-coefficients-table");
    if (!root || !table || typeof window.bindConsumptionLiveSave !== "function") return;

    const body = table.tBodies[0];
    const bodyRows = [...table.querySelectorAll("tbody tr[data-zone-id]")];
    const mergeKeys = ["zone-number", "zone-name", "gas-average", "coal-average"];
    const status = document.getElementById("lcoe-save-status");

    function updateMergedCells() {
        const groups = new Map();
        bodyRows.forEach((row) => {
            if (!groups.has(row.dataset.zoneId)) groups.set(row.dataset.zoneId, []);
            groups.get(row.dataset.zoneId).push(row);
        });

        groups.forEach((rows) => {
            rows.forEach((row) => {
                mergeKeys.forEach((key) => {
                    const cell = row.querySelector(`[data-merge-cell="${key}"]`);
                    if (!cell) return;
                    cell.hidden = false;
                    cell.removeAttribute("rowspan");
                });
            });

            const visibleRows = rows.filter((row) => !row.hidden);
            visibleRows.forEach((row, index) => {
                mergeKeys.forEach((key) => {
                    const cell = row.querySelector(`[data-merge-cell="${key}"]`);
                    if (!cell) return;
                    if (index === 0) {
                        cell.rowSpan = visibleRows.length;
                    } else {
                        cell.hidden = true;
                    }
                });
            });
        });
    }

    const rowVisibilityObserver = new MutationObserver((records) => {
        if (records.some((record) => record.target.matches("tr[data-zone-id]"))) updateMergedCells();
    });
    if (body) {
        rowVisibilityObserver.observe(body, {
            attributes: true,
            attributeFilter: ["hidden"],
            subtree: true,
        });
    }
    updateMergedCells();

    table.addEventListener("input", (event) => {
        const field = event.target.closest(".lcoe-coefficient-input");
        if (!field) return;
        const row = field.closest("tr[data-zone-id]");
        row.dataset[`${field.dataset.coefficientField}Coefficient`] = field.value;
        if (status) status.textContent = "Изменение ожидает сохранения.";
    });

    async function saveField(field) {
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
                    regional_district_id: field.dataset.districtId,
                    field: field.dataset.coefficientField,
                    value: field.value,
                }),
            });
            const result = await response.json().catch(() => null);
            if (!response.ok || !result || !result.ok) {
                throw new Error(result?.error || "Не удалось сохранить коэффициент.");
            }

            field.value = result.value;
            field.dataset.initial = result.value;
            const row = field.closest("tr[data-zone-id]");
            const coefficientKey = `${field.dataset.coefficientField}Coefficient`;
            row.dataset[coefficientKey] = result.value;
            bodyRows
                .filter((zoneRow) => zoneRow.dataset.zoneId === row.dataset.zoneId)
                .forEach((zoneRow) => {
                    zoneRow.dataset.gasAverage = result.gas_average;
                    zoneRow.dataset.coalAverage = result.coal_average;
                    zoneRow.querySelector('[data-merge-cell="gas-average"]').textContent = result.gas_average;
                    zoneRow.querySelector('[data-merge-cell="coal-average"]').textContent = result.coal_average;
                });
            updateMergedCells();
            if (status) status.textContent = "Изменение сохранено.";
        } catch (error) {
            if (status) status.textContent = error.message || "Не удалось сохранить коэффициент.";
            throw error;
        }
    }

    window.bindConsumptionLiveSave(root, ".lcoe-coefficient-input", saveField);
})();
