"""Exercise Streamlit state, request rendering, and analytics with mocked data."""

import json
import os
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import streamlit as st
from requests import Response
from requests.exceptions import Timeout
from streamlit.components.v2.bidi_component.main import _make_trigger_id
from streamlit.testing.v1 import AppTest

from occugate.models import Purpose, ResourceType
from occugate.scenarios import SCENARIOS


APP_PATH = Path(__file__).resolve().parent.parent / "app.py"
BROWSER_ID = "a" * 32


def mockaroo_response(*employees):
    """Build a successful mock response from employee tuples and requester names.

    Each tuple supplies an ID, name, organization, and certificate release
    flag. Append the name rows expected for the other requester roles.
    """
    response = Mock(spec=Response, status_code=200)
    response.json.return_value = [
        {
            "employee_id": employee_id,
            "name": name,
            "organization_code": organization,
            "certificate_date": "2026-03-07",
            "certificate_released": released,
        }
        for employee_id, name, organization, released in employees
    ] + [{"name": f"Mockaroo Requester {index}"} for index in range(1, 8)]
    return response


class StreamlitAppTests(unittest.TestCase):
    """Verify app behavior across reruns and simulated browser sessions."""

    def setUp(self):
        """Start on bundled data and isolate the provider and cache for each test."""
        self.addCleanup(st.cache_data.clear)
        self.enterContext(patch.dict(os.environ, {"MOCKAROO_API_KEY": ""}))
        self.post = self.enterContext(patch("occugate.data.requests.post"))
        self.app = AppTest.from_file(str(APP_PATH))
        self.app.secrets["test_settings"] = True
        self.app.run()
        self.assertFalse(self.app.exception)

    def test_missing_key_shows_bundled_data_without_a_request(self):
        """Expect the missing-key reason in the status tooltip and zero API calls."""
        reason = "Mockaroo API key missing."
        self.assert_source_badge("red", "Using bundled demo data", help_text=reason)
        self.assertNotIn(reason, [item.value for item in self.app.caption])
        self.post.assert_not_called()

    def test_waits_for_browser_id_before_fetching_mockaroo(self):
        """Keep the provider idle until the browser component has supplied an ID."""
        app = AppTest.from_file(str(APP_PATH))
        app.secrets["MOCKAROO_API_KEY"] = "test-key"
        app.run()

        self.assertFalse(app.exception)
        self.post.assert_not_called()

    def test_failed_network_attempt_falls_back_once_per_session(self):
        """Keep a timed-out session on demo data and allow a fresh session to retry."""
        self.post.side_effect = Timeout("internal details")
        with patch.dict(os.environ, {"MOCKAROO_API_KEY": "test-key"}):
            self.app = AppTest.from_file(str(APP_PATH))
            self.app.session_state["browser_cache_id"] = BROWSER_ID
            self.app.run()
            self.assertFalse(self.app.exception)
            self.evaluate_request()
            self.app.run()

        self.assert_source_badge(
            "red", "Using bundled demo data", help_text="Mockaroo request timed out."
        )
        self.assertEqual(self.app.selectbox(key="employee_id").value, "E-01")
        self.assertIn("ALLOW", self.app.success[0].value)
        self.post.assert_called_once()

        self.post.side_effect = None
        self.post.return_value = mockaroo_response(("E-1", "Avery Hall", "ORG-A", True))
        self.app = self.start_with_mockaroo("test-key")
        self.assert_source_badge("green", "Using live Mockaroo data")
        self.assertEqual(self.post.call_count, 2)

    def test_same_browser_reuses_the_sample_until_it_expires(self):
        """Exercise the cache expiry boundary while an original session stays open.

        A new session reuses the sample before expiry with a fresh audit trail.
        After expiry, the new session fetches fresh data and the original keeps
        its existing sample.
        """
        self.post.side_effect = [
            mockaroo_response(("E-1", "Avery Hall", "ORG-A", True)),
            mockaroo_response(("E-1", "Jamie Marsh", "ORG-A", True)),
        ]
        with patch(
            "streamlit.runtime.caching.cache_utils.TTLCACHE_TIMER", return_value=100
        ) as clock:
            original = self.start_with_mockaroo("test-key")
            original.button(
                key="FormSubmitter:access_request-Evaluate request"
            ).click().run()

            clock.return_value += 12 * 60 * 60 - 1
            same_sample = self.start_with_mockaroo("test-key")
            self.assertEqual(
                same_sample.selectbox(key="employee_id").options, ["Avery Hall · ORG-A"]
            )
            self.assertEqual(same_sample.metric[0].value, "0")
            self.post.assert_called_once()

            clock.return_value += 1
            new_sample = self.start_with_mockaroo("test-key")
            self.assertEqual(
                new_sample.selectbox(key="employee_id").options, ["Jamie Marsh · ORG-A"]
            )
            original.run()
            self.assertEqual(
                original.selectbox(key="employee_id").options, ["Avery Hall · ORG-A"]
            )
            self.assertEqual(original.metric[0].value, "1")
            self.assertEqual(self.post.call_count, 2)

    def test_different_browsers_keep_separate_cached_samples(self):
        """Reload two browser identities and check that each keeps its own sample."""
        self.post.side_effect = [
            mockaroo_response(("E-1", "Avery Hall", "ORG-A", True)),
            mockaroo_response(("E-1", "Jamie Marsh", "ORG-A", True)),
        ]
        self.start_with_mockaroo("test-key")
        self.start_with_mockaroo("test-key", browser_id="b" * 32)

        first_reload = self.start_with_mockaroo("test-key")
        second_reload = self.start_with_mockaroo("test-key", browser_id="b" * 32)
        self.assertEqual(
            first_reload.selectbox(key="employee_id").options, ["Avery Hall · ORG-A"]
        )
        self.assertEqual(
            second_reload.selectbox(key="employee_id").options, ["Jamie Marsh · ORG-A"]
        )
        self.assertEqual(self.post.call_count, 2)

    def test_rotated_key_fetches_a_new_sample(self):
        """Reuse a browser ID with a different key and expect a fresh API call."""
        self.post.return_value = mockaroo_response(("E-1", "Avery Hall", "ORG-A", True))
        self.start_with_mockaroo("test-key")
        self.start_with_mockaroo("rotated-test-key")

        headers = [call.kwargs["headers"] for call in self.post.call_args_list]
        self.assertEqual(
            headers, [{"X-API-Key": "test-key"}, {"X-API-Key": "rotated-test-key"}]
        )

    def test_imported_rows_drive_certificate_decisions_across_reruns(self):
        """Exercise a released certificate, an unreleased one, and an external employee.

        Expect all three decisions to use the original live sample across reruns.
        """
        self.post.return_value = mockaroo_response(
            ("E-1", "Avery Hall", "ORG-A", True),
            ("E-2", "Jamie Marsh", "ORG-A", False),
            ("E-3", "Quinn Green", "ORG-B", True),
        )
        self.app = self.start_with_mockaroo("test-key")
        self.assert_source_badge("green", "Using live Mockaroo data")

        preset = next(
            item for item in SCENARIOS if item.reason_code == "certificate_allowed"
        )
        self.app.selectbox(key="preset").set_value(preset).run()
        self.app.button(key="run_preset").click().run()
        self.assertFalse(self.app.exception)
        self.assertIn("ALLOW", self.app.success[0].value)
        self.assertTrue(any("2026-03-07" in item.value for item in self.app.markdown))
        self.assertEqual(self.app.selectbox(key="employee_id").value, "E-1")

        for employee_id, explanation in (
            ("E-2", "certificate must be released"),
            ("E-3", "must share an organization"),
        ):
            with self.subTest(employee_id=employee_id):
                self.app.selectbox(key="employee_id").set_value(employee_id)
                self.evaluate_request()
                self.assertIn("DENY", self.app.error[0].value)
                self.assertIn(explanation, self.app.error[0].value)
        self.assert_source_badge("green", "Using live Mockaroo data")
        self.post.assert_called_once()
        self.assertEqual(
            self.post.call_args.kwargs["headers"], {"X-API-Key": "test-key"}
        )

    def test_actor_change_clears_protected_content_before_another_request(self):
        """Switch from the employee to the employer after displaying a health record.

        Check that the old clinical fields disappear and the audit count still
        includes the employee's request.
        """
        health_record = (
            self.app.session_state["dataset"].employees["E-01"].health_record
        )
        self.evaluate_request()
        self.assertIn("ALLOW", self.app.success[0].value)
        self.assertIn(
            health_record.diagnosis, [element.value for element in self.app.text]
        )
        self.assertIn(
            health_record.findings, [element.value for element in self.app.text]
        )

        self.select_requester("employer-ORG-A")
        self.assertFalse(self.app.exception)
        self.assertFalse(self.app.success)
        self.assertFalse(self.app.text)
        self.assertEqual(self.app.metric[0].value, "1")

        self.evaluate_request()
        self.assertIn("DENY", self.app.error[0].value)
        values = [element.value for element in self.app.text]
        self.assertNotIn(health_record.diagnosis, values)
        self.assertNotIn(health_record.findings, values)
        self.assertEqual(self.app.metric[0].value, "2")

    def test_decision_is_above_the_request_and_preset_controls(self):
        """Keep the shared decision panel ahead of both ways to submit a request."""
        headings = [heading.value for heading in self.app.subheader]
        self.assertEqual(
            headings[:3], ["Decision", "Access request", "Preset scenarios"]
        )

    def test_decision_has_separate_request_fields(self):
        """Check that the decision panel labels each detail of an employee request."""
        self.evaluate_request()

        labels = [element.value for element in self.app.caption]
        for label in ("Requester", "Role", "Employee", "Resource", "Purpose"):
            self.assertIn(label, labels)

    def test_analytics_table_shows_exact_counts_for_the_same_requests(self):
        """Switch from charts to tables after one allowed and one denied request."""
        self.assertFalse(self.app.image)
        self.evaluate_request()
        self.select_requester("manager-1")
        self.evaluate_request()

        view = self.app.radio(key="analytics_view")
        self.assertEqual(view.value, "Bar charts")
        self.assertFalse(self.app.dataframe)
        self.assertCountEqual(
            [image.proto.imgs[0].alt for image in self.app.image],
            ["Access decisions", "Denial reasons"],
        )
        self.assertFalse(self.app.get("download_button"))

        view.set_value("Table").run()
        self.assertFalse(self.app.exception)
        outcomes, denials = self.app.dataframe
        self.assertEqual(
            outcomes.value.set_index("Decision")["Requests"].to_dict(),
            {"ALLOW": 1, "DENY": 1},
        )
        self.assertEqual(
            denials.value.set_index("Reason")["Requests"].to_dict(),
            {"Resource not permitted": 1},
        )
        self.assertEqual(self.app.metric[0].value, "2")
        self.assertFalse(self.app.image)

    def test_audit_preset_updates_the_form_and_restricts_the_log_to_the_auditor(self):
        """Run the auditor preset, then try the same action as an employee."""
        preset = next(
            item for item in SCENARIOS if item.reason_code == "audit_review_allowed"
        )
        self.app.selectbox(key="preset").set_value(preset).run()
        self.app.button(key="run_preset").click().run()

        self.assertFalse(self.app.exception)
        self.assertEqual(self.app.session_state["requester_id"], "auditor-1")
        self.assertIs(self.app.selectbox(key="resource").value, ResourceType.AUDIT_LOG)
        self.assertIs(self.app.selectbox(key="purpose").value, Purpose.AUDIT_REVIEW)
        self.assertEqual(len(self.app.dataframe[0].value), 1)
        self.assertFalse(self.app.get("download_button"))

        self.select_requester("employee-E-01")
        self.evaluate_request()
        self.assertIn("DENY", self.app.error[0].value)
        self.assertFalse(self.app.dataframe)

    def test_batch_and_rerun_record_one_entry_per_generated_request(self):
        """Run a five-request batch and confirm a plain rerun adds no entries."""
        self.assertIn("simulated access requests", self.app.number_input[0].proto.help)
        self.app.number_input[0].set_value(5)
        self.app.button(key="FormSubmitter:batch_controls-Run batch").click().run()

        self.assertFalse(self.app.exception)
        self.assertEqual(self.app.metric[0].value, "5")
        self.app.run()
        self.assertFalse(self.app.exception)
        self.assertEqual(self.app.metric[0].value, "5")

    def select_requester(self, requester_id):
        """Inject the custom picker's selection event into AppTest widget state."""
        dropdown = next(
            node
            for node in self.app.get("bidi_component")
            if node.key == "requester_dropdown"
        )
        widget_state = self.app._tree.get_widget_states()
        event = widget_state.widgets.add(
            id=_make_trigger_id(dropdown.proto.id, "events")
        )
        event.json_trigger_value = json.dumps(
            [{"event": "selection", "value": requester_id}]
        )
        self.app._run(widget_state)

    def evaluate_request(self):
        """Submit the current form values and check that the app reruns cleanly."""
        self.app.button(
            key="FormSubmitter:access_request-Evaluate request"
        ).click().run()
        self.assertFalse(self.app.exception)

    def start_with_mockaroo(self, api_key, browser_id=BROWSER_ID):
        """Start a fresh session with a supplied key and an established browser ID."""
        app = AppTest.from_file(str(APP_PATH))
        app.secrets["MOCKAROO_API_KEY"] = api_key
        app.session_state["browser_cache_id"] = browser_id
        app.run()
        self.assertFalse(app.exception)
        return app

    def assert_source_badge(self, color, label, *, help_text=None):
        """Check the source badge's color, label, and tooltip when one is expected."""
        badges = [
            item
            for item in self.app.markdown
            if f":{color}-badge[" in item.value and label in item.value
        ]
        self.assertEqual(len(badges), 1)
        if help_text is not None:
            self.assertEqual(badges[0].proto.help, help_text)
