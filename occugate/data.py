"""Load synthetic employee data and build the simulation's local accounts."""

import json
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path
from typing import Literal

import requests
from requests.exceptions import JSONDecodeError, RequestException, Timeout

from .models import Employee, HealthRecord, PreventiveCareCertificate, Role, User


DEMO_DATA_PATH = Path(__file__).resolve().parent.parent / "data" / "demo.json"
MOCKAROO_URL = "https://api.mockaroo.com/api/generate.json"
EMPLOYEES_PER_DEPARTMENT = 25
MOCKAROO_REQUESTER_ROWS = 7
MOCKAROO_FIELDS = [
    {"name": "employee_id", "type": "Row Number", "formula": 'concat("E-", this)'},
    {"name": "name", "type": "Full Name"},
    {"name": "organization_code", "type": "Custom List", "values": ["ORG-A"]},
    {
        "name": "department_code",
        "type": "Row Number",
        "formula": f'if this <= {EMPLOYEES_PER_DEPARTMENT} then "DEPT-A" else "DEPT-B" end',
    },
    {
        "name": "certificate_date",
        "type": "Datetime",
        "min": "1/1/2026",
        "max": "12/31/2026",
        "format": "%Y-%m-%d",
    },
    {"name": "certificate_released", "type": "Boolean"},
]

# Fictional cases used to populate the demo health records locally.
DEMO_HEALTH_RECORDS = (
    HealthRecord(
        "Noise-induced hearing loss",
        "Audiometry shows a bilateral notch at 4 kHz after several years of regular machinery noise exposure. Ear canals are clear on examination.",
    ),
    HealthRecord(
        "Irritant contact dermatitis",
        "Both hands show dry, red patches and shallow fissures. Symptoms flare after shifts with frequent handwashing and settle on days away from work.",
    ),
    HealthRecord(
        "Carpal tunnel syndrome",
        "The employee reports waking with numbness in the thumb, index, and middle fingers. Sustained wrist flexion reproduces the tingling.",
    ),
    HealthRecord(
        "Lumbar muscle strain",
        "Localized lower-back tenderness and reduced forward bending after lifting boxes. Leg strength and sensation are intact.",
    ),
    HealthRecord(
        "Work-related asthma",
        "Cough and wheeze recur during dusty shifts. Serial peak flow readings are lower on workdays and improve on days away from the workplace.",
    ),
    HealthRecord(
        "Lateral epicondylitis",
        "Tenderness over the outside of the right elbow. Gripping tools and resisted wrist extension reproduce the pain.",
    ),
    HealthRecord(
        "Rotator cuff tendinopathy",
        "Shoulder pain with overhead reaching and resisted external rotation. Passive movement is preserved.",
    ),
    HealthRecord(
        "De Quervain tenosynovitis",
        "Tenderness and mild swelling at the thumb side of the wrist. Repeated pinching and lifting with the thumb reproduce the pain.",
    ),
    HealthRecord(
        "Allergic contact dermatitis",
        "An itchy rash appeared on both wrists after handling uncured epoxy. The employee reports that it recurs on days they mix resin.",
    ),
    HealthRecord(
        "Hand-arm vibration syndrome",
        "The employee regularly uses powered grinders and reports tingling in several fingertips. The fingers sometimes turn pale when working in the cold.",
    ),
    HealthRecord(
        "Dry eye symptoms",
        "The employee reports gritty, burning eyes after long stretches of screen work. Symptoms ease during breaks away from the screen.",
    ),
    HealthRecord(
        "Voice strain",
        "The employee reports hoarseness and vocal fatigue after consecutive days of leading training sessions. Their voice improves after a weekend away from work.",
    ),
)


@dataclass(frozen=True)
class SessionData:
    """The active dataset, with users and employees indexed by their IDs.

    The source identifies the data actually loaded. A fallback reason, when
    present, explains why the bundled dataset was selected.
    """

    users: dict[str, User]
    employees: dict[str, Employee]
    source: Literal["mockaroo", "bundled"]
    fallback_reason: str | None = None


class MockarooRequestError(Exception):
    """A Mockaroo request failure with a reason safe to display in the app."""


def load_mockaroo_data(api_key: str) -> SessionData:
    """Fetch employee rows and a final block of names for other requesters.

    Build the policy relationships and fictional health records locally. The
    final rows supply display names for the non-employee requester accounts.
    Raise ``MockarooRequestError`` for request failures and ``ValueError``
    for data that cannot be used to build the sample.
    """
    rows = _fetch_mockaroo_rows(api_key)
    if not isinstance(rows, list) or len(rows) <= MOCKAROO_REQUESTER_ROWS:
        raise ValueError("Missing employee or requester rows.")
    users, employees = build_demo_data(rows[:-MOCKAROO_REQUESTER_ROWS])
    names = []
    for row in rows[-MOCKAROO_REQUESTER_ROWS:]:
        if not isinstance(row, dict):
            raise ValueError("Invalid requester row.")
        names.append(_required_text(row, "name"))
    requesters = [user for user in users.values() if user.role is not Role.EMPLOYEE]
    if len(requesters) > len(names):
        raise ValueError("Too few requester names.")
    for user, name in zip(requesters, names):
        users[user.user_id] = replace(user, name=name)
    return SessionData(users, employees, "mockaroo")


def load_session_data(
    api_key: str | None,
    *,
    load_mockaroo: Callable[[str], SessionData] = load_mockaroo_data,
) -> SessionData:
    """Choose a single dataset and report the source that was loaded.

    Call the supplied loader once when a key is available. The caller can
    supply a cached loader. A missing key, failed request, or invalid sample
    selects the bundled dataset with a reason suitable for the status tooltip.
    """
    key = (api_key or "").strip()
    if key:
        try:
            return load_mockaroo(key)
        except MockarooRequestError as error:
            reason = str(error)
        except ValueError:
            reason = "Mockaroo returned invalid employee data."
    else:
        reason = "Mockaroo API key missing."

    users, employees = load_demo_data()
    return SessionData(users, employees, "bundled", reason)


def _fetch_mockaroo_rows(api_key: str) -> object:
    """Request a JSON sample and map provider failures to display-safe reasons.

    Send the key in the request header and return the decoded body for
    separate validation of the rows.
    """
    try:
        response = requests.post(
            MOCKAROO_URL,
            params={
                "count": 2 * EMPLOYEES_PER_DEPARTMENT + MOCKAROO_REQUESTER_ROWS,
                "array": "true",
            },
            headers={"X-API-Key": api_key},
            json=MOCKAROO_FIELDS,
            timeout=5,
            allow_redirects=False,
        )
    except Timeout as error:
        raise MockarooRequestError("Mockaroo request timed out.") from error
    except RequestException as error:
        raise MockarooRequestError("Could not reach Mockaroo.") from error

    status = response.status_code
    if status == 429:
        raise MockarooRequestError("Mockaroo rate limit reached.")

    try:
        rows = response.json()
    except JSONDecodeError:
        rows = None

    # Mockaroo can also report a quota or key error in its JSON response.
    provider_error = rows.get("error") if isinstance(rows, dict) else None
    if isinstance(provider_error, str):
        message = provider_error.casefold()
        if any(
            term in message
            for term in ("rate limit", "limited", "daily limit", "quota")
        ):
            raise MockarooRequestError("Mockaroo rate limit reached.")
        if "invalid api key" in message:
            raise MockarooRequestError("Mockaroo rejected the API key.")

    if status in (401, 403):
        raise MockarooRequestError("Mockaroo rejected the API key.")
    if status != 200:
        raise MockarooRequestError(f"Mockaroo request failed (HTTP {status}).")

    return rows


def load_demo_data(
    path: str | Path = DEMO_DATA_PATH,
) -> tuple[dict[str, User], dict[str, Employee]]:
    """Read local employee rows and return the demo users and employees by ID.

    File, JSON decoding, and row validation errors propagate to the caller.
    """
    with Path(path).open(encoding="utf-8") as file:
        rows = json.load(file)
    return build_demo_data(rows)


def build_demo_data(rows: object) -> tuple[dict[str, User], dict[str, Employee]]:
    """Build user and employee mappings from a list of employee row objects.

    Assign a fictional health record to each employee in row order and
    derive requester accounts from the resulting company structure. Raise
    ``ValueError`` for invalid input or duplicate employee IDs.
    """
    if not isinstance(rows, list) or not rows:
        raise ValueError("Expected a non-empty list of employee rows.")

    employees = {}
    for row_number, row in enumerate(rows, start=1):
        if not isinstance(row, dict):
            raise ValueError(f"Employee row {row_number} must be a JSON object.")
        health_record = DEMO_HEALTH_RECORDS[(row_number - 1) % len(DEMO_HEALTH_RECORDS)]
        try:
            employee = _parse_employee(row, health_record)
        except ValueError as error:
            raise ValueError(f"Invalid employee row {row_number}. {error}") from error
        if employee.employee_id in employees:
            raise ValueError(
                f"Employee row {row_number} repeats employee ID {employee.employee_id!r}."
            )
        employees[employee.employee_id] = employee

    return _build_users(employees), employees


def _required_text(row: dict[str, object], field: str) -> str:
    """Return a trimmed string field or raise ``ValueError`` if it is blank or invalid."""
    value = row.get(field)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a non-empty string.")
    return value.strip()


def _parse_employee(row: dict[str, object], health_record: HealthRecord) -> Employee:
    """Build an employee and certificate from a row and a local health record.

    Accept an omitted department for legacy data. Require a canonical
    ISO date and a JSON boolean for the certificate release flag.
    """
    employee_id = _required_text(row, "employee_id")
    name = _required_text(row, "name")
    organization_code = _required_text(row, "organization_code")
    department_code = None
    if "department_code" in row:
        department_code = _required_text(row, "department_code")
    date_text = _required_text(row, "certificate_date")
    try:
        certificate_date = date.fromisoformat(date_text)
    except ValueError as error:
        raise ValueError("certificate_date must be a valid YYYY-MM-DD date.") from error
    if certificate_date.isoformat() != date_text:
        raise ValueError("certificate_date must use YYYY-MM-DD format.")

    released = row.get("certificate_released")
    if not isinstance(released, bool):
        raise ValueError("certificate_released must be a JSON boolean.")

    return Employee(
        employee_id=employee_id,
        name=name,
        organization_code=organization_code,
        department_code=department_code,
        health_record=health_record,
        certificate=PreventiveCareCertificate(
            certificate_date, attended=True, released=released
        ),
    )


def _build_users(employees: dict[str, Employee]) -> dict[str, User]:
    """Derive demo requester accounts and access scopes from the employee roster.

    Create accounts for self-access, the company hierarchy, occupational
    care, and auditing. Scope the physician assignment and add an outside
    employer where needed to support the demonstration scenarios.
    """
    users = {}
    departments_by_organization: dict[str, set[str]] = {}
    for employee in employees.values():
        user_id = f"employee-{employee.employee_id}"
        users[user_id] = User(
            user_id, employee.name, Role.EMPLOYEE, employee_id=employee.employee_id
        )
        departments = departments_by_organization.setdefault(
            employee.organization_code, set()
        )
        if employee.department_code is not None:
            departments.add(employee.department_code)

    employer_names = ("Elena Rivera", "Morgan Bell")
    manager_names = ("Maya Ortiz", "Daniel Brooks")
    director_names = ("Jordan Lee", "Samira Patel")
    manager_number = 1
    organizations = sorted(departments_by_organization.items())
    for index, (organization, departments) in enumerate(organizations):
        user_id = f"employer-{organization}"
        users[user_id] = User(
            user_id,
            employer_names[index % len(employer_names)],
            Role.EMPLOYER,
            organization_code=organization,
        )
        for department in sorted(departments):
            user_id = f"manager-{manager_number}"
            users[user_id] = User(
                user_id,
                manager_names[(manager_number - 1) % len(manager_names)],
                Role.MANAGER,
                organization_code=organization,
                department_code=department,
            )
            manager_number += 1
        if departments:
            user_id = f"director-{organization}"
            users[user_id] = User(
                user_id,
                director_names[index % len(director_names)],
                Role.DIRECTOR,
                organization_code=organization,
            )

    # Scope the demo physician so the sample can show assigned and unassigned employees.
    physician_organization = min(departments_by_organization)
    physician_department = min(
        departments_by_organization[physician_organization], default=None
    )
    if len(departments_by_organization) == 1 and physician_department is not None:
        # A requester from outside the company keeps the cross-organization preset available.
        users["external-employer"] = User(
            "external-employer",
            "Casey Morgan",
            Role.EMPLOYER,
            organization_code=f"{physician_organization}-EXTERNAL",
        )

    assigned_employees = frozenset(
        employee.employee_id
        for employee in employees.values()
        if employee.organization_code == physician_organization
        and (
            physician_department is None
            or employee.department_code == physician_department
        )
    )
    users["physician-1"] = User(
        "physician-1",
        "Dr. Avery Day",
        Role.PHYSICIAN,
        assigned_employee_ids=assigned_employees,
    )
    users["auditor-1"] = User("auditor-1", "Quinn Moss", Role.AUDITOR)
    return users
