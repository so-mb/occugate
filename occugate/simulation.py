"""Submit access requests and keep an in-memory audit trail."""

import csv
from collections.abc import Mapping
from dataclasses import asdict, dataclass, fields
from datetime import datetime, timezone
from io import StringIO
from typing import TYPE_CHECKING

from .models import (
    AccessDecision,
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
from .policy import AccessControlEngine

if TYPE_CHECKING:
    from .analytics import AuditSummary


@dataclass(frozen=True)
class AuditEntry:
    """A timestamped record of request metadata and the resulting decision.

    Timestamps are ISO 8601 strings in UTC. Unrecognized IDs and choices
    are recorded as ``None``. Clinical fields belong to the requested payload.
    """

    timestamp: str
    requester_id: str | None
    requester_role: str | None
    employee_id: str | None
    resource: str | None
    purpose: str | None
    outcome: str
    reason_code: str
    explanation: str


@dataclass(frozen=True)
class AuditLog:
    """An audit snapshot with entries in submission order."""

    entries: tuple[AuditEntry, ...]

    def to_csv(self) -> str:
        """Serialize the snapshot as CSV with a header in audit field order."""
        with StringIO(newline="") as output:
            writer = csv.DictWriter(
                output, [field.name for field in fields(AuditEntry)]
            )
            writer.writeheader()
            writer.writerows(asdict(entry) for entry in self.entries)
            return output.getvalue()


@dataclass(frozen=True)
class SubmissionResult:
    """A decision and the resource made available by an approved request."""

    decision: AccessDecision
    payload: HealthRecord | PreventiveCareCertificate | AuditLog | None = None


class Simulation:
    """Run requests against one dataset and retain that session's audit history."""

    def __init__(self, users: Mapping[str, User], employees: Mapping[str, Employee]):
        """Copy the participant mappings and start with an empty audit trail."""
        self._users = dict(users)
        self._employees = dict(employees)
        self._engine = AccessControlEngine(self._users, self._employees)
        self._audit_entries: list[AuditEntry] = []

    def submit(self, request: AccessRequest) -> SubmissionResult:
        """Evaluate a request and append exactly one audit entry for the attempt.

        Return a payload only for allowed requests. An approved audit review
        returns a snapshot that includes the audit review itself.
        """
        decision = self._engine.evaluate(request)
        self._record_attempt(request, decision)

        if decision.outcome is not DecisionOutcome.ALLOW:
            return SubmissionResult(decision)

        if request.resource is ResourceType.AUDIT_LOG:
            return SubmissionResult(decision, AuditLog(tuple(self._audit_entries)))

        # An allowed employee resource always has a target in the dataset.
        assert request.employee_id is not None
        employee = self._employees[request.employee_id]
        if request.resource is ResourceType.CERTIFICATE:
            return SubmissionResult(decision, employee.certificate)
        return SubmissionResult(decision, employee.health_record)

    def summarize_audit(self) -> "AuditSummary":
        """Return outcome and denial-reason counts for the current audit trail."""
        from .analytics import summarize_audit

        return summarize_audit(tuple(self._audit_entries))

    def _record_attempt(self, request: AccessRequest, decision: AccessDecision) -> None:
        """Append a UTC audit entry using registered IDs and recognized choices."""
        # Keep audit metadata limited to registered IDs and recognized choices.
        requester = None
        if isinstance(request.requester_id, str):
            requester = self._users.get(request.requester_id)

        requester_role = None
        if requester is not None and isinstance(requester.role, Role):
            requester_role = requester.role.value

        employee_id = request.employee_id
        if not isinstance(employee_id, str) or employee_id not in self._employees:
            employee_id = None

        entry = AuditEntry(
            timestamp=datetime.now(timezone.utc).isoformat(),
            requester_id=requester.user_id if requester is not None else None,
            requester_role=requester_role,
            employee_id=employee_id,
            resource=(
                request.resource.value
                if isinstance(request.resource, ResourceType)
                else None
            ),
            purpose=(
                request.purpose.value if isinstance(request.purpose, Purpose) else None
            ),
            outcome=decision.outcome.value,
            reason_code=decision.reason_code,
            explanation=decision.explanation,
        )
        self._audit_entries.append(entry)
