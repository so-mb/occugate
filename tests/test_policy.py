"""Verify role, purpose, relationship, and release rules in the policy engine."""

import unittest
from dataclasses import replace
from datetime import date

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
from occugate.policy import AccessControlEngine


class AccessControlEngineTests(unittest.TestCase):
    """Check outcomes and reason codes independently of audit recording."""

    def setUp(self):
        """Set up each role and targets in the same or different company scopes."""
        record = HealthRecord("Synthetic diagnosis", "Synthetic findings")
        self.certificate = PreventiveCareCertificate(
            date(2026, 9, 15), attended=True, released=True
        )
        self.employee = Employee(
            "E1",
            "Taylor Moon",
            "ORG-A",
            record,
            self.certificate,
            department_code="DEPT-A",
        )
        other_employee = Employee(
            "E2",
            "Jordan Vale",
            "ORG-B",
            record,
            self.certificate,
            department_code="DEPT-A",
        )
        other_department = Employee(
            "E3",
            "Sam Cruz",
            "ORG-A",
            record,
            self.certificate,
            department_code="DEPT-B",
        )
        self.users = {
            "U1": User("U1", "Taylor Moon", Role.EMPLOYEE, employee_id="E1"),
            "P1": User(
                "P1",
                "Avery Day",
                Role.PHYSICIAN,
                assigned_employee_ids=frozenset({"E1"}),
            ),
            "M1": User("M1", "Casey Lake", Role.EMPLOYER, organization_code="ORG-A"),
            "G1": User(
                "G1",
                "Department manager",
                Role.MANAGER,
                organization_code="ORG-A",
                department_code="DEPT-A",
            ),
            "D1": User(
                "D1", "Company director", Role.DIRECTOR, organization_code="ORG-A"
            ),
            "A1": User("A1", "Quinn Moss", Role.AUDITOR),
        }
        self.employees = {
            "E1": self.employee,
            "E2": other_employee,
            "E3": other_department,
        }
        self.engine = AccessControlEngine(self.users, self.employees)
        self.self_access = AccessRequest(
            "U1", ResourceType.HEALTH_RECORD, Purpose.SELF_ACCESS, "E1"
        )
        self.physician_access = AccessRequest(
            "P1", ResourceType.HEALTH_RECORD, Purpose.OCCUPATIONAL_CARE, "E1"
        )
        self.certificate_access = AccessRequest(
            "M1", ResourceType.CERTIFICATE, Purpose.ATTENDANCE_VERIFICATION, "E1"
        )
        self.audit_access = AccessRequest(
            "A1", ResourceType.AUDIT_LOG, Purpose.AUDIT_REVIEW
        )

    def test_role_allow_rules(self):
        """Exercise a permitted request for each role, including cross-department review."""
        cases = (
            (self.self_access, "health_record_allowed"),
            (self.physician_access, "health_record_allowed"),
            (self.certificate_access, "certificate_allowed"),
            (
                replace(self.certificate_access, requester_id="G1"),
                "certificate_allowed",
            ),
            (
                replace(self.certificate_access, requester_id="D1"),
                "certificate_allowed",
            ),
            (
                replace(self.certificate_access, requester_id="D1", employee_id="E3"),
                "certificate_allowed",
            ),
            (self.audit_access, "audit_review_allowed"),
        )
        for request, reason_code in cases:
            with self.subTest(request=request):
                decision = self.engine.evaluate(request)
                self.assertEqual(decision.outcome, DecisionOutcome.ALLOW)
                self.assertEqual(decision.reason_code, reason_code)
                self.assertTrue(decision.explanation)

    def test_employee_cannot_access_another_employees_record(self):
        """Change the target of an otherwise valid self-access request."""
        request = replace(self.self_access, employee_id="E2")
        self.assert_denied(request, "employee_mismatch")

    def test_physician_cannot_access_an_unassigned_employees_record(self):
        """Keep the clinical purpose and replace the target with an unassigned employee."""
        request = replace(self.physician_access, employee_id="E2")
        self.assert_denied(request, "physician_not_assigned")

    def test_employer_cannot_access_a_certificate_from_another_organization(self):
        """Check that release alone gives an employer no access outside their company."""
        request = replace(self.certificate_access, employee_id="E2")
        self.assert_denied(request, "organization_mismatch")

    def test_hierarchy_respects_department_and_organization_boundaries(self):
        """Distinguish a department mismatch from an organization mismatch."""
        cases = (
            ("G1", "E3", "department_mismatch"),
            ("G1", "E2", "organization_mismatch"),
            ("D1", "E2", "organization_mismatch"),
        )
        for requester_id, employee_id, reason_code in cases:
            with self.subTest(requester_id=requester_id, employee_id=employee_id):
                self.assert_denied(
                    replace(
                        self.certificate_access,
                        requester_id=requester_id,
                        employee_id=employee_id,
                    ),
                    reason_code,
                )

    def test_managers_and_directors_require_released_certificates(self):
        """Deny both hierarchy roles when the target is in scope but release is pending."""
        employee = replace(
            self.employee, certificate=replace(self.certificate, released=False)
        )
        engine = AccessControlEngine(self.users, {"E1": employee})
        for requester_id in ("G1", "D1"):
            with self.subTest(requester_id=requester_id):
                request = replace(self.certificate_access, requester_id=requester_id)
                decision = engine.evaluate(request)
                self.assertEqual(decision.outcome, DecisionOutcome.DENY)
                self.assertEqual(decision.reason_code, "certificate_unreleased")

    def test_manager_requires_a_department_even_for_a_legacy_employee(self):
        """Treat two missing department codes as insufficient for manager access."""
        manager = replace(self.users["G1"], department_code=None)
        employee = replace(self.employee, department_code=None)
        engine = AccessControlEngine({"G1": manager}, {"E1": employee})
        request = replace(self.certificate_access, requester_id="G1")

        decision = engine.evaluate(request)
        self.assertEqual(decision.outcome, DecisionOutcome.DENY)
        self.assertEqual(decision.reason_code, "department_mismatch")

    def test_certificate_release_changes_the_decision(self):
        """Require a true boolean release flag even if a string value is truthy."""
        cases = (
            (True, DecisionOutcome.ALLOW, "certificate_allowed"),
            (False, DecisionOutcome.DENY, "certificate_unreleased"),
            ("false", DecisionOutcome.DENY, "certificate_unreleased"),
        )
        for release_status, outcome, reason_code in cases:
            with self.subTest(release_status=release_status):
                certificate = replace(self.certificate, released=release_status)
                employee = replace(self.employee, certificate=certificate)
                engine = AccessControlEngine(self.users, {"E1": employee})
                decision = engine.evaluate(self.certificate_access)
                self.assertEqual(decision.outcome, outcome)
                self.assertEqual(decision.reason_code, reason_code)

    def test_nonclinical_roles_cannot_access_health_records(self):
        """Reject health record requests by managerial, employer, and audit roles."""
        for requester_id in ("M1", "G1", "D1", "A1"):
            with self.subTest(requester_id=requester_id):
                request = replace(self.self_access, requester_id=requester_id)
                self.assert_denied(request, "resource_not_permitted")

    def test_only_auditor_can_access_the_audit_log(self):
        """Check that the audit purpose alone grants no session-log access."""
        for requester_id in ("U1", "P1", "M1", "G1", "D1"):
            with self.subTest(requester_id=requester_id):
                request = replace(self.audit_access, requester_id=requester_id)
                self.assert_denied(request, "resource_not_permitted")

    def test_each_role_requires_its_permitted_purpose(self):
        """Keep each role's permitted resource while changing the access purpose."""
        cases = (
            (self.self_access, Purpose.OCCUPATIONAL_CARE),
            (self.physician_access, Purpose.SELF_ACCESS),
            (self.certificate_access, Purpose.SELF_ACCESS),
            (replace(self.certificate_access, requester_id="G1"), Purpose.SELF_ACCESS),
            (replace(self.certificate_access, requester_id="D1"), Purpose.SELF_ACCESS),
            (self.audit_access, Purpose.SELF_ACCESS),
        )
        for request, purpose in cases:
            with self.subTest(request=request):
                self.assert_denied(
                    replace(request, purpose=purpose), "purpose_not_permitted"
                )

    def test_audit_review_rejects_an_employee_target(self):
        """Require a session-level target even for a properly authorized auditor."""
        request = replace(self.audit_access, employee_id="E1")
        self.assert_denied(request, "unexpected_employee_id")

    def test_invalid_requests_are_denied(self):
        """Check distinct reasons for unsupported choices and malformed or unknown IDs."""
        cases = (
            (replace(self.self_access, resource="unknown"), "invalid_resource"),
            (replace(self.self_access, resource=None), "invalid_resource"),
            (replace(self.self_access, purpose="unknown"), "invalid_purpose"),
            (replace(self.self_access, requester_id=""), "invalid_requester_id"),
            (replace(self.self_access, requester_id="unknown"), "unknown_requester"),
            (replace(self.self_access, employee_id=None), "invalid_employee_id"),
            (replace(self.self_access, employee_id="unknown"), "unknown_employee"),
        )
        for request, reason_code in cases:
            with self.subTest(request=request):
                self.assert_denied(request, reason_code)

    def test_missing_resources_are_denied_for_otherwise_authorized_requests(self):
        """Report missing resources after valid role, purpose, and relationship checks."""
        employee = replace(self.employee, health_record=None, certificate=None)
        engine = AccessControlEngine(self.users, {"E1": employee})

        for request in (
            self.self_access,
            self.physician_access,
            self.certificate_access,
        ):
            with self.subTest(request=request):
                decision = engine.evaluate(request)
                self.assertEqual(decision.outcome, DecisionOutcome.DENY)
                self.assertEqual(decision.reason_code, "resource_missing")

    def test_restricted_decisions_do_not_reveal_resource_existence(self):
        """Compare restricted decisions before and after removing the resources."""
        employees_without_resources = {
            key: replace(employee, health_record=None, certificate=None)
            for key, employee in self.employees.items()
        }
        engine = AccessControlEngine(self.users, employees_without_resources)
        cases = (
            replace(self.self_access, requester_id="M1"),
            replace(self.self_access, employee_id="E2"),
            replace(self.physician_access, employee_id="E2"),
            replace(self.certificate_access, employee_id="E2"),
            replace(self.certificate_access, requester_id="G1", employee_id="E3"),
            replace(self.certificate_access, purpose=Purpose.SELF_ACCESS),
        )
        for request in cases:
            with self.subTest(request=request):
                decision = self.engine.evaluate(request)
                self.assertEqual(decision.outcome, DecisionOutcome.DENY)
                self.assertEqual(decision, engine.evaluate(request))

    def assert_denied(self, request, reason_code):
        """Check the denial outcome, exact reason code, and display explanation."""
        decision = self.engine.evaluate(request)
        self.assertEqual(decision.outcome, DecisionOutcome.DENY)
        self.assertEqual(decision.reason_code, reason_code)
        self.assertTrue(decision.explanation)
