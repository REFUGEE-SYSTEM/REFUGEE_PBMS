#!/usr/bin/env python3
"""Black-box contract checks for the PBMS Staff Portal API."""
import json
import os
import unittest
import urllib.error
import urllib.request


BASE_URL = os.getenv("PBMS_STAFF_API_URL", "http://127.0.0.1:8350").rstrip("/")


def request(path, method="GET", payload=None):
    data = None if payload is None else json.dumps(payload).encode()
    req = urllib.request.Request(
        BASE_URL + path,
        data=data,
        method=method,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


class StaffApiContractTests(unittest.TestCase):
    def test_ping_and_docs_are_healthy(self):
        status, body = request("/ping")
        self.assertEqual(status, 200)
        self.assertIn(b"pong", body.lower())
        status, _ = request("/docs")
        self.assertEqual(status, 200)

    def test_required_api_routes_are_published(self):
        status, body = request("/openapi.json")
        self.assertEqual(status, 200)
        spec = json.loads(body)
        paths = spec.get("paths", {})
        for path in (
            "/summary",
            "/search_beneficiaries",
            "/disbursement_envelope",
            "/disbursement_batch",
        ):
            with self.subTest(path=path):
                self.assertIn(path, paths)
                self.assertIn("post", paths[path])

    def test_required_request_bodies_reject_empty_payloads(self):
        for path in (
            "/summary",
            "/search_beneficiaries",
            "/disbursement_envelope",
            "/disbursement_batch",
        ):
            with self.subTest(path=path):
                status, body = request(path, "POST", {})
                # OpenG2P FastAPI common maps Pydantic request-validation errors to HTTP 400;
                # standard FastAPI installations may expose the same contract as HTTP 422.
                self.assertIn(status, (400, 422))
                self.assertTrue(body, f"Expected a validation response body for {path}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
