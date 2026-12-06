import importlib.util
import json
import os
import sys
import types
import unittest

_MODELS_DIR = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "models")
)


def _load_mod(name):
    path = os.path.join(_MODELS_DIR, f"{name}.py")
    spec = importlib.util.spec_from_file_location(f"_test_pkg.{name}", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[f"_test_pkg.{name}"] = mod
    spec.loader.exec_module(mod)
    return mod


if "_test_pkg" not in sys.modules:
    pkg = types.ModuleType("_test_pkg")
    pkg.__path__ = [_MODELS_DIR]
    sys.modules["_test_pkg"] = pkg

_load_mod("cycle_tabs_and_status_helper")
pmh = _load_mod("process_monitoring_helper")


class ProcessMonitoringHelperTests(unittest.TestCase):
    def test_cash_pipeline_and_no_pii(self):
        batch = json.dumps([
            {"beneficiary_id": "b1", "entitlement": 500},
            {"beneficiary_id": "b2", "entitlement": 0},
        ])
        payload = pmh.build_monitoring_payload(
            benefit_type="CASH_DIGITAL",
            measurement_unit="UGX",
            cycle_meta={
                "cycle_id": 11,
                "approval_status": "APPROVED",
                "eligibility_status": "complete",
                "entitlement_status": "complete",
                "envelope_status": "complete",
                "batch_status": "complete",
                "beneficiary_count": 2,
                "entitlement_count": 1,
                "last_update": "2026-12-06 10:00:00",
            },
            envelopes=[{"number_of_beneficiaries": 2, "total_disbursement_quantity": 500}],
            batch_payloads=[batch],
            bridge_statuses=[
                {
                    "funds_available_with_bank": "FUNDS_AVAILABLE",
                    "funds_blocked_with_bank": "FUNDS_BLOCK_SUCCESS",
                    "number_of_disbursements_shipped": 1,
                    "number_of_disbursements_reconciled": 1,
                    "number_of_disbursements_reversed": 0,
                }
            ],
            sponsor_bank_info={"bank_name": "Demo Bank", "account_number": "1000001234"},
        )
        pmh.assert_no_pii_in_payload(payload)
        self.assertFalse(payload["is_inkind"])
        self.assertEqual(len(payload["cards"]), 5)
        self.assertEqual(payload["cards"][3]["bank_summary"]["masked_account"], "****1234")
        self.assertEqual(payload["end_report"]["people_entitled"], 1)
        self.assertEqual(payload["end_report"]["paid_or_reconciled_count"], 1)
        html_out = pmh.render_monitoring_html(payload)
        self.assertIn("Bank Checks &amp; Payment", html_out)
        self.assertIn("****1234", html_out)
        self.assertIn("End Report", html_out)

    def test_inkind_pipeline_and_units(self):
        batch = json.dumps([
            {"beneficiary_id": "b1", "entitlement": 1},
            {"beneficiary_id": "b2", "entitlement": 0},
        ])
        payload = pmh.build_monitoring_payload(
            benefit_type="COMMODITY",
            measurement_unit="kit",
            cycle_meta={
                "cycle_id": 15,
                "approval_status": "APPROVED",
                "eligibility_status": "complete",
                "entitlement_status": "complete",
                "envelope_status": "complete",
                "batch_status": "complete",
                "beneficiary_count": 2,
                "entitlement_count": 1,
                "last_update": "2026-12-06 15:00:00",
            },
            envelopes=[{"number_of_beneficiaries": 2, "total_disbursement_quantity": 1}],
            batch_payloads=[batch],
            bridge_statuses=[
                {
                    "no_of_warehouses_allocated": 3,
                    "no_of_agencies_allocated": 3,
                    "no_of_warehouses_notified": 3,
                    "no_of_agencies_notified": 3,
                    "no_of_beneficiaries_notified": 2,
                    "no_of_pods_received": None,
                    "disbursement_batch_control_geos": [{"id": "g1"}, {"id": "g2"}],
                }
            ],
        )
        pmh.assert_no_pii_in_payload(payload)
        self.assertTrue(payload["is_inkind"])
        self.assertEqual(len(payload["cards"]), 6)
        self.assertEqual(payload["cards"][3]["bank_summary"]["note"], "Not applicable (in-kind)")
        self.assertEqual(payload["end_report"]["quantity_display"], "1 kit")
        html_out = pmh.render_monitoring_html(payload)
        self.assertIn("Geo Resolution", html_out)
        self.assertIn("Not applicable (in-kind)", html_out)

    def test_bridge_timeout_unavailable_and_failure_classification(self):
        cat = pmh.classify_monitoring_failure(
            "psycopg2.OperationalError: connection refused at 172.17.0.1:5635 user=pbms_reader",
            "bridge",
        )
        self.assertEqual(cat, "Temporary system connection problem")
        payload = pmh.build_monitoring_payload(
            benefit_type="CASH_DIGITAL",
            measurement_unit="UGX",
            cycle_meta={
                "cycle_id": 1,
                "approval_status": "APPROVED",
                "eligibility_status": "complete",
                "entitlement_status": "complete",
                "envelope_status": "complete",
                "batch_status": "complete",
                "beneficiary_count": 10,
            },
            envelopes=[{"number_of_beneficiaries": 10, "total_disbursement_quantity": 1000}],
            batch_payloads=[],
            bridge_statuses=[],
            bridge_unavailable_reason="Temporary system connection problem",
        )
        self.assertEqual(payload["cards"][2]["status"], "Unavailable")
        self.assertEqual(payload["cards"][3]["status"], "Unavailable")
        with self.assertRaises(AssertionError):
            pmh.assert_no_pii_in_payload({"nested": {"beneficiary_name": "Should Fail"}})


if __name__ == "__main__":
    unittest.main()
