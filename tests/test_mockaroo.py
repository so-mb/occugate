"""Verify the Mockaroo request contract, data loading, and fallback reasons."""

import unittest
from unittest.mock import Mock, patch

from requests import Response
from requests.exceptions import ConnectionError, JSONDecodeError, Timeout

from occugate.data import load_demo_data, load_session_data


class MockarooLoaderTests(unittest.TestCase):
    """Cover live and bundled dataset selection with a mocked HTTP response."""

    def setUp(self):
        """Stub the provider with a valid employee row and requester-name rows."""
        self.post = self.enterContext(patch("occugate.data.requests.post"))
        self.response = Mock(spec=Response, status_code=200)
        self.row = {
            "employee_id": "E-1",
            "name": "Avery Hall",
            "organization_code": "ORG-A",
            "department_code": "DEPT-A",
            "certificate_date": "2026-03-07",
            "certificate_released": True,
        }
        self.response.json.return_value = [self.row] + [
            {"name": f"Mockaroo Requester {index}"} for index in range(1, 8)
        ]
        self.post.return_value = self.response

    def test_valid_data_loads_from_one_server_request(self):
        """Check the outgoing schema and the names parsed from a single response."""
        dataset = load_session_data(" test-key ")

        self.assertEqual(dataset.source, "mockaroo")
        self.assertIsNone(dataset.fallback_reason)
        self.assertEqual(dataset.employees["E-1"].name, "Avery Hall")
        self.assertEqual(dataset.users["employer-ORG-A"].name, "Mockaroo Requester 1")
        self.assertTrue(
            all(
                user.name.startswith("Mockaroo Requester ")
                for user in dataset.users.values()
                if user.employee_id is None
            )
        )
        self.post.assert_called_once()
        args, kwargs = self.post.call_args
        self.assertEqual(args, ("https://api.mockaroo.com/api/generate.json",))
        self.assertEqual(kwargs["headers"], {"X-API-Key": "test-key"})
        self.assertEqual(kwargs["params"], {"count": 57, "array": "true"})
        self.assertEqual(kwargs["timeout"], 5)
        self.assertFalse(kwargs["allow_redirects"])
        self.assertEqual({field["name"] for field in kwargs["json"]}, set(self.row))
        certificate_date = next(
            field for field in kwargs["json"] if field["name"] == "certificate_date"
        )
        self.assertEqual(certificate_date["type"], "Datetime")
        self.assertEqual(certificate_date["format"], "%Y-%m-%d")

    def test_missing_key_skips_the_request(self):
        """Treat whitespace-only keys the same as absent or empty keys."""
        for key in (None, "", "  "):
            with self.subTest(key=key):
                self.assert_bundled(load_session_data(key), "Mockaroo API key missing.")
        self.post.assert_not_called()

    def test_network_failures_fall_back_with_display_safe_reasons(self):
        """Expose distinct timeout and connection reasons without exception details."""
        for failure, reason in (
            (Timeout("internal details"), "Mockaroo request timed out."),
            (ConnectionError("internal details"), "Could not reach Mockaroo."),
        ):
            with self.subTest(failure=type(failure)):
                self.post.reset_mock(side_effect=True)
                self.post.side_effect = failure
                self.assert_bundled(load_session_data("test-key"), reason)
                self.post.assert_called_once()

    def test_rate_limit_status_and_provider_error_both_fall_back(self):
        """Recognize a quota error from either HTTP 429 or the provider's JSON body."""
        for status, body in (
            (429, None),
            (403, {"error": "Free plans are limited to 200 requests per day"}),
        ):
            with self.subTest(status=status):
                self.post.reset_mock()
                self.response.status_code = status
                self.response.json.return_value = body
                self.assert_bundled(
                    load_session_data("test-key"), "Mockaroo rate limit reached."
                )
                self.post.assert_called_once()

    def test_unsuccessful_http_responses_do_not_use_the_response_rows(self):
        """Reject error statuses even when the response body contains usable rows."""
        for status, reason in (
            (302, "Mockaroo request failed (HTTP 302)."),
            (401, "Mockaroo rejected the API key."),
            (503, "Mockaroo request failed (HTTP 503)."),
        ):
            with self.subTest(status=status):
                self.response.status_code = status
                self.assert_bundled(load_session_data("test-key"), reason)

    def test_invalid_or_empty_data_falls_back_to_the_entire_bundled_dataset(self):
        """Use a complete local dataset when provider rows or JSON are unusable."""
        for rows in ([], {"error": "internal details"}, [self.row, {}]):
            with self.subTest(rows=rows):
                self.response.json.return_value = rows
                self.assert_bundled(
                    load_session_data("test-key"),
                    "Mockaroo returned invalid employee data.",
                )

        self.response.json.side_effect = JSONDecodeError("invalid JSON", "<html>", 0)
        self.assert_bundled(
            load_session_data("test-key"), "Mockaroo returned invalid employee data."
        )

    def assert_bundled(self, dataset, reason):
        """Compare a fallback result with the local dataset and expected reason."""
        self.assertEqual(dataset.source, "bundled")
        self.assertEqual(dataset.fallback_reason, reason)
        self.assertEqual((dataset.users, dataset.employees), load_demo_data())
