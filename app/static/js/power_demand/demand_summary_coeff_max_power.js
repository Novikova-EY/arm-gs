(function () {
    "use strict";

    var table = document.getElementById("powerDemandSummaryTable");
    if (
        !table ||
        (table.getAttribute("data-summary-route-variant") || "") !== "coeff"
    ) {
        return;
    }

    function parseNumber(value) {
        var normalized = String(value == null ? "" : value)
            .replace(/[\u00a0\s]/g, "")
            .replace(",", ".");
        if (!normalized || normalized === "–" || normalized === "-") {
            return null;
        }
        var number = Number(normalized);
        return Number.isFinite(number) ? number : null;
    }

    function yearCell(row, year) {
        return row.querySelector(
            'td[data-summary-year="' + String(year) + '"]'
        );
    }

    function cellNumber(row, year) {
        var cell = yearCell(row, year);
        if (!cell || cell.classList.contains("summary-plan-empty")) {
            return null;
        }
        var field = cell.querySelector("input, textarea");
        if (field) {
            var value = parseNumber(field.value);
            var initial = parseNumber(field.getAttribute("data-initial"));
            if (field.hasAttribute("data-pd-live-value-edited") || value !== initial) {
                return value;
            }
            return parseNumber(field.getAttribute("data-db-full") || field.value);
        }
        return parseNumber(cell.getAttribute("title") || cell.textContent);
    }

    function variantMatches(source, target) {
        if (!target) {
            return !source;
        }
        if (source === target) {
            return true;
        }
        function group(value) {
            if (String(value).indexOf("without_nt") >= 0) return "without_nt";
            if (String(value).indexOf("with_nt") >= 0) return "with_nt";
            return "";
        }
        var targetGroup = group(target);
        return !!targetGroup && group(source) === targetGroup;
    }

    function matchingRows(parameterKey, modelName, predicate) {
        return Array.from(
            table.querySelectorAll("tbody tr[data-demand-model-name]")
        ).filter(function (row) {
            return (
                !row.classList.contains("summary-row-coeff-k") &&
                row.getAttribute("data-parameter-key") === parameterKey &&
                row.getAttribute("data-demand-model-name") === modelName &&
                predicate(row)
            );
        });
    }

    function sumRows(rows, year) {
        var sum = 0;
        var found = false;
        rows.forEach(function (row) {
            var value = cellNumber(row, year);
            if (value !== null) {
                sum += value;
                found = true;
            }
        });
        return found ? sum : null;
    }

    function roundingDigits() {
        var select = document.getElementById("rounding_digits");
        var raw = select ? select.value : table.getAttribute("data-pd-rounding-digits");
        var digits = parseInt(raw || "1", 10);
        return [-1, 0, 1, 2, 3].indexOf(digits) >= 0 ? digits : 1;
    }

    function formatNumber(value) {
        var digits = roundingDigits();
        var maximumFractionDigits = digits === 0 ? 3 : Math.max(0, digits);
        var rounded = value;
        if (digits === -1) {
            rounded = Math.sign(value) * Math.round(Math.abs(value));
        } else if (digits > 0) {
            var scale = Math.pow(10, digits);
            rounded = Math.sign(value) * Math.round(Math.abs(value) * scale) / scale;
        }
        return new Intl.NumberFormat("ru-RU", {
            maximumFractionDigits: maximumFractionDigits,
        }).format(rounded);
    }

    function setOutput(row, year, value) {
        var cell = yearCell(row, year);
        if (!cell) return false;
        var text = value === null ? "–" : formatNumber(value);
        var full = value === null ? "" : formatNumber(value);
        var field = cell.querySelector("input.pd-coeff-display-mw");
        if (field && field.hasAttribute("data-pd-user-override")) return false;
        var current = field ? field.value : cell.textContent.trim();
        var changed = current !== text;
        if (field) {
            field.value = text === "–" ? "" : text;
            field.setAttribute("data-initial", field.value);
            if (value !== null) field.setAttribute("data-db-full", String(value));
            else field.removeAttribute("data-db-full");
            if (full) field.setAttribute("title", full);
            else field.removeAttribute("title");
        } else {
            cell.textContent = text;
        }
        if (full) cell.setAttribute("title", full);
        else cell.removeAttribute("title");
        return changed;
    }

    function dispatchCoefficientRefresh(row, sourceParameter, sourceModel, idAttribute, year) {
        var targetId = row.getAttribute(idAttribute);
        if (!targetId) return;
        var source = matchingRows(sourceParameter, sourceModel, function (candidate) {
            return (
                candidate.getAttribute(idAttribute) === targetId &&
                variantMatches(
                    candidate.getAttribute("data-perimeter-variant-code"),
                    row.getAttribute("data-perimeter-variant-code")
                )
            );
        })[0];
        if (!source) return;

        var kRow = source.nextElementSibling;
        while (kRow && kRow.classList.contains("pd-pd-verify-for-row")) {
            kRow = kRow.nextElementSibling;
        }
        if (
            !kRow ||
            !kRow.classList.contains("summary-row-coeff-k") ||
            kRow.getAttribute("data-parameter-key") !== sourceParameter
        ) {
            return;
        }
        var cell = yearCell(kRow, year);
        var input = cell && cell.querySelector("input.pd-coeff-medium-k-input");
        if (input) {
            var refreshEvent = new Event("input", { bubbles: true });
            refreshEvent.pdSummaryCoefficientRefresh = true;
            input.dispatchEvent(refreshEvent);
        }
    }

    function subjectResTotal(row, year) {
        var resId = row.getAttribute("data-id-regional-energy-system");
        var children = matchingRows(
            "combined_on_es",
            "RegionalDistrictDemandParameter",
            function (source) {
                return (
                    source.getAttribute("data-id-regional-energy-system") === resId &&
                    variantMatches(
                        source.getAttribute("data-perimeter-variant-code"),
                        row.getAttribute("data-perimeter-variant-code")
                    )
                );
            }
        );
        var total = sumRows(children, year);
        if (total !== null) return total;

        try {
            var stored = JSON.parse(
                row.getAttribute("data-pd-res-subject-combined-on-es-values") || "[]"
            );
            var yearIndex = Array.from(
                table.querySelectorAll("thead [data-summary-year]")
            ).findIndex(function (header) {
                return header.getAttribute("data-summary-year") === String(year);
            });
            return yearIndex >= 0 && yearIndex < stored.length
                ? parseNumber(stored[yearIndex])
                : null;
        } catch (error) {
            return null;
        }
    }

    function oesTotal(row, year) {
        var uesId = row.getAttribute("data-id-union-energy-system");
        var sources = matchingRows(
            "combined_on_oes",
            "RegionalEnergySystemDemandParameter",
            function (source) {
                return (
                    source.getAttribute("data-id-union-energy-system") === uesId &&
                    variantMatches(
                        source.getAttribute("data-perimeter-variant-code"),
                        row.getAttribute("data-perimeter-variant-code")
                    )
                );
            }
        );
        return sumRows(sources, year);
    }

    function eesTotal(row, year) {
        var sources = matchingRows(
            "combined_on_ees",
            "UnionEnergySystemDemandParameter",
            function (source) {
                return variantMatches(
                    source.getAttribute("data-perimeter-variant-code"),
                    row.getAttribute("data-perimeter-variant-code")
                );
            }
        );
        return sumRows(sources, year);
    }

    function dispatchForManualMaxPower(row, year) {
        var kind = row.getAttribute("data-pd-coeff-max-power-formula-kind");
        if (kind === "res_subject_combined_on_es") {
            dispatchCoefficientRefresh(
                row,
                "combined_on_oes",
                "RegionalEnergySystemDemandParameter",
                "data-id-regional-energy-system",
                year
            );
        } else if (kind === "oes_res_combined_on_oes") {
            dispatchCoefficientRefresh(
                row,
                "combined_on_ees",
                "UnionEnergySystemDemandParameter",
                "data-id-union-energy-system",
                year
            );
        }
    }

    function recalculate() {
        var formulaRows = table.querySelectorAll(
            'tbody tr[data-pd-coeff-max-power-formula-kind]'
        );
        formulaRows.forEach(function (row) {
            var kind = row.getAttribute("data-pd-coeff-max-power-formula-kind");
            row.querySelectorAll("td[data-pd-plan-derived-max-power]").forEach(
                function (cell) {
                    var year = cell.getAttribute("data-summary-year");
                    var total = null;
                    if (kind === "res_subject_combined_on_es") {
                        total = subjectResTotal(row, year);
                    } else if (kind === "oes_res_combined_on_oes") {
                        total = oesTotal(row, year);
                    } else if (kind === "ees_oes_combined_on_ees") {
                        total = eesTotal(row, year);
                    }
                    var changed = setOutput(row, year, total);
                    if (changed && kind === "res_subject_combined_on_es") {
                        dispatchCoefficientRefresh(
                            row,
                            "combined_on_oes",
                            "RegionalEnergySystemDemandParameter",
                            "data-id-regional-energy-system",
                            year
                        );
                    } else if (changed && kind === "oes_res_combined_on_oes") {
                        dispatchCoefficientRefresh(
                            row,
                            "combined_on_ees",
                            "UnionEnergySystemDemandParameter",
                            "data-id-union-energy-system",
                            year
                        );
                    }
                }
            );
        });
    }

    var scheduled = false;
    function scheduleRecalculation() {
        if (scheduled) return;
        scheduled = true;
        window.requestAnimationFrame(function () {
            scheduled = false;
            recalculate();
        });
    }

    table.addEventListener("input", function (event) {
        var field = event.target;
        if (
            field &&
            field.matches &&
            field.matches("input[data-pd-derived-max-power]")
        ) {
            field.setAttribute("data-pd-user-override", "1");
            field.setAttribute("data-db-full", field.value);
            var row = field.closest("tr[data-pd-coeff-max-power-formula-kind]");
            var cell = field.closest("td[data-summary-year]");
            if (row && cell) {
                dispatchForManualMaxPower(
                    row,
                    cell.getAttribute("data-summary-year")
                );
            }
            return;
        }
        if (
            field &&
            field.matches &&
            field.matches("input.fuel-param-input, textarea.fuel-param-input")
        ) {
            field.setAttribute("data-pd-live-value-edited", "1");
        }
        scheduleRecalculation();
    });
    table.addEventListener("change", scheduleRecalculation);
    var roundingSelect = document.getElementById("rounding_digits");
    if (roundingSelect) {
        roundingSelect.addEventListener("change", scheduleRecalculation);
    }
    document.addEventListener("pd-summary-rows-rendered", scheduleRecalculation);
    document.addEventListener("pd-summary-initial-render-finished", scheduleRecalculation);
    scheduleRecalculation();
})();
