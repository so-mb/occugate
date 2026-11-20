"""Verify submission payloads, audit history, and snapshot export behavior."""

import csv
import unittest
from dataclasses import replace
from datetime import date, datetime, timedelta
from io import StringIO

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
from occugate.simulation import AuditLog, Simulation


class SimulationTests(unittest.TestCase):
    """Exercise end-to-end submissions with a small synthetic roster."""

    def setUp(self):
        """Prepare one employee, two resource records, and authorized requests."""
        self.record = HealthRecord("Synthetic diagnosis", "Synthetic clinical findings")
        self.certificate = PreventiveCareCertificate(
            date(2026, 9, 15), attended=True, released=True
        )
        self.users = {
            "U1": User("U1", "Taylor Moon", Role.EMPLOYEE, employee_id="E1"),
            "M1": User("M1", "Casey Lake", Role.EMPLOYER, organization_code="ORG-A"),
            "A1": User("A1", "Quinn Moss", Role.AUDITOR),
        }
        self.employees = {
            "E1": Employee("E1", "Taylor Moon", "ORG-A", self.record, self.certificate)
        }
        self.simulation = Simulation(self.users, self.employees)
        self.record_request = AccessRequest(
            "U1", ResourceType.HEALTH_RECORD, Purpose.SELF_ACCESS, "E1"
        )
        self.certificate_request = AccessRequest(
            "M1", ResourceType.CERTIFICATE, Purpose.ATTENDANCE_VERIFICATION, "E1"
        )
        self.audit_request = AccessRequest(
            "A1", ResourceType.AUDIT_LOG, Purpose.AUDIT_REVIEW
        )

    def test_allowed_requests_return_the_requested_resource(self):
        """Compare the returned health record and certificate with their fixtures."""
        for request, expected_payload in (
            (self.record_request, self.record),
            (self.certificate_request, self.certificate),
        ):
            with self.subTest(request=request):
                result = self.simulation.submit(request)
                self.assertEqual(result.decision.outcome, DecisionOutcome.ALLOW)
                self.assertEqual(result.payload, expected_payload)

    def test_denied_clinical_request_has_no_payload(self):
        """Verify that an employer's denied health record request yields only a decision."""
        request = replace(self.record_request, requester_id="M1")
        result = self.simulation.submit(request)

        self.assertEqual(result.decision.outcome, DecisionOutcome.DENY)
        self.assertEqual(result.decision.reason_code, "resource_not_permitted")
        self.assertIsNone(result.payload)

    def test_denied_audit_requests_have_no_snapshot_to_export(self):
        """Check rejected audit requests with an invalid requester, purpose, or target."""
        cases = (
            replace(self.audit_request, requester_id="M1"),
            replace(self.audit_request, purpose=Purpose.SELF_ACCESS),
            replace(self.audit_request, employee_id="E1"),
        )
        for request in cases:
            with self.subTest(request=request):
                result = self.simulation.submit(request)
                self.assertEqual(result.decision.outcome, DecisionOutcome.DENY)
                self.assertIsNone(result.payload)

    def test_audit_records_exactly_one_entry_per_submission(self):
        """Count both outcomes, repeated attempts, and the audit review itself."""
        self.simulation.submit(self.record_request)
        denied_request = replace(self.record_request, requester_id="M1")
        self.simulation.submit(denied_request)
        self.simulation.submit(denied_request)
        log = self.read_audit_log()

        self.assertEqual(
            [entry.outcome for entry in log.entries], ["ALLOW", "DENY", "DENY", "ALLOW"]
        )
        self.assertEqual(
            [entry.reason_code for entry in log.entries],
            [
                "health_record_allowed",
                "resource_not_permitted",
                "resource_not_permitted",
                "audit_review_allowed",
            ],
        )
        first_entry = log.entries[0]
        self.assertEqual(first_entry.requester_id, "U1")
        self.assertEqual(first_entry.requester_role, "employee")
        self.assertEqual(first_entry.employee_id, "E1")
        self.assertEqual(first_entry.resource, "health_record")
        self.assertEqual(first_entry.purpose, "self_access")
        self.assertTrue(first_entry.explanation)
        self.assertEqual(
            datetime.fromisoformat(first_entry.timestamp).utcoffset(), timedelta(0)
        )

    def test_audit_and_csv_exclude_clinical_data(self):
        """Check that audit entries and CSV rows contain only request metadata."""
        self.simulation.submit(self.record_request)
        self.simulation.submit(self.certificate_request)
        log = self.read_audit_log()
        csv_text = log.to_csv()
        reader = csv.DictReader(StringIO(csv_text))
        rows = list(reader)

        self.assertEqual(len(rows), len(log.entries))
        self.assertEqual(rows[1]["reason_code"], "certificate_allowed")
        self.assertEqual(rows[-1]["requester_role"], "auditor")
        self.assertEqual(rows[-1]["employee_id"], "")
        for private_value in (self.record.diagnosis, self.record.findings):
            with self.subTest(private_value=private_value):
                self.assertNotIn(private_value, repr(log.entries))
                self.assertNotIn(private_value, csv_text)
        for protected_field in (
            "diagnosis",
            "findings",
            "certificate_date",
            "attended",
        ):
            self.assertNotIn(protected_field, reader.fieldnames)

    def test_invalid_values_are_logged_without_echoing_free_text(self):
        """Record an invalid attempt while replacing unrecognized input with empty fields."""
        invalid_request = AccessRequest(
            "Unknown requester", "Free text", Purpose.SELF_ACCESS, "Unknown employee"
        )
        result = self.simulation.submit(invalid_request)
        log = self.read_audit_log()

        self.assertEqual(result.decision.outcome, DecisionOutcome.DENY)
        self.assertIsNone(result.payload)
        self.assertEqual(len(log.entries), 2)
        entry = log.entries[0]
        self.assertEqual(entry.reason_code, "invalid_resource")
        self.assertIsNone(entry.requester_id)
        self.assertIsNone(entry.employee_id)
        self.assertIsNone(entry.resource)

    def test_export_uses_the_same_snapshot_after_more_requests(self):
        """Verify that later submissions leave the original audit snapshot intact."""
        log = self.read_audit_log()
        original_csv = log.to_csv()
        self.simulation.submit(self.record_request)
        later_log = self.read_audit_log()

        self.assertEqual(len(log.entries), 1)
        self.assertEqual(log.to_csv(), original_csv)
        self.assertEqual(len(later_log.entries), 3)

    def test_simulations_have_separate_audit_histories(self):
        """Reuse the same participants in two simulations and compare audit isolation."""
        self.simulation.submit(self.record_request)
        other_simulation = Simulation(self.users, self.employees)

        result = other_simulation.submit(self.audit_request)
        self.assertIsInstance(result.payload, AuditLog)
        self.assertEqual(len(result.payload.entries), 1)
        self.assertEqual(result.payload.entries[0].reason_code, "audit_review_allowed")

    def read_audit_log(self):
        """Submit an approved audit review and return the snapshot it provides."""
        result = self.simulation.submit(self.audit_request)
        self.assertEqual(result.decision.outcome, DecisionOutcome.ALLOW)
        self.assertIsInstance(result.payload, AuditLog)
        return result.payload
