"""Data models for fictional users, resources, and access requests."""

from dataclasses import dataclass
from datetime import date
from enum import Enum


class Role(Enum):
    """Requester roles that determine the permitted resource and purpose."""

    EMPLOYEE = "employee"
    PHYSICIAN = "occupational_physician"
    EMPLOYER = "employer"
    MANAGER = "department_manager"
    DIRECTOR = "company_director"
    AUDITOR = "auditor"


class ResourceType(Enum):
    """Resources a requester can select for an access decision."""

    HEALTH_RECORD = "health_record"
    CERTIFICATE = "preventive_care_certificate"
    AUDIT_LOG = "audit_log"


class Purpose(Enum):
    """Reasons a requester can give for seeking access to a resource."""

    SELF_ACCESS = "self_access"
    OCCUPATIONAL_CARE = "occupational_care"
    ATTENDANCE_VERIFICATION = "attendance_verification"
    AUDIT_REVIEW = "audit_review"


class DecisionOutcome(Enum):
    """The policy engine's allow or deny outcome for a request."""

    ALLOW = "ALLOW"
    DENY = "DENY"


@dataclass(frozen=True)
class User:
    """A registered requester and their role-specific relationships.

    An employee requester links to their own employee ID. A physician's
    assignment is a set of employee IDs. Employers, managers, and directors
    have an organization, and managers also have a department.
    """

    user_id: str
    name: str
    role: Role
    employee_id: str | None = None
    organization_code: str | None = None
    assigned_employee_ids: frozenset[str] = frozenset()
    department_code: str | None = None


@dataclass(frozen=True)
class HealthRecord:
    """A fictional employee's diagnosis and clinical findings."""

    diagnosis: str
    findings: str


@dataclass(frozen=True)
class PreventiveCareCertificate:
    """A dated record of attendance at a preventive care appointment.

    The release flag controls whether a requester with the required role
    and organizational relationship may view the certificate.
    """

    certificate_date: date
    attended: bool
    released: bool


@dataclass(frozen=True)
class Employee:
    """An employee targeted by requests, with any available resource records.

    Legacy employee rows may omit the department. Their organization code
    still identifies the company for organization-level policy checks.
    """

    employee_id: str
    name: str
    organization_code: str
    health_record: HealthRecord | None = None
    certificate: PreventiveCareCertificate | None = None
    department_code: str | None = None


@dataclass(frozen=True)
class AccessRequest:
    """A request for one resource and purpose from a registered requester.

    The employee ID is required for health records and certificates. Use
    ``None`` for an audit review, which targets the whole session log.
    """

    requester_id: str
    resource: ResourceType
    purpose: Purpose
    employee_id: str | None = None


@dataclass(frozen=True)
class AccessDecision:
    """A policy outcome with a stable reason code and a display explanation.

    Presets and analytics use the reason code. The interface shows the
    explanation to the requester.
    """

    outcome: DecisionOutcome
    reason_code: str
    explanation: str
