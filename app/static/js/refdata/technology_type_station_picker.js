(() => {
    const pickers = [...document.querySelectorAll("[data-station-type-picker]")];
    let openPicker = null;

    const menuFor = (picker) => picker._stationTypeMenu || picker.querySelector(".station-type-picker-menu");

    const selectedNames = (picker) => [...menuFor(picker).querySelectorAll('input[type="checkbox"]:checked')]
        .map((input) => input.closest("label")?.querySelector("span")?.textContent.trim())
        .filter(Boolean);

    const refreshLabel = (picker) => {
        const label = picker.querySelector(".station-type-picker-label");
        const button = picker.querySelector(".station-type-picker-toggle");
        if (!label || !button) return;

        const names = selectedNames(picker);
        label.textContent = names.join(", ") || label.dataset.emptyLabel || "Выбрать типы станций";
        button.setAttribute("aria-label", names.length
            ? `Типы станций: ${names.join(", ")}`
            : "Выбрать типы станций");
    };

    const restoreMenu = (picker) => {
        const menu = menuFor(picker);
        const placeholder = picker._stationTypeMenuPlaceholder;
        if (menu && placeholder?.parentNode) {
            placeholder.parentNode.insertBefore(menu, placeholder.nextSibling);
        }
        placeholder?.remove();
        delete picker._stationTypeMenuPlaceholder;
        if (menu) {
            menu.hidden = true;
            menu.style.removeProperty("left");
            menu.style.removeProperty("top");
            menu.style.removeProperty("width");
            menu.querySelector(".station-type-picker-options")?.style.removeProperty("max-height");
        }
        picker.querySelector(".station-type-picker-toggle")?.setAttribute("aria-expanded", "false");
    };

    const closePicker = (picker, returnFocus = false) => {
        if (!picker) return;
        const button = picker.querySelector(".station-type-picker-toggle");
        restoreMenu(picker);
        if (openPicker === picker) openPicker = null;
        if (returnFocus) button?.focus();
    };

    const positionMenu = (picker) => {
        const button = picker.querySelector(".station-type-picker-toggle");
        const menu = menuFor(picker);
        const options = menu?.querySelector(".station-type-picker-options");
        if (!button || !menu || !options) return;

        const anchor = button.getBoundingClientRect();
        if (anchor.bottom < 0 || anchor.top > window.innerHeight) {
            closePicker(picker);
            return;
        }

        const padding = 8;
        const maxWidth = Math.max(0, window.innerWidth - padding * 2);
        const width = Math.min(Math.max(anchor.width, 224), maxWidth);
        menu.style.width = `${width}px`;
        menu.style.left = `${Math.max(padding, Math.min(anchor.left, window.innerWidth - width - padding))}px`;

        const naturalHeight = Math.min(menu.scrollHeight, 288, window.innerHeight - padding * 2);
        const belowSpace = window.innerHeight - anchor.bottom - padding;
        const aboveSpace = anchor.top - padding;
        const openAbove = belowSpace < naturalHeight && aboveSpace > belowSpace;
        const availableSpace = Math.max(80, (openAbove ? aboveSpace : belowSpace) - 16);
        options.style.maxHeight = `${Math.min(272, availableSpace)}px`;

        const menuHeight = menu.getBoundingClientRect().height;
        const desiredTop = openAbove ? anchor.top - menuHeight - 4 : anchor.bottom + 4;
        menu.style.top = `${Math.max(padding, Math.min(desiredTop, window.innerHeight - menuHeight - padding))}px`;
    };

    const showPicker = (picker) => {
        if (openPicker && openPicker !== picker) closePicker(openPicker);

        const menu = menuFor(picker);
        if (!menu) return;
        const placeholder = document.createComment("station type menu position");
        menu.before(placeholder);
        picker._stationTypeMenuPlaceholder = placeholder;
        menu.hidden = false;
        document.body.append(menu);
        picker.querySelector(".station-type-picker-toggle")?.setAttribute("aria-expanded", "true");
        openPicker = picker;
        positionMenu(picker);
    };

    pickers.forEach((picker) => {
        const button = picker.querySelector(".station-type-picker-toggle");
        const menu = picker.querySelector(".station-type-picker-menu");
        if (!button || !menu) return;
        picker._stationTypeMenu = menu;

        refreshLabel(picker);
        button.addEventListener("click", () => {
            if (openPicker === picker) {
                closePicker(picker);
            } else {
                showPicker(picker);
            }
        });
        menu.addEventListener("change", (event) => {
            if (event.target.matches('input[type="checkbox"]')) refreshLabel(picker);
        });
    });

    document.addEventListener("pointerdown", (event) => {
        if (!openPicker) return;
        const button = openPicker.querySelector(".station-type-picker-toggle");
        const menu = menuFor(openPicker);
        if (!button?.contains(event.target) && !menu?.contains(event.target)) closePicker(openPicker);
    });

    document.addEventListener("keydown", (event) => {
        if (event.key === "Escape" && openPicker) closePicker(openPicker, true);
    });

    window.addEventListener("resize", () => {
        if (openPicker) positionMenu(openPicker);
    });
    window.addEventListener("scroll", () => {
        if (openPicker) positionMenu(openPicker);
    }, true);
    document.addEventListener("submit", () => {
        if (openPicker) closePicker(openPicker);
    }, true);
})();
