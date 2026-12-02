(() => {
    const stack = document.querySelector(".technology-availability-sticky-stack");
    if (!stack) return;

    const updateHeight = () => {
        const height = Math.ceil(stack.getBoundingClientRect().height);
        document.documentElement.style.setProperty(
            "--technology-availability-sticky-height",
            `${height}px`,
        );
    };

    updateHeight();
    if (typeof ResizeObserver !== "undefined") {
        new ResizeObserver(updateHeight).observe(stack);
    }
    window.addEventListener("resize", updateHeight, {passive: true});
})();
