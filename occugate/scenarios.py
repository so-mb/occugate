"""Find named demonstration requests and generate reproducible batches."""

from collections.abc import Mapping
from dataclasses import dataclass

import numpy as np

from .models import AccessRequest, Employee, Purpose, ResourceType, Role, User
from .policy import AccessControlEngine


@dataclass(frozen=True)
class Scenario:
    """A preset that matches a requester role, resource, purpose, and reason code.

    The reason code identifies the decision the preset is intended to show.
    The current dataset supplies the actual requester and target.
    """

    label: str
    role: Role
    resource: ResourceType
    purpose: Purpose
    reason_code: str


SCENARIOS = (
    Scenario(
        "Employee requests their own health record",
        Role.EMPLOYEE,
        ResourceType.HEALTH_RECORD,
        Purpose.SELF_ACCESS,
        "health_record_allowed",
    ),
    Scenario(
        "Physician requests an assigned employee's health record",
        Role.PHYSICIAN,
        ResourceType.HEALTH_RECORD,
        Purpose.OCCUPATIONAL_CARE,
        "health_record_allowed",
    ),
    Scenario(
        "Employer requests a released certificate",
        Role.EMPLOYER,
        ResourceType.CERTIFICATE,
        Purpose.ATTENDANCE_VERIFICATION,
        "certificate_allowed",
    ),
    Scenario(
        "Employer requests an unreleased certificate",
        Role.EMPLOYER,
        ResourceType.CERTIFICATE,
        Purpose.ATTENDANCE_VERIFICATION,
        "certificate_unreleased",
    ),
    Scenario(
        "Employer requests a certificate from another organization",
        Role.EMPLOYER,
        ResourceType.CERTIFICATE,
        Purpose.ATTENDANCE_VERIFICATION,
        "organization_mismatch",
    ),
    Scenario(
        "Employer requests an employee's health record",
        Role.EMPLOYER,
        ResourceType.HEALTH_RECORD,
        Purpose.OCCUPATIONAL_CARE,
        "resource_not_permitted",
    ),
    Scenario(
        "Manager requests a released certificate in their department",
        Role.MANAGER,
        ResourceType.CERTIFICATE,
        Purpose.ATTENDANCE_VERIFICATION,
        "certificate_allowed",
    ),
    Scenario(
        "Manager requests a certificate from another department",
        Role.MANAGER,
        ResourceType.CERTIFICATE,
        Purpose.ATTENDANCE_VERIFICATION,
        "department_mismatch",
    ),
    Scenario(
        "Director requests a released company certificate",
        Role.DIRECTOR,
        ResourceType.CERTIFICATE,
        Purpose.ATTENDANCE_VERIFICATION,
        "certificate_allowed",
    ),
    Scenario(
        "Auditor reviews the session log",
        Role.AUDITOR,
        ResourceType.AUDIT_LOG,
        Purpose.AUDIT_REVIEW,
        "audit_review_allowed",
    ),
)


def find_scenario_request(
    scenario: Scenario, users: Mapping[str, User], employees: Mapping[str, Employee]
) -> AccessRequest:
    """Return the first request whose policy decision matches the preset.

    Search in sorted ID order so a dataset yields a consistent example.
    Checking candidates leaves the audit trail untouched. Raise ``ValueError``
    if the dataset contains no matching request.
    """
    engine = AccessControlEngine(users, employees)
    employee_ids: tuple[str | None, ...] = (None,)
    if scenario.resource is not ResourceType.AUDIT_LOG:
        employee_ids = tuple(sorted(employees))

    for requester_id in sorted(users):
        if users[requester_id].role is not scenario.role:
            continue
        for employee_id in employee_ids:
            request = AccessRequest(
                requester_id, scenario.resource, scenario.purpose, employee_id
            )
            if engine.evaluate(request).reason_code == scenario.reason_code:
                return request

    raise ValueError(f'The current dataset has no match for "{scenario.label}".')


def generate_requests(
    users: Mapping[str, User],
    employees: Mapping[str, Employee],
    *,
    count: int,
    seed: int,
) -> list[AccessRequest]:
    """Generate requests from the active participants without submitting them.

    The same seed, count, and participant IDs yield the same request sequence.
    A zero count returns an empty list. A positive count requires requesters
    and can generate audit-only requests if the dataset has no employees.
    Raise ``ValueError`` for negative counts or missing required participants.
    """
    if count < 0:
        raise ValueError("The request count must be zero or greater.")
    if count == 0:
        return []
    if not users:
        raise ValueError("The current dataset has no requesters.")

    rng = np.random.default_rng(seed)
    requester_ids = tuple(sorted(users))
    employee_ids = tuple(sorted(employees))
    request_types = [(ResourceType.AUDIT_LOG, Purpose.AUDIT_REVIEW)]
    if employee_ids:
        request_types.extend(
            [
                (ResourceType.HEALTH_RECORD, Purpose.SELF_ACCESS),
                (ResourceType.HEALTH_RECORD, Purpose.OCCUPATIONAL_CARE),
                (ResourceType.CERTIFICATE, Purpose.ATTENDANCE_VERIFICATION),
            ]
        )

    requests = []
    for _ in range(count):
        requester_id = requester_ids[rng.integers(len(requester_ids))]
        resource, purpose = request_types[rng.integers(len(request_types))]
        employee_id = None
        if resource is not ResourceType.AUDIT_LOG:
            employee_id = employee_ids[rng.integers(len(employee_ids))]
        requests.append(AccessRequest(requester_id, resource, purpose, employee_id))

    return requests
