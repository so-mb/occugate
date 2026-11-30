"""Check audit summaries, bar values, PNG output, and chart empty states."""

import unittest
from collections import Counter
from io import BytesIO

from occugate.analytics import plot_audit_charts, plot_audit_summary
from occugate.data import load_demo_data
from occugate.models import AccessRequest, Purpose, ResourceType
from occugate.scenarios import generate_requests
from occugate.simulation import AuditLog, Simulation


class AuditAnalyticsTests(unittest.TestCase):
    """Compare analytics output with the audit trail from a real simulation."""

    def setUp(self):
        """Load the local demo roster into a simulation with no submissions."""
        self.users, self.employees = load_demo_data()
        self.simulation = Simulation(self.users, self.employees)

    def test_batch_counts_match_audit_entries_and_chart_values(self):
        """Use an independent count of audit entries to check both chart layouts."""
        requests = generate_requests(self.users, self.employees, count=40, seed=42)
        for request in requests:
            self.simulation.submit(request)
        self.assertEqual(self.simulation.summarize_audit().total_requests, 40)

        audit_request = AccessRequest(
            "auditor-1", ResourceType.AUDIT_LOG, Purpose.AUDIT_REVIEW
        )
        audit = self.simulation.submit(audit_request).payload
        self.assertIsInstance(audit, AuditLog)

        summary = self.simulation.summarize_audit()
        outcome_counts = Counter(entry.outcome for entry in audit.entries)
        denial_counts = Counter(
            entry.reason_code for entry in audit.entries if entry.outcome == "DENY"
        )
        self.assertEqual(summary.total_requests, len(audit.entries))
        self.assertGreater(outcome_counts["ALLOW"], 0)
        self.assertGreater(outcome_counts["DENY"], 0)
        self.assertEqual(summary.outcome_counts.to_dict(), dict(outcome_counts))
        self.assertEqual(summary.denial_counts.to_dict(), dict(denial_counts))

        figure = plot_audit_summary(summary)
        outcomes, denials = figure.axes
        self.assertEqual(
            [bar.get_height() for bar in outcomes.patches],
            [outcome_counts["ALLOW"], outcome_counts["DENY"]],
        )
        self.assertEqual(
            [bar.get_width() for bar in denials.patches],
            [denial_counts[reason] for reason in summary.denial_counts.index],
        )
        with BytesIO() as output:
            figure.savefig(output, format="png")
            self.assertTrue(output.getvalue().startswith(b"\x89PNG"))

        for chart, title in zip(
            plot_audit_charts(summary), ("Access decisions", "Denial reasons")
        ):
            with self.subTest(title=title), BytesIO() as output:
                self.assertEqual(len(chart.axes), 1)
                self.assertEqual(chart.axes[0].get_title(), title)
                chart.savefig(output, format="png")
                self.assertTrue(output.getvalue().startswith(b"\x89PNG"))

    def test_empty_audit_displays_an_empty_state(self):
        """Check zero totals and the no-submissions message in both chart panels."""
        summary = self.simulation.summarize_audit()
        self.assertEqual(summary.total_requests, 0)
        self.assertEqual(summary.outcome_counts.to_dict(), {"ALLOW": 0, "DENY": 0})
        self.assertTrue(summary.denial_counts.empty)

        figure = plot_audit_summary(summary)
        for axis in figure.axes:
            self.assertEqual(axis.texts[0].get_text(), "No requests submitted yet")

    def test_allow_only_audit_displays_a_message_in_the_denial_chart(self):
        """Distinguish a session with only allowed requests from an empty session."""
        request = AccessRequest(
            "employee-E-01", ResourceType.HEALTH_RECORD, Purpose.SELF_ACCESS, "E-01"
        )
        self.simulation.submit(request)
        summary = self.simulation.summarize_audit()
        self.assertEqual(summary.outcome_counts.to_dict(), {"ALLOW": 1, "DENY": 0})

        figure = plot_audit_summary(summary)
        self.assertEqual(figure.axes[1].texts[0].get_text(), "No denied requests")
