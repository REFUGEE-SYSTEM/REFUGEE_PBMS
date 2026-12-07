import importlib.util
import json
import os
import re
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

_RAW_CODE_RE = re.compile(
    r"[A-Za-z0-9]+_[A-Za-z0-9_]+"
    r"|\((?:str|int|float|list|dict|datetime|int\|null|future)\)"
    r"|\b(?:PENDING|PROCESSED|NOT_APPLICABLE|COMMODITY|CASH_DIGITAL|FUNDS_AVAILABLE|FUNDS_BLOCK_SUCCESS|PENDING_CHECK|APPROVED|REJECTED|null|None|UTC)\b"
    r"|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}",
    re.IGNORECASE & 0,  # exact case for enum/UTC/None, lowercase for UUID
)
_UUID_RE = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
_TYPE_HINT_RE = re.compile(r"\((?:str|int|float|list|dict|datetime|int\|null|future)\)")
_ENUM_RE = re.compile(r"\b(?:PENDING|PROCESSED|NOT_APPLICABLE|COMMODITY|CASH_DIGITAL|FUNDS_AVAILABLE|FUNDS_BLOCK_SUCCESS|PENDING_CHECK|APPROVED|REJECTED|null|None|UTC)\b")
_UNDERSCORE_RE = re.compile(r"[A-Za-z0-9]+_[A-Za-z0-9_]+")


def _extract_visible_text_without_it_support(html_str: str) -> str:
    # Verify IT support toggle is closed by default
    if "<details class='pm-it-support' data-it-support='1' open" in html_str:
        raise AssertionError("IT support section must be closed by default")
    cleaned = re.sub(r"<style.*?</style>", "", html_str, flags=re.S)
    cleaned = re.sub(r"<details class='pm-it-support' data-it-support='1'>.*?</details>", "", cleaned, flags=re.S)
    cleaned = re.sub(r"<[^>]+>", " ", cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


class ProcessMonitoringV2Tests(unittest.TestCase):
    def _assert_language_clean(self, html_str: str):
        self.assertIn("<details class='pm-it-support' data-it-support='1'>", html_str)
        vis = _extract_visible_text_without_it_support(html_str)
        self.assertEqual(_UNDERSCORE_RE.findall(vis), [], f"Underscores found in visible text: {_UNDERSCORE_RE.findall(vis)}")
        self.assertEqual(_TYPE_HINT_RE.findall(vis), [], f"Type hints found: {_TYPE_HINT_RE.findall(vis)}")
        self.assertEqual(_ENUM_RE.findall(vis), [], f"Raw enums/None/UTC found: {_ENUM_RE.findall(vis)}")
        self.assertEqual(_UUID_RE.findall(vis), [], f"Full UUID found: {_UUID_RE.findall(vis)}")

    def test_cash_6_steps_ist_and_language_check(self):
        batch = json.dumps([
            {"beneficiary_id": "b1", "entitlement": 2000},
            {"beneficiary_id": "b2", "entitlement": 0},
        ])
        payload = pmh.build_monitoring_payload(
            benefit_type="CASH_DIGITAL",
            measurement_unit="UGX",
            cycle_meta={
                "cycle_id": 11,
                "program_name": "Refugee Individual Cash Assistance Program",
                "cycle_name": "Disbursement Cycle 1",
                "approval_status": "APPROVED",
                "eligibility_status": "complete",
                "entitlement_status": "complete",
                "envelope_status": "complete",
                "batch_status": "complete",
                "beneficiary_count": 2,
                "entitlement_count": 1,
                "last_update": "2026-12-06 04:42:00",
                "refreshed_at": "2026-12-06 04:44:00",
            },
            envelopes=[{"envelope_id": "c8366080-c246-4d5e-abd5-c7c601fc6343", "number_of_beneficiaries": 2, "total_disbursement_quantity": 2000}],
            batch_payloads=[batch],
            bridge_statuses=[
                {
                    "funds_available_with_bank": "FUNDS_AVAILABLE",
                    "funds_available_latest_timestamp": "2026-12-06T04:42:10",
                    "funds_blocked_with_bank": "FUNDS_BLOCK_SUCCESS",
                    "funds_blocked_latest_timestamp": "2026-12-06T04:42:15",
                    "number_of_disbursements_shipped": 1,
                    "number_of_disbursements_reconciled": 1,
                    "number_of_disbursements_reversed": 0,
                }
            ],
            sponsor_bank_info={"bank_name": "Stanbic Bank Uganda (Demo)", "account_number": "1000000001"},
            user_tz="Asia/Kolkata",
        )
        pmh.assert_no_pii_in_payload(payload)
        self.assertEqual(len(payload["steps"]), 6)
        self.assertIn("IST", payload["steps"][0]["time_display"])
        self.assertEqual(payload["steps"][0]["next_hint"], "")
        self.assertEqual(payload["steps"][3]["bank_card"]["masked_account"], "Ending in 0001")
        html_out = pmh.render_monitoring_html(payload)
        self.assertIn("data-cycle-id='11'", html_out)
        self.assertIn("data-step-key='pbms_cycle'", html_out)
        self._assert_language_clean(html_out)

    def test_inkind_7_steps_no_bank_box_and_language_check(self):
        batch = json.dumps([
            {"beneficiary_id": "b1", "entitlement": 1},
            {"beneficiary_id": "b2", "entitlement": 0},
        ])
        payload = pmh.build_monitoring_payload(
            benefit_type="COMMODITY",
            measurement_unit="kit",
            cycle_meta={
                "cycle_id": 15,
                "program_name": "Refugee Women & Children Nutrition Support Program (RWCNSP)",
                "cycle_name": "Disbursement Cycle 4",
                "approval_status": "APPROVED",
                "eligibility_status": "complete",
                "entitlement_status": "complete",
                "envelope_status": "complete",
                "batch_status": "complete",
                "beneficiary_count": 2,
                "entitlement_count": 1,
                "last_update": "2026-12-06 16:38:54",
                "refreshed_at": "2026-12-06 16:40:00",
            },
            envelopes=[{"envelope_id": "11355cec-fd07-4e13-b06d-2522ca30da52", "number_of_beneficiaries": 2, "total_disbursement_quantity": 1}],
            batch_payloads=[batch],
            bridge_statuses=[
                {
                    "no_of_warehouses_allocated": 3,
                    "no_of_agencies_allocated": 3,
                    "no_of_warehouses_notified": 3,
                    "no_of_agencies_notified": 3,
                    "no_of_beneficiaries_notified": 2,
                    "no_of_pods_received": None,
                    "disbursement_batch_control_geos": [
                        {
                            "administrative_zone_mnemonic_small": "BIDI_BIDI",
                            "warehouse_mnemonic": "WH_BIDIBIDI_001",
                            "warehouse_name": "Bidibidi Distribution Warehouse",
                            "agency_mnemonic": "AG_OPM_UG_001",
                            "agency_name": "Office of the Prime Minister - Refugee Desk (Demo)",
                            "no_of_beneficiaries": 2,
                            "total_quantity": 1,
                        }
                    ],
                }
            ],
            user_tz="Asia/Kolkata",
        )
        pmh.assert_no_pii_in_payload(payload)
        self.assertEqual(len(payload["steps"]), 7)
        # Only step 7 (first non-Done) has Next:
        for i in range(6):
            self.assertEqual(payload["steps"][i]["next_hint"], "")
        self.assertTrue(payload["steps"][6]["next_hint"])
        self.assertIn("switched off", payload["steps"][5]["summary"])
        self.assertIn("Deliveries confirmed: 0 of 1", payload["steps"][6]["summary"])
        html_out = pmh.render_monitoring_html(payload)
        self.assertNotIn("<div class='pm-bank-box'>", html_out)
        self._assert_language_clean(html_out)

    def test_timeout_and_failure_classification(self):
        cat = pmh.classify_monitoring_failure("Connection refused to host 172.17.0.1:5635", "bridge")
        self.assertEqual(cat, "Temporary system connection problem")
        payload = pmh.build_monitoring_payload(
            benefit_type="CASH_DIGITAL",
            measurement_unit="UGX",
            cycle_meta={"cycle_id": 1, "approval_status": "APPROVED", "eligibility_status": "complete", "entitlement_status": "complete", "envelope_status": "complete", "batch_status": "complete", "beneficiary_count": 5},
            envelopes=[{"envelope_id": "11355cec-fd07-4e13-b06d-2522ca30da52", "number_of_beneficiaries": 5, "total_disbursement_quantity": 1000}],
            batch_payloads=[],
            bridge_statuses=[],
            bridge_unavailable_reason="Temporary system connection problem",
            user_tz="Asia/Kolkata",
        )
        self.assertEqual(payload["steps"][2]["status"], "Not available right now")
        html_out = pmh.render_monitoring_html(payload)
        self.assertIn("data-cycle-id='1'", html_out)
        self.assertIn("data-step-key='pbms_cycle'", html_out)
        self._assert_language_clean(html_out)


if __name__ == "__main__":
    unittest.main()
