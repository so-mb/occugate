/**
 * Mount the searchable requester picker from the selected ID and grouped options.
 * Send a selection event only when the requester changes. Return a cleanup
 * callback so Streamlit can remove the picker on unmount.
 */
export default function ({ parentElement, data, setTriggerValue }) {
    parentElement.querySelector("[data-requester-picker]")?.remove();
    const root = document.createElement("div");
    root.dataset.requesterPicker = "";
    root.innerHTML = `
        <label id="requester-label" for="requester-input">Requester</label>
        <div class="picker">
            <div class="field">
                <input id="requester-input" role="combobox" aria-labelledby="requester-label"
                       aria-controls="requester-options" aria-expanded="false"
                       aria-autocomplete="list" autocomplete="off">
                <button type="button" aria-label="Toggle requester options" tabindex="-1">
                    <svg aria-hidden="true" width="16" height="16" viewBox="0 0 16 16" fill="none">
                        <path d="m4 6 4 4 4-4" stroke="currentColor" stroke-width="1.5"/>
                    </svg>
                </button>
            </div>
            <div class="menu" hidden>
                <div id="requester-options" role="listbox" aria-labelledby="requester-label"></div>
                <div class="empty" role="status" hidden>No results</div>
            </div>
        </div>
    `;
    parentElement.append(root);
    const input = root.querySelector("input");
    const toggle = root.querySelector("button");
    const menu = root.querySelector(".menu");
    const list = root.querySelector('[role="listbox"]');
    const empty = root.querySelector(".empty");
    let selected = data.options.find(option => option.id === data.selected);
    let matches = [];
    let active = -1;
    input.value = selected.label;

    /** Announce and scroll to the keyboard option. An index of -1 clears it. */
    function highlight(index) {
        const rows = list.querySelectorAll('[role="option"]');
        rows[active]?.classList.remove("active");
        active = index;
        const row = rows[active];
        if (row) {
            input.setAttribute("aria-activedescendant", row.id);
            row.classList.add("active");
            if (row.offsetTop < menu.scrollTop) {
                menu.scrollTop = row.offsetTop;
            } else if (row.offsetTop + row.offsetHeight > menu.scrollTop + menu.clientHeight) {
                menu.scrollTop = row.offsetTop + row.offsetHeight - menu.clientHeight;
            }
        } else {
            input.removeAttribute("aria-activedescendant");
        }
    }

    /** Filter by label and rebuild the list in the group order supplied by Python. */
    function show(query = "") {
        matches = data.options.filter(option => option.label.toLowerCase().includes(query.toLowerCase()));
        list.replaceChildren();
        empty.hidden = matches.length > 0;
        menu.hidden = false;
        input.setAttribute("aria-expanded", "true");
        let group;
        for (const [index, option] of matches.entries()) {
            if (group?.getAttribute("aria-label") !== option.group) {
                group = document.createElement("div");
                group.setAttribute("role", "group");
                group.setAttribute("aria-label", option.group);
                const heading = document.createElement("div");
                heading.className = "heading";
                heading.setAttribute("aria-hidden", "true");
                heading.textContent = option.group;
                group.append(heading);
                list.append(group);
            }
            const row = document.createElement("div");
            row.id = `requester-option-${index}`;
            row.setAttribute("role", "option");
            row.setAttribute("aria-selected", String(option.id === selected.id));
            row.dataset.index = index;
            row.textContent = option.label;
            group.append(row);
        }
        active = -1;
        highlight(query ? (matches.length ? 0 : -1) : matches.indexOf(selected));
    }

    /** Close the menu and restore the selected label in place of typed search text. */
    function close() {
        menu.hidden = true;
        input.setAttribute("aria-expanded", "false");
        input.removeAttribute("aria-activedescendant");
        input.value = selected.label;
    }

    /** Commit a highlighted or clicked option and report any change to Streamlit. */
    function choose(option) {
        const changed = selected.id !== option.id;
        selected = option;
        close();
        if (changed) {
            setTriggerValue("selection", option.id);
        }
    }

    input.addEventListener("focus", () => input.select());
    input.addEventListener("click", () => {
        if (menu.hidden) {
            input.select();
            show();
        }
    });
    input.addEventListener("input", () => show(input.value));
    input.addEventListener("blur", close);
    toggle.addEventListener("pointerdown", event => event.preventDefault());
    toggle.addEventListener("click", () => {
        input.focus();
        if (menu.hidden) {
            input.select();
            show();
        } else {
            close();
        }
    });
    menu.addEventListener("pointerdown", event => event.preventDefault());
    list.addEventListener("click", event => {
        const row = event.target.closest('[role="option"]');
        if (row) {
            choose(matches[Number(row.dataset.index)]);
        }
    });
    input.addEventListener("keydown", event => {
        if (event.key === "Escape" && !menu.hidden) {
            event.preventDefault();
            close();
        } else if (event.key === "Enter" && !menu.hidden) {
            event.preventDefault();
            if (matches[active]) {
                choose(matches[active]);
            }
        } else if (event.key === "ArrowDown" || event.key === "ArrowUp") {
            event.preventDefault();
            if (menu.hidden) {
                input.select();
                show();
            } else if (matches.length) {
                const next = event.key === "ArrowDown" ? active + 1 : active - 1;
                highlight(Math.max(0, Math.min(next, matches.length - 1)));
            }
        }
    });

    return () => root.remove();
}
