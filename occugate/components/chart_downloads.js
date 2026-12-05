const chartKeyPrefix = "st-key-audit-chart-";
const controlSelector = "[data-occugate-chart-download]";

/**
 * Add a PNG download to Streamlit's fullscreen toolbar and return its link.
 * Reuse the native button's styling and icon dimensions for a matching control.
 */
function addDownloadControl(toolbar, fullscreen, icon, chartId, title) {
    const control = document.createElement("div");
    control.dataset.occugateChartDownload = "";

    const link = document.createElement("a");
    link.className = fullscreen.className;
    link.download = `occugate-${chartId}.png`;
    link.setAttribute("aria-label", `Download PNG: ${title}`);

    const downloadIcon = icon.cloneNode(false);
    downloadIcon.setAttribute("aria-hidden", "true");
    downloadIcon.innerHTML = '<path d="M18 15v3H6v-3H4v3c0 1.1.9 2 2 2h12c1.1 0 2-.9 2-2v-3h-2zm-1-4l-1.41-1.41L13 12.17V4h-2v8.17L8.41 9.59 7 11l5 5 5-5z"/>';
    link.append(downloadIcon);

    const tooltip = document.createElement("div");
    tooltip.id = `audit-chart-${chartId}-download-tip`;
    tooltip.setAttribute("role", "tooltip");
    tooltip.dataset.occugateChartDownloadTip = "";
    tooltip.hidden = true;

    const content = document.createElement("div");
    content.dataset.testid = "stTooltipContent";
    content.textContent = "Download PNG";
    tooltip.append(content);

    /** Use the toolbar theme and link the tooltip to its trigger for positioning. */
    const showTooltip = () => {
        const colors = getComputedStyle(toolbar);
        content.style.backgroundColor = colors.backgroundColor;
        content.style.color = colors.color;
        tooltip.hidden = false;
        link.setAttribute("aria-describedby", tooltip.id);
    };
    /** Hide the help text and clear its accessible description from the link. */
    const hideTooltip = () => {
        link.removeAttribute("aria-describedby");
        tooltip.hidden = true;
    };
    link.addEventListener("pointerenter", showTooltip);
    link.addEventListener("pointerleave", hideTooltip);
    link.addEventListener("focus", showTooltip);
    link.addEventListener("blur", hideTooltip);
    link.addEventListener("click", hideTooltip);
    link.addEventListener("keydown", event => {
        if (event.key === "Escape") {
            hideTooltip();
        }
    });

    control.append(link, tooltip);
    toolbar.prepend(control);
    return link;
}

/**
 * Update one download per rendered audit chart to use its current PNG URL.
 * Find charts by the container keys from Python and use Streamlit's toolbar
 * markup to locate the fullscreen action.
 */
function syncDownloadControls() {
    for (const chart of document.querySelectorAll(`[class*="${chartKeyPrefix}"]`)) {
        const image = chart.querySelector('[data-testid="stImage"] img');
        const toolbar = chart.querySelector('[data-testid="stElementToolbarButtonContainer"]');
        const fullscreen = toolbar?.querySelector("button");
        const icon = fullscreen?.querySelector('svg[data-testid="stElementToolbarButtonIcon"]');
        if (!image?.src || !icon) {
            continue;
        }

        const chartKey = [...chart.classList].find(name => name.startsWith(chartKeyPrefix));
        const chartId = chartKey.slice(chartKeyPrefix.length);
        const link = toolbar.querySelector(`${controlSelector} a`)
            ?? addDownloadControl(toolbar, fullscreen, icon, chartId, image.alt);
        // Download the same PNG Streamlit serves for the chart, including after a rerun.
        link.href = image.src;
    }
}

/** Watch Streamlit rerenders for chart changes and clean up on unmount. */
export default function () {
    const observer = new MutationObserver(syncDownloadControls);
    observer.observe(document.body, { childList: true, subtree: true, attributeFilter: ["src"] });
    syncDownloadControls();

    return () => {
        observer.disconnect();
        document.querySelectorAll(controlSelector).forEach(control => control.remove());
    };
}
