"""Evaluate access requests under the fictional Occugate policy."""

from collections.abc import Mapping

from .models import (
    AccessDecision,
    AccessRequest,
    DecisionOutcome,
    Employee,
    Purpose,
    ResourceType,
    Role,
    User,
)


# Each role has one permitted resource and purpose in this simulation.
_ROLE_RULES = {
    Role.EMPLOYEE: (ResourceType.HEALTH_RECORD, Purpose.SELF_ACCESS),
    Role.PHYSICIAN: (ResourceType.HEALTH_RECORD, Purpose.OCCUPATIONAL_CARE),
    Role.EMPLOYER: (ResourceType.CERTIFICATE, Purpose.ATTENDANCE_VERIFICATION),
    Role.MANAGER: (ResourceType.CERTIFICATE, Purpose.ATTENDANCE_VERIFICATION),
    Role.DIRECTOR: (ResourceType.CERTIFICATE, Purpose.ATTENDANCE_VERIFICATION),
    Role.AUDITOR: (ResourceType.AUDIT_LOG, Purpose.AUDIT_REVIEW),
}


def _deny(reason_code: str, explanation: str) -> AccessDecision:
    """Build a denial with a stable reason code and a user-facing explanation."""
    return AccessDecision(DecisionOutcome.DENY, reason_code, explanation)


class AccessControlEngine:
    """Decide which fictional requesters may access each type of resource."""

    def __init__(self, users: Mapping[str, User], employees: Mapping[str, Employee]):
        """Store the user and employee mappings for request lookups by ID."""
        self._users = users
        self._employees = employees

    def evaluate(self, request: AccessRequest) -> AccessDecision:
        """Return the decision and the reason for the first applicable rule.

        Validate the request and its role, resource, and purpose before
        looking up the target employee. Resource-specific checks enforce
        the requester's relationship to the employee before checking whether
        the record exists. Audit requests apply to the session as a whole.
        """
        if not isinstance(request.resource, ResourceType):
            return _deny("invalid_resource", "Choose a supported resource type.")
        if not isinstance(request.purpose, Purpose):
            return _deny("invalid_purpose", "Choose a supported access purpose.")
        if (
            not isinstance(request.requester_id, str)
            or not request.requester_id.strip()
        ):
            return _deny("invalid_requester_id", "Provide a valid requester ID.")

        requester = self._users.get(request.requester_id)
        if requester is None:
            return _deny("unknown_requester", "The requester ID is unrecognized.")

        rule = _ROLE_RULES.get(requester.role)
        if rule is None:
            return _deny("unsupported_role", "This role has no access rules.")

        allowed_resource, allowed_purpose = rule
        if request.resource is not allowed_resource:
            return _deny(
                "resource_not_permitted", "This role cannot access that resource type."
            )
        if request.purpose is not allowed_purpose:
            return _deny(
                "purpose_not_permitted",
                "This role requires a different access purpose.",
            )

        if request.resource is ResourceType.AUDIT_LOG:
            if request.employee_id is not None:
                return _deny(
                    "unexpected_employee_id", "Audit review applies to the session log."
                )
            return AccessDecision(
                DecisionOutcome.ALLOW,
                "audit_review_allowed",
                "An auditor may inspect the session log for audit review.",
            )

        if not isinstance(request.employee_id, str) or not request.employee_id.strip():
            return _deny(
                "invalid_employee_id", "This resource requires a valid employee ID."
            )
        employee = self._employees.get(request.employee_id)
        if employee is None:
            return _deny("unknown_employee", "The employee ID is unrecognized.")

        if request.resource is ResourceType.CERTIFICATE:
            return self._evaluate_certificate(requester, employee)

        return self._evaluate_health_record(requester, employee)

    def _evaluate_health_record(
        self, requester: User, employee: Employee
    ) -> AccessDecision:
        """Require self-access or a physician assignment before checking the record.

        The caller has already checked the role's permitted resource and purpose.
        """
        if requester.role is Role.EMPLOYEE:
            if requester.employee_id != employee.employee_id:
                return _deny(
                    "employee_mismatch",
                    "Employees may only view their own health record.",
                )
            explanation = (
                "The employee may view their own health record for self-access."
            )
        else:
            if employee.employee_id not in requester.assigned_employee_ids:
                return _deny(
                    "physician_not_assigned",
                    "The physician must be assigned to this employee.",
                )
            explanation = "The assigned physician may view the health record for occupational care."

        if employee.health_record is None:
            return _deny(
                "resource_missing", "The requested health record is unavailable."
            )
        return AccessDecision(
            DecisionOutcome.ALLOW, "health_record_allowed", explanation
        )

    def _evaluate_certificate(
        self, requester: User, employee: Employee
    ) -> AccessDecision:
        """Require a shared organization and a released certificate.

        Managers must also share the employee's department. Check both
        relationships before inspecting the certificate.
        """
        organization_code = requester.organization_code
        if (
            not organization_code
            or not organization_code.strip()
            or organization_code != employee.organization_code
        ):
            return _deny(
                "organization_mismatch",
                "The requester and employee must share an organization.",
            )

        scope = "organization"
        if requester.role is Role.MANAGER:
            department = requester.department_code
            if (
                not department
                or not department.strip()
                or department != employee.department_code
            ):
                return _deny(
                    "department_mismatch",
                    "Managers may only view certificates for employees in their own department.",
                )
            scope = "department"

        certificate = employee.certificate
        if certificate is None:
            return _deny(
                "resource_missing", "The requested certificate is unavailable."
            )
        if certificate.released is not True:
            return _deny(
                "certificate_unreleased",
                "The certificate must be released before access is allowed.",
            )

        return AccessDecision(
            DecisionOutcome.ALLOW,
            "certificate_allowed",
            f"The certificate is released and the employee is in the requester's {scope}.",
        )
