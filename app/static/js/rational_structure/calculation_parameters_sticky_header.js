(function () {
    "use strict";

    const scroller = document.querySelector(".rs-calculation-scroll");
    const stack = document.querySelector(".rs-calculation-stack");
    const technologyHeading = document.querySelector(
        ".rs-calculation-technologies-heading"
    );
    const firstHeaderRow = document.querySelector(
        ".rs-calculation-technologies-table thead tr:first-child"
    );
    if (!scroller || !stack || !technologyHeading || !firstHeaderRow) return;

    function updateStickyOffsets() {
        const headingStyle = window.getComputedStyle(technologyHeading);
        const headingHeight = technologyHeading.getBoundingClientRect().height
            + (parseFloat(headingStyle.marginBottom) || 0);
        scroller.style.setProperty(
            "--rs-calculation-sticky-height",
            `${Math.ceil(stack.getBoundingClientRect().height)}px`
        );
        scroller.style.setProperty(
            "--rs-calculation-toolbar-height",
            `${Math.ceil(headingHeight)}px`
        );
        scroller.style.setProperty(
            "--rs-calculation-header-row-height",
            `${Math.ceil(firstHeaderRow.getBoundingClientRect().height)}px`
        );
    }

    updateStickyOffsets();
    if ("ResizeObserver" in window) {
        const observer = new ResizeObserver(updateStickyOffsets);
        observer.observe(stack);
        observer.observe(technologyHeading);
        observer.observe(firstHeaderRow);
    } else {
        window.addEventListener("resize", updateStickyOffsets);
        window.addEventListener("load", updateStickyOffsets);
    }
})();
