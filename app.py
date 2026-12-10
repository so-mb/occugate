"""Run the Occugate simulator, analytics, and documentation in Streamlit.

Each session keeps its selected dataset, simulation, and latest submission
across reruns. A browser-specific cache can supply live samples to new sessions.
"""

import os
import re
from dataclasses import asdict
from datetime import timedelta
from functools import partial
from io import BytesIO
from pathlib import Path
from uuid import uuid4

import streamlit as st
from matplotlib.figure import Figure

from occugate.analytics import ALLOW_COLOR, DENY_COLOR, plot_audit_charts
from occugate.data import SessionData, load_mockaroo_data, load_session_data
from occugate.documentation import render_documentation
from occugate.models import (
    AccessRequest,
    DecisionOutcome,
    Employee,
    HealthRecord,
    PreventiveCareCertificate,
    Purpose,
    ResourceType,
    Role,
    User,
)
from occugate.scenarios import SCENARIOS, find_scenario_request, generate_requests
from occugate.simulation import AuditLog, Simulation


ROLE_LABELS = {
    Role.EMPLOYEE: "Employee",
    Role.PHYSICIAN: "Occupational physician",
    Role.EMPLOYER: "Employer",
    Role.MANAGER: "Department manager",
    Role.DIRECTOR: "Company director",
    Role.AUDITOR: "Auditor",
}
RESOURCE_LABELS = {
    ResourceType.HEALTH_RECORD: "Health record",
    ResourceType.CERTIFICATE: "Preventive-care certificate",
    ResourceType.AUDIT_LOG: "Audit log",
}
PURPOSE_LABELS = {
    Purpose.SELF_ACCESS: "Self-access",
    Purpose.OCCUPATIONAL_CARE: "Occupational care",
    Purpose.ATTENDANCE_VERIFICATION: "Attendance verification",
    Purpose.AUDIT_REVIEW: "Audit review",
}

NAVIGATION_STYLES = """
<style>
/* Streamlit increases the wide content gutter from 1rem to 5rem here. */
@media (min-width: calc(736px + 8rem)) {
    [data-testid="stTopNav"] {
        padding-inline-start: 5rem;
    }
}
</style>
"""

ANALYTICS_STYLES = f"""
<style>
.st-key-allowed_metric [data-testid="stMetric"] p {{ color: {ALLOW_COLOR}; }}
.st-key-denied_metric [data-testid="stMetric"] p {{ color: {DENY_COLOR}; }}
</style>
"""

browser_identity = st.components.v2.component(
    "occugate_browser_identity",
    js="""
    /** Report a browser ID, reusing local storage when it is available. */
    export default function ({ setStateValue }) {
        const storageKey = "occugate.browser-id";
        let id = Array.from(crypto.getRandomValues(new Uint32Array(4)),
            part => part.toString(16).padStart(8, "0")).join("");
        try {
            const savedId = window.localStorage.getItem(storageKey);
            if (savedId && /^[a-f0-9]{32}$/.test(savedId)) {
                id = savedId;
            } else {
                window.localStorage.setItem(storageKey, id);
            }
        } catch {
            // If browser storage is blocked, the ID lasts for this session.
        }
        setStateValue("id", id);
    }
    """,
)

COMPONENTS_DIR = Path(__file__).with_name("occugate") / "components"

tooltip_placement = st.components.v2.component(
    "occugate_tooltip_placement",
    js=(COMPONENTS_DIR / "tooltips.js").read_text(encoding="utf-8"),
)

chart_downloads = st.components.v2.component(
    "occugate_chart_downloads",
    js=(COMPONENTS_DIR / "chart_downloads.js").read_text(encoding="utf-8"),
)

requester_dropdown = st.components.v2.component(
    "occugate_requester_dropdown",
    js=(COMPONENTS_DIR / "requester_dropdown.js").read_text(encoding="utf-8"),
    css=(COMPONENTS_DIR / "requester_dropdown.css").read_text(encoding="utf-8"),
)


def remember_browser_id() -> None:
    """Store the browser component's valid ID or generate a session fallback."""
    component_state = st.session_state.get("browser_identity", {})
    browser_id = component_state.get("id")
    if not isinstance(browser_id, str) or not re.fullmatch(r"[a-f0-9]{32}", browser_id):
        browser_id = uuid4().hex
    st.session_state["browser_cache_id"] = browser_id


def browser_cache_id() -> str:
    """Return the browser cache ID or pause until the component reports it.

    On the first run, mount the component and stop the script before any
    Mockaroo request. The component callback stores the ID for the next run.
    """
    if "browser_cache_id" not in st.session_state:
        browser_identity(key="browser_identity", on_id_change=remember_browser_id)
        st.stop()
    return st.session_state["browser_cache_id"]


@st.cache_data(ttl=timedelta(hours=12), show_spinner=False)
def cached_mockaroo_sample(browser_id: str, api_key: str) -> SessionData:
    """Cache a successful Mockaroo sample for up to 12 hours.

    Both the browser ID and API key contribute to the cache key. The API key
    authenticates the request and the browser ID scopes reuse to that browser.
    """
    return load_mockaroo_data(api_key)


def mockaroo_api_key() -> str | None:
    """Read the API key from the environment, then from Streamlit secrets."""
    key = os.getenv("MOCKAROO_API_KEY", "").strip()
    if key:
        return key
    try:
        secret = st.secrets.get("MOCKAROO_API_KEY")
    except FileNotFoundError:
        return None
    return secret.strip() if isinstance(secret, str) else None


def store_submission(simulation: Simulation, request: AccessRequest) -> None:
    """Submit and audit the request, then save its result for the decision panel."""
    st.session_state["latest_submission"] = (request, simulation.submit(request))


def clear_submission() -> None:
    """Remove the saved decision from the display while preserving the audit trail."""
    st.session_state.pop("latest_submission", None)


def run_preset() -> None:
    """Find and submit a request that demonstrates the selected preset.

    Update the request fields before the next render. If the current dataset
    has no matching example, store the error for the preset panel to display.
    """
    state = st.session_state
    dataset = state["dataset"]
    state.pop("preset_error", None)
    try:
        request = find_scenario_request(
            state["preset"], dataset.users, dataset.employees
        )
    except ValueError as error:
        state["preset_error"] = str(error)
        return

    # A callback can update the request widgets before the next render.
    state["requester_id"] = request.requester_id
    state["resource"] = request.resource
    state["purpose"] = request.purpose
    if request.employee_id is not None:
        state["employee_id"] = request.employee_id
    store_submission(state["simulation"], request)


def employee_label(employee: Employee) -> str:
    """Label an employee with their name, organization, and optional department."""
    scope = employee.organization_code
    if employee.department_code is not None:
        scope = f"{scope} / {employee.department_code}"
    return f"{employee.name} · {scope}"


def requester_label(user: User) -> str:
    """Label a requester with their name, role, and any organizational scope."""
    scope = ", ".join(
        code for code in (user.organization_code, user.department_code) if code
    )
    name = f"{user.name} ({scope})" if scope else user.name
    return f"{name} · {ROLE_LABELS[user.role]}"


def select_requester() -> None:
    """Apply a valid picker change and clear the previous requester's decision."""
    state = st.session_state
    result = state.get("requester_dropdown", {})
    requester_id = result.get("selection")
    if (
        isinstance(requester_id, str)
        and requester_id in state["dataset"].users
        and requester_id != state["requester_id"]
    ):
        state["requester_id"] = requester_id
        clear_submission()


def render_request_form(
    simulation: Simulation, users: dict[str, User], employees: dict[str, Employee]
) -> str:
    """Render the request controls and return the selected requester's ID.

    Audit reviews apply to the session, so their form omits the employee
    field. Submit a request only when the user activates Evaluate request.
    """
    with st.container(border=True):
        st.subheader("Access request")
        requester_id = st.session_state.setdefault("requester_id", next(iter(users)))
        requester_dropdown(
            key="requester_dropdown",
            data={
                "selected": requester_id,
                "options": [
                    {
                        "id": user.user_id,
                        "label": requester_label(user),
                        "group": (
                            "Employees" if user.role is Role.EMPLOYEE else "Other roles"
                        ),
                    }
                    for user in users.values()
                ],
            },
            on_selection_change=select_requester,
        )
        resource = st.selectbox(
            "Resource",
            tuple(ResourceType),
            format_func=RESOURCE_LABELS.__getitem__,
            key="resource",
        )
        with st.form("access_request", border=False):
            employee_id = None
            if resource is not ResourceType.AUDIT_LOG:
                employee_id = st.selectbox(
                    "Employee",
                    tuple(employees),
                    format_func=lambda employee_id: employee_label(
                        employees[employee_id]
                    ),
                    key="employee_id",
                )
            purpose = st.selectbox(
                "Purpose",
                tuple(Purpose),
                format_func=PURPOSE_LABELS.__getitem__,
                key="purpose",
            )
            submitted = st.form_submit_button("Evaluate request", type="primary")
        if submitted:
            request = AccessRequest(requester_id, resource, purpose, employee_id)
            store_submission(simulation, request)

    return requester_id


def render_decision(requester: User, employees: dict[str, Employee]) -> AuditLog | None:
    """Render the saved decision for the selected requester.

    Show protected fields only for an allowed request by this requester.
    Return an approved audit snapshot so the caller can render its table.
    """
    with st.container(border=True):
        st.subheader("Decision")
        submission = st.session_state.get("latest_submission")
        if submission is None or submission[0].requester_id != requester.user_id:
            st.caption(
                "Evaluate a request or run a preset scenario to see the decision."
            )
            return None

        request, result = submission
        details = [
            ("Requester", requester.name),
            ("Role", ROLE_LABELS[requester.role]),
        ]
        if request.employee_id is not None:
            details.append(("Employee", employee_label(employees[request.employee_id])))
        details.extend(
            [
                ("Resource", RESOURCE_LABELS[request.resource]),
                ("Purpose", PURPOSE_LABELS[request.purpose]),
            ]
        )
        for column, (label, value) in zip(st.columns(len(details)), details):
            column.caption(label)
            column.text(value)

        decision = result.decision
        message = f"**{decision.outcome.value}** · {decision.explanation}"
        if decision.outcome is not DecisionOutcome.ALLOW:
            st.error(message)
            return None

        st.success(message)
        payload = result.payload
        if isinstance(payload, HealthRecord):
            st.markdown("**Diagnosis**")
            st.text(payload.diagnosis)
            st.markdown("**Findings**")
            st.text(payload.findings)
        elif isinstance(payload, PreventiveCareCertificate):
            date_column, attendance_column = st.columns(2)
            date_column.markdown(
                f"**Certificate date**  \n{payload.certificate_date.isoformat()}"
            )
            attendance = "Confirmed" if payload.attended else "Not confirmed"
            attendance_column.markdown(f"**Attendance**  \n{attendance}")
        elif isinstance(payload, AuditLog):
            return payload

    return None


def render_audit_log(audit_log: AuditLog) -> None:
    """Display an approved audit snapshot as a table with Streamlit's CSV export."""
    st.subheader("Audit log")
    st.dataframe(
        [asdict(entry) for entry in audit_log.entries],
        hide_index=True,
        column_order=(
            "timestamp",
            "requester_id",
            "resource",
            "outcome",
            "explanation",
            "requester_role",
            "employee_id",
            "purpose",
            "reason_code",
        ),
        column_config={
            "timestamp": "Time (UTC)",
            "requester_id": "Requester ID",
            "requester_role": "Role",
            "employee_id": "Employee ID",
            "resource": "Resource",
            "purpose": "Purpose",
            "outcome": "Outcome",
            "reason_code": "Reason code",
            "explanation": "Explanation",
        },
    )


def render_chart(figure: Figure, title: str, chart_id: str) -> None:
    """Render a titled PNG under the chart ID used by the download toolbar."""
    with BytesIO() as output:
        figure.savefig(output, format="png", dpi=150)
        png = output.getvalue()
    st.container(key=f"audit-chart-{chart_id}").image(
        png, width="stretch", output_format="PNG", alt=title
    )


def render_analytics(
    simulation: Simulation, users: dict[str, User], employees: dict[str, Employee]
) -> None:
    """Render batch controls and summarize the current session's audit history.

    Submitting the batch form appends its generated requests to the audit
    trail. Both chart and table views display counts from that same trail.
    """
    st.subheader("Session analytics")
    st.html(ANALYTICS_STYLES)
    with st.form("batch_controls"):
        st.markdown("**Generate requests**")
        count_column, seed_column = st.columns(2)
        count = count_column.number_input(
            "Batch size",
            min_value=1,
            max_value=500,
            value=40,
            help="Number of simulated access requests to generate and add to the audit log.",
        )
        seed = seed_column.number_input(
            "Random seed",
            min_value=0,
            max_value=2**32 - 1,
            value=42,
            help="Reuse the seed and batch size to repeat a sequence with the same dataset.",
        )
        run_batch = st.form_submit_button("Run batch", type="primary")

    if run_batch:
        requests = generate_requests(users, employees, count=count, seed=seed)
        for request in requests:
            simulation.submit(request)
        st.success(f"Submitted {len(requests)} simulated requests.")

    summary = simulation.summarize_audit()
    total, allowed, denied = st.columns(3)
    total.metric("Total requests", summary.total_requests)
    allowed.container(key="allowed_metric").metric(
        "Allowed", int(summary.outcome_counts["ALLOW"])
    )
    denied.container(key="denied_metric").metric(
        "Denied", int(summary.outcome_counts["DENY"])
    )
    view = st.radio(
        "Visualization", ("Bar charts", "Table"), horizontal=True, key="analytics_view"
    )
    if not summary.total_requests:
        st.info("Submit a request or run a batch to populate the analytics.")
    elif view == "Table":
        outcomes_column, denials_column = st.columns(2)
        outcomes_column.markdown("**Access decisions**")
        outcomes_column.dataframe(
            summary.outcome_counts.rename_axis("Decision").reset_index(name="Requests"),
            hide_index=True,
        )
        denials_column.markdown("**Denial reasons**")
        if summary.denial_counts.empty:
            denials_column.caption("No denied requests yet.")
        else:
            counts = summary.denial_counts.set_axis(summary.denial_labels)
            denials_column.dataframe(
                counts.rename_axis("Reason").reset_index(name="Requests"),
                hide_index=True,
            )
    else:
        outcomes, denials = plot_audit_charts(summary)
        outcomes_column, denials_column = st.columns(2)
        with outcomes_column:
            render_chart(outcomes, "Access decisions", "access-decisions")
        with denials_column:
            render_chart(denials, "Denial reasons", "denial-reasons")
        chart_downloads(key="audit_chart_downloads")


def render_simulator() -> None:
    """Initialize an Occugate session when needed and render the simulator tabs.

    Keep the chosen dataset and audit history in session state so widget
    interactions can rerun the interface using the same simulation.
    """
    st.title("Occugate")
    st.caption("Occupational health access-control simulator with fictional data")

    state = st.session_state
    if "dataset" not in state:
        api_key = mockaroo_api_key()
        if api_key:
            load_sample = partial(cached_mockaroo_sample, browser_cache_id())
            dataset = load_session_data(api_key, load_mockaroo=load_sample)
        else:
            dataset = load_session_data(None)
        state["simulation"] = Simulation(dataset.users, dataset.employees)
        state["dataset"] = dataset

    dataset = state["dataset"]
    users, employees = dataset.users, dataset.employees
    simulation = state["simulation"]

    if dataset.source == "mockaroo":
        st.badge(
            "Using live Mockaroo data",
            color="green",
            icon=":material/database:",
            help="This browser can reuse its Mockaroo sample for up to 12 hours.",
        )
    else:
        st.badge(
            "Using bundled demo data",
            color="red",
            icon=":material/database:",
            help=dataset.fallback_reason,
        )

    simulator_tab, analytics_tab = st.tabs(["Request simulator", "Analytics"])
    with simulator_tab:
        decision_slot = st.container()
        request_column, preset_column = st.columns(2)
        with request_column:
            requester_id = render_request_form(simulation, users, employees)
        with preset_column.container(border=True):
            st.subheader("Preset scenarios")
            st.selectbox(
                "Scenario",
                SCENARIOS,
                format_func=lambda scenario: scenario.label,
                key="preset",
            )
            st.button("Run scenario", on_click=run_preset, key="run_preset")
            if state.get("preset_error"):
                st.warning(state["preset_error"])
        with decision_slot:
            audit_log = render_decision(users[requester_id], employees)
        if audit_log is not None:
            render_audit_log(audit_log)

    with analytics_tab:
        render_analytics(simulation, users, employees)

    tooltip_placement(key="tooltip_placement")


def main() -> None:
    """Register the simulator and documentation pages."""
    st.set_page_config(
        page_title="Occugate", page_icon=":material/shield:", layout="wide"
    )
    st.html(NAVIGATION_STYLES)
    st.navigation(
        [
            st.Page(render_simulator, title="App", default=True),
            st.Page(
                render_documentation, title="Documentation", url_path="documentation"
            ),
        ],
        position="top",
    ).run()


if __name__ == "__main__":
    main()
