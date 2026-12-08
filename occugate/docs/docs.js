export default function ({ parentElement }) {
    const guide = parentElement.querySelector(".occugate-guide");
    const sidebar = guide.querySelector(".guide-sidebar");
    const navigation = guide.querySelector("nav");
    const menuButton = guide.querySelector(".guide-menu-toggle");
    const printButton = guide.querySelector(".guide-print");
    const scrollArea = guide.closest('[data-testid="stMain"]') ?? document.scrollingElement;
    const scrollTarget = scrollArea === document.scrollingElement ? document : scrollArea;
    const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
    const scrollKeys = new Set(["ArrowUp", "ArrowDown", "PageUp", "PageDown", "Home", "End", " "]);
    const sections = Array.from(navigation.querySelectorAll("a"), link => ({
        link,
        heading: guide.querySelector(`#${CSS.escape(decodeURIComponent(link.hash.slice(1)))}`),
        group: link.closest("details"),
    }));
    let activeSection;
    let linkedScrollTop;
    let scrollFrame;
    let navigationTimer;

    function revealActiveLink() {
        if (!activeSection || !navigation.getClientRects().length) return;
        const { link, group } = activeSection;
        const item = group && !group.open ? group.querySelector("summary") : link;
        const bounds = item.getBoundingClientRect();
        const { top, bottom } = sidebar.getBoundingClientRect();
        if (bounds.top < top) sidebar.scrollTop += bounds.top - top;
        if (bounds.bottom > bottom) sidebar.scrollTop += bounds.bottom - bottom;
    }

    function setMenuOpen(open) {
        sidebar.dataset.menuOpen = String(open);
        menuButton.setAttribute("aria-expanded", String(open));
        if (open) revealActiveLink();
    }

    function toggleMenu() {
        setMenuOpen(sidebar.dataset.menuOpen !== "true");
    }

    function setActiveSection(section) {
        if (section === activeSection) return;
        activeSection?.link.removeAttribute("aria-current");
        section.link.setAttribute("aria-current", "location");
        if (section.group && section.group !== activeSection?.group) {
            section.group.open = true;
        }
        activeSection = section;
        revealActiveLink();
    }

    function syncScroll() {
        if (!sections.length) return;
        const { scrollTop, scrollHeight, clientHeight } = scrollArea;
        // A linked heading near the end may be unable to reach the reading line.
        // Keep it selected until the reader scrolls away from the destination.
        if (scrollTop === linkedScrollTop) return;
        linkedScrollTop = undefined;

        const atEnd = scrollHeight > clientHeight && scrollHeight - scrollTop - clientHeight <= 2;
        const areaTop = scrollTarget === document ? 0 : scrollArea.getBoundingClientRect().top;
        const headingInset = parseFloat(getComputedStyle(sections[0].heading).scrollMarginTop);
        const readingLine = areaTop + headingInset + 4;
        const current = atEnd ? sections.at(-1) : sections.findLast(
            ({ heading }) => heading.getBoundingClientRect().top <= readingLine,
        );
        setActiveSection(current ?? sections[0]);
    }

    function scheduleScrollSync() {
        if (navigationTimer !== undefined) {
            waitForScrollToSettle();
            return;
        }
        if (scrollFrame !== undefined) return;
        scrollFrame = requestAnimationFrame(() => {
            scrollFrame = undefined;
            syncScroll();
        });
    }

    function clearNavigationTimer() {
        window.clearTimeout(navigationTimer);
        navigationTimer = undefined;
    }

    function waitForScrollToSettle() {
        window.clearTimeout(navigationTimer);
        navigationTimer = window.setTimeout(() => {
            navigationTimer = undefined;
            linkedScrollTop = scrollArea.scrollTop;
        }, 150);
    }

    function interruptNavigation(event) {
        if (navigationTimer === undefined) return;
        clearNavigationTimer();
        linkedScrollTop = undefined;
        // Let the browser apply wheel and keyboard input to the scrolling area.
        if (event?.type !== "wheel" && event?.type !== "keydown") {
            scrollArea.scrollTo({ top: scrollArea.scrollTop, behavior: "instant" });
        }
        scheduleScrollSync();
    }

    function handleScrollKey(event) {
        const activatesControl = event.key === " " && event.target.closest("button, summary");
        if (scrollKeys.has(event.key) && !activatesControl) interruptNavigation(event);
    }

    function goTo(section, smooth = false) {
        clearNavigationTimer();
        if (scrollFrame !== undefined) cancelAnimationFrame(scrollFrame);
        scrollFrame = undefined;
        linkedScrollTop = undefined;
        if (section.group) section.group.open = true;
        setActiveSection(section);
        if (smooth) waitForScrollToSettle();
        section.heading.scrollIntoView({ block: "start", behavior: smooth ? "smooth" : "instant" });
        if (!smooth) linkedScrollTop = scrollArea.scrollTop;
    }

    function syncLocation() {
        const section = sections.find(({ link }) => link.hash === window.location.hash);
        if (section) {
            goTo(section);
        } else {
            interruptNavigation();
            linkedScrollTop = undefined;
            scheduleScrollSync();
        }
    }

    function followLink(event) {
        const link = event.target.closest("a");
        if (!link || event.defaultPrevented || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
        const section = sections.find(entry => entry.link === link);
        event.preventDefault();
        setMenuOpen(false);
        if (window.location.hash !== link.hash) {
            window.history.pushState(window.history.state, "", link.hash);
        }
        section.heading.focus({ preventScroll: true });
        goTo(section, !reducedMotion.matches);
    }

    function printGuide() {
        window.print();
    }

    for (const { heading } of sections) {
        heading.setAttribute("tabindex", "-1");
    }
    menuButton.addEventListener("click", toggleMenu);
    navigation.addEventListener("click", followLink);
    printButton.addEventListener("click", printGuide);
    window.addEventListener("hashchange", syncLocation);
    window.addEventListener("resize", scheduleScrollSync);
    scrollTarget.addEventListener("scroll", scheduleScrollSync, { passive: true });
    scrollTarget.addEventListener("wheel", interruptNavigation, { passive: true });
    scrollTarget.addEventListener("pointerdown", interruptNavigation, { passive: true });
    scrollTarget.addEventListener("keydown", handleScrollKey);
    const initialScroll = requestAnimationFrame(syncLocation);

    return () => {
        cancelAnimationFrame(initialScroll);
        if (scrollFrame !== undefined) cancelAnimationFrame(scrollFrame);
        clearNavigationTimer();
        menuButton.removeEventListener("click", toggleMenu);
        navigation.removeEventListener("click", followLink);
        printButton.removeEventListener("click", printGuide);
        window.removeEventListener("hashchange", syncLocation);
        window.removeEventListener("resize", scheduleScrollSync);
        scrollTarget.removeEventListener("scroll", scheduleScrollSync);
        scrollTarget.removeEventListener("wheel", interruptNavigation);
        scrollTarget.removeEventListener("pointerdown", interruptNavigation);
        scrollTarget.removeEventListener("keydown", handleScrollKey);
    };
}
