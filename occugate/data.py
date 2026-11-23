"""Load synthetic employee data and build the simulation's local accounts."""

import json
from datetime import date
from pathlib import Path
from .models import Employee, HealthRecord, PreventiveCareCertificate, Role, User


DEMO_DATA_PATH = Path(__file__).resolve().parent.parent / "data" / "demo.json"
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
