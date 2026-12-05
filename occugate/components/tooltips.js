const tooltipStyles = `
.stElementToolbar:has([data-occugate-chart-download] a:focus-visible) {
    opacity: 1;
    z-index: 1;
}

[data-occugate-chart-download] a {
    text-decoration: none;
}

[data-occugate-chart-download-tip] {
    position: fixed;
    pointer-events: none;
}

[data-occugate-chart-download-tip] > [data-testid="stTooltipContent"] {
    padding: 0.4rem 0.75rem;
    border-radius: 0.5rem;
    box-shadow: 0 2px 8px rgb(0 0 0 / 14%);
    font-size: 0.875rem;
}

[role="tooltip"][data-occugate-placement] {
    top: var(--occugate-tooltip-y) !important;
    left: var(--occugate-tooltip-x) !important;
    transform: none !important;
    width: max-content;
}

[data-occugate-placement] > [data-testid="stTooltipContent"] {
    max-width: min(22rem, var(--occugate-tooltip-max-width));
}

[data-occugate-placement]::after {
    content: "";
    position: absolute;
    left: var(--occugate-tooltip-arrow-offset);
    transform: translateX(-50%);
    width: 10px;
    height: 5px;
    background: var(--occugate-tooltip-color);
}

[data-occugate-placement="top"]::after {
    top: 100%;
    clip-path: polygon(0 0, 100% 0, 50% 100%);
}

[data-occugate-placement="bottom"]::after {
    bottom: 100%;
    clip-path: polygon(50% 0, 100% 100%, 0 100%);
}

[data-occugate-placement="right"]::after {
    left: auto;
    right: 100%;
    top: var(--occugate-tooltip-arrow-offset);
    width: 5px;
    height: 10px;
    transform: translateY(-50%);
    clip-path: polygon(0 50%, 100% 0, 100% 100%);
}
`;

const iconSelector = [
    'button[aria-label^="Help"] svg',
    '[data-testid="stElementToolbarButtonIcon"]',
].join(", ");

/**
 * Align open tooltips to their badge or icon and keep the arrow on the trigger.
 * Prefer the right side for badges and the top for icons. Use the available
 * viewport space to choose a fallback or reposition a tooltip near an edge.
 */
function positionTooltips() {
    const inset = 8;
    const gap = 8;
    const { clientWidth: viewportWidth, clientHeight: viewportHeight } = document.documentElement;

    // Streamlit links each open tooltip to its trigger through aria-describedby.
    const activeTriggers = document.querySelectorAll(
        '[data-testid="stTooltipHoverTarget"][aria-describedby], [data-occugate-chart-download] a[aria-describedby]',
    );
    for (const trigger of activeTriggers) {
        const badge = trigger.querySelector(".stMarkdownBadge");
        const anchorElement = badge ?? trigger.querySelector(iconSelector);
        const tooltip = document.getElementById(trigger.getAttribute("aria-describedby"));
        const content = tooltip?.querySelector('[data-testid="stTooltipContent"]');
        if (!anchorElement || !content) {
            continue;
        }

        const anchor = anchorElement.getBoundingClientRect();
        const centerX = anchor.left + anchor.width / 2;
        const rightX = anchor.right + gap;
        const rightWidth = viewportWidth - rightX - inset;
        const fitsRight = badge && rightWidth >= 144;
        const centeredWidth = 2 * (Math.min(centerX, viewportWidth - centerX) - inset);
        // Wrap near the edge before shifting a tooltip that would become too narrow.
        const maxWidth = fitsRight ? rightWidth : Math.min(viewportWidth - 2 * inset, Math.max(160, centeredWidth));
        tooltip.dataset.occugatePlacement ??= "top";
        tooltip.style.setProperty("--occugate-tooltip-max-width", `${maxWidth}px`);

        const { width, height } = content.getBoundingClientRect();
        let left, top, arrow;
        if (fitsRight) {
            const centerY = anchor.top + anchor.height / 2;
            left = rightX;
            top = Math.max(inset, Math.min(centerY - height / 2, viewportHeight - height - inset));
            arrow = Math.max(5, Math.min(centerY - top, height - 5));
            tooltip.dataset.occugatePlacement = "right";
        } else {
            const above = anchor.top - height - gap;
            const fitsAbove = above >= inset;
            left = Math.max(inset, Math.min(centerX - width / 2, viewportWidth - width - inset));
            top = fitsAbove ? above : anchor.bottom + gap;
            arrow = Math.max(5, Math.min(centerX - left, width - 5));
            tooltip.dataset.occugatePlacement = fitsAbove ? "top" : "bottom";
        }
        tooltip.style.setProperty("--occugate-tooltip-x", `${left}px`);
        tooltip.style.setProperty("--occugate-tooltip-y", `${top}px`);
        tooltip.style.setProperty("--occugate-tooltip-arrow-offset", `${arrow}px`);
        tooltip.style.setProperty("--occugate-tooltip-color", getComputedStyle(content).backgroundColor);
    }
}

/** Attach tooltip styles and positioning observers, then remove them on unmount. */
export default function () {
    const styles = document.createElement("style");
    styles.textContent = tooltipStyles;
    document.head.append(styles);

    const observer = new MutationObserver(positionTooltips);
    observer.observe(document.body, {
        childList: true,
        subtree: true,
        attributeFilter: ["aria-describedby"],
    });
    window.addEventListener("scroll", positionTooltips, { capture: true, passive: true });
    window.addEventListener("resize", positionTooltips);
    positionTooltips();

    return () => {
        observer.disconnect();
        window.removeEventListener("scroll", positionTooltips, true);
        window.removeEventListener("resize", positionTooltips);
        styles.remove();
    };
}
