"""Validate the bundled roster, imported employee rows, and demo relationships."""

import json
import unittest
from collections import Counter
from dataclasses import replace
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

from occugate.data import build_demo_data, load_demo_data
from occugate.models import AccessRequest, DecisionOutcome, Purpose, ResourceType, Role
from occugate.simulation import AuditLog, Simulation


class DemoDataTests(unittest.TestCase):
    """Check how valid and invalid rows become participants and resources."""

    def setUp(self):
        """Provide a minimal legacy employee row with an unreleased certificate."""
        self.row = {
            "employee_id": "E-01",
            "name": "Taylor Moon",
            "organization_code": "ORG-A",
            "certificate_date": "2026-09-15",
            "certificate_released": False,
        }

    def test_build_demo_data_preserves_the_values_from_employee_rows(self):
        """Check imported certificate fields and the requester relationships they seed."""
        users, employees = build_demo_data([self.row])
        employee = employees["E-01"]

        self.assertEqual(employee.name, "Taylor Moon")
        self.assertEqual(employee.organization_code, "ORG-A")
        self.assertEqual(employee.certificate.certificate_date, date(2026, 9, 15))
        self.assertIs(employee.certificate.released, False)
        self.assertEqual(users["employee-E-01"].employee_id, "E-01")
        self.assertEqual(users["employer-ORG-A"].organization_code, "ORG-A")
        self.assertEqual(
            users["physician-1"].assigned_employee_ids, frozenset({"E-01"})
        )
        self.assertIs(users["auditor-1"].role, Role.AUDITOR)

    def test_bundled_demo_data_has_a_balanced_company_hierarchy(self):
        """Check department sizes and the manager and director scopes they produce."""
        users, employees = load_demo_data()

        employee_scopes = Counter(
            (employee.organization_code, employee.department_code)
            for employee in employees.values()
        )
        self.assertEqual(
            employee_scopes, {("ORG-A", "DEPT-A"): 25, ("ORG-A", "DEPT-B"): 25}
        )
        managers = [user for user in users.values() if user.role is Role.MANAGER]
        self.assertCountEqual(
            [
                (manager.organization_code, manager.department_code)
                for manager in managers
            ],
            employee_scopes.keys(),
        )
        directors = [
            user.organization_code
            for user in users.values()
            if user.role is Role.DIRECTOR
        ]
        self.assertEqual(directors, ["ORG-A"])

    def test_demo_records_have_varied_diagnoses_and_findings(self):
        """Check that all twelve local cases appear across the bundled employees."""
        _, employees = load_demo_data()
        records = [employee.health_record for employee in employees.values()]

        self.assertEqual(len({record.diagnosis for record in records}), 12)
        self.assertEqual(len({record.findings for record in records}), 12)

    def test_policy_walkthrough_with_fixture(self):
        """Load a fixture, submit policy examples, and inspect the resulting audit log."""
        rows = [
            {
                "employee_id": "E-01",
                "name": "Alex Park",
                "organization_code": "ORG-A",
                "certificate_date": "2026-09-15",
                "certificate_released": True,
            },
            {
                "employee_id": "E-02",
                "name": "Jamie Reed",
                "organization_code": "ORG-A",
                "certificate_date": "2026-09-22",
                "certificate_released": False,
            },
            {
                "employee_id": "E-03",
                "name": "Sam Cruz",
                "organization_code": "ORG-B",
                "certificate_date": "2026-10-06",
                "certificate_released": True,
            },
        ]
        simulation = Simulation(*build_demo_data(rows))
        self_access = AccessRequest(
            "employee-E-01", ResourceType.HEALTH_RECORD, Purpose.SELF_ACCESS, "E-01"
        )
        physician_access = AccessRequest(
            "physician-1", ResourceType.HEALTH_RECORD, Purpose.OCCUPATIONAL_CARE, "E-01"
        )
        certificate_access = AccessRequest(
            "employer-ORG-A",
            ResourceType.CERTIFICATE,
            Purpose.ATTENDANCE_VERIFICATION,
            "E-01",
        )
        cases = (
            (self_access, DecisionOutcome.ALLOW, "health_record_allowed"),
            (
                replace(self_access, employee_id="E-02"),
                DecisionOutcome.DENY,
                "employee_mismatch",
            ),
            (physician_access, DecisionOutcome.ALLOW, "health_record_allowed"),
            (
                replace(physician_access, employee_id="E-03"),
                DecisionOutcome.DENY,
                "physician_not_assigned",
            ),
            (certificate_access, DecisionOutcome.ALLOW, "certificate_allowed"),
            (
                replace(certificate_access, employee_id="E-02"),
                DecisionOutcome.DENY,
                "certificate_unreleased",
            ),
            (
                replace(certificate_access, employee_id="E-03"),
                DecisionOutcome.DENY,
                "organization_mismatch",
            ),
            (
                replace(self_access, requester_id="employer-ORG-A"),
                DecisionOutcome.DENY,
                "resource_not_permitted",
            ),
        )
        for request, outcome, reason_code in cases:
            with self.subTest(request=request):
                result = simulation.submit(request)
                self.assertIs(result.decision.outcome, outcome)
                self.assertEqual(result.decision.reason_code, reason_code)
                if reason_code == "certificate_allowed":
                    self.assertEqual(result.payload.certificate_date, date(2026, 9, 15))

        audit_request = AccessRequest(
            "auditor-1", ResourceType.AUDIT_LOG, Purpose.AUDIT_REVIEW
        )
        audit_result = simulation.submit(audit_request)
        self.assertIs(audit_result.decision.outcome, DecisionOutcome.ALLOW)
        self.assertIsInstance(audit_result.payload, AuditLog)
        self.assertEqual(len(audit_result.payload.entries), len(cases) + 1)

    def test_invalid_collection_and_row_types_are_rejected(self):
        """Require a nonempty list whose entries are employee objects."""
        for rows, message in (
            ([], "non-empty list"),
            (self.row, "non-empty list"),
            ([None], "row 1 must be a JSON object"),
        ):
            with self.subTest(rows=rows), self.assertRaisesRegex(ValueError, message):
                build_demo_data(rows)

    def test_invalid_required_fields_report_the_row_and_field(self):
        """Use a later invalid row to check that errors identify its row and field."""
        cases = (
            ("employee_id", " "),
            ("name", None),
            ("organization_code", 123),
            ("department_code", " "),
            ("certificate_date", "2026-02-30"),
            ("certificate_date", "20260915"),
            ("certificate_released", "false"),
            ("certificate_released", 1),
        )
        for field, value in cases:
            invalid_row = {**self.row, "employee_id": "E-02", field: value}
            with self.subTest(field=field, value=value):
                with self.assertRaisesRegex(ValueError, f"row 2.*{field}"):
                    build_demo_data([self.row, invalid_row])

        missing_release = self.row.copy()
        del missing_release["certificate_released"]
        with self.assertRaisesRegex(ValueError, "row 1.*certificate_released"):
            build_demo_data([missing_release])

    def test_duplicate_employee_ids_are_rejected(self):
        """Treat whitespace around an ID as insignificant when detecting duplicates."""
        duplicate = {**self.row, "name": "Someone Else", "employee_id": " E-01 "}
        with self.assertRaisesRegex(ValueError, "row 2 repeats employee ID 'E-01'"):
            build_demo_data([self.row, duplicate])

    def test_invalid_json_file_reports_a_decode_error(self):
        """Preserve the JSON decoder's error for a malformed local file."""
        with TemporaryDirectory() as directory:
            path = Path(directory) / "broken.json"
            path.write_text("[", encoding="utf-8")

            with self.assertRaises(json.JSONDecodeError):
                load_demo_data(path)
