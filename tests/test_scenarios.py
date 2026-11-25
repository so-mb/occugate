"""Verify preset matching and seeded request generation for the demo dataset."""

import unittest

from occugate.data import load_demo_data
from occugate.models import ResourceType
from occugate.scenarios import SCENARIOS, find_scenario_request, generate_requests
from occugate.simulation import Simulation


class ScenarioTests(unittest.TestCase):
    """Exercise scenario selection with both complete and restricted rosters."""

    def setUp(self):
        """Load the bundled participants for use by presets and batches."""
        self.users, self.employees = load_demo_data()

    def test_each_preset_finds_a_request_with_the_intended_decision(self):
        """Submit one match per preset and check its role and policy reason code."""
        simulation = Simulation(self.users, self.employees)
        for scenario in SCENARIOS:
            with self.subTest(scenario=scenario.label):
                request = find_scenario_request(scenario, self.users, self.employees)
                result = simulation.submit(request)
                self.assertIs(self.users[request.requester_id].role, scenario.role)
                self.assertEqual(result.decision.reason_code, scenario.reason_code)

    def test_unavailable_preset_explains_the_missing_match(self):
        """Remove unreleased certificates and check the preset's error message."""
        scenario = next(
            scenario
            for scenario in SCENARIOS
            if scenario.reason_code == "certificate_unreleased"
        )
        released_employees = {
            employee_id: employee
            for employee_id, employee in self.employees.items()
            if employee.certificate.released
        }

        with self.assertRaisesRegex(
            ValueError, "current dataset.*unreleased certificate"
        ):
            find_scenario_request(scenario, self.users, released_employees)

    def test_batch_is_reproducible_for_the_same_seed_and_dataset(self):
        """Check that reversing mapping order leaves a seeded sequence intact."""
        first = generate_requests(self.users, self.employees, count=30, seed=42)
        reversed_users = dict(reversed(self.users.items()))
        reversed_employees = dict(reversed(self.employees.items()))
        repeated = generate_requests(
            reversed_users, reversed_employees, count=30, seed=42
        )
        different = generate_requests(self.users, self.employees, count=30, seed=43)

        self.assertEqual(first, repeated)
        self.assertNotEqual(first, different)
        self.assertEqual(len(first), 30)

    def test_generated_requests_reference_only_current_participants(self):
        """Check target IDs for employee requests and absent targets for audit reviews."""
        requests = generate_requests(self.users, self.employees, count=30, seed=42)

        for request in requests:
            with self.subTest(request=request):
                self.assertIn(request.requester_id, self.users)
                if request.resource is ResourceType.AUDIT_LOG:
                    self.assertIsNone(request.employee_id)
                else:
                    self.assertIn(request.employee_id, self.employees)

    def test_empty_batch_needs_no_participants(self):
        """Check zero, positive, and negative counts against their preconditions."""
        self.assertEqual(generate_requests({}, {}, count=0, seed=0), [])
        with self.assertRaisesRegex(ValueError, "no requesters"):
            generate_requests({}, {}, count=1, seed=0)
        with self.assertRaisesRegex(ValueError, "zero or greater"):
            generate_requests(self.users, self.employees, count=-1, seed=0)

    def test_batch_can_use_an_audit_only_dataset(self):
        """Generate session audit requests when the roster has no employees."""
        users = {"auditor-1": self.users["auditor-1"]}
        requests = generate_requests(users, {}, count=3, seed=42)

        self.assertEqual(len(requests), 3)
        self.assertTrue(
            all(request.resource is ResourceType.AUDIT_LOG for request in requests)
        )
