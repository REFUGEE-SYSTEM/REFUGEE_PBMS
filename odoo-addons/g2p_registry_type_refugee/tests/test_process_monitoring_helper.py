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

    def test_cash_healthy_partial_accounts_and_separated_reconciliation(self):
        payload = pmh.build_monitoring_payload(
            benefit_type="CASH_DIGITAL",
            measurement_unit="UGX",
            cycle_meta={
                "cycle_id": 16,
                "program_name": "Refugee Individual Cash Assistance Program",
                "cycle_name": "Cycle 2",
                "approval_status": "APPROVED",
                "eligibility_status": "complete",
                "entitlement_status": "complete",
                "envelope_status": "complete",
                "batch_status": "complete",
                "beneficiary_count": 73,
                "entitlement_count": 22,
                "last_update": "2026-12-07 06:06:16",
            },
            envelopes=[{"envelope_id": "691afb91-f96b-441e-afb9-0b039116c599", "number_of_beneficiaries": 73, "total_disbursement_quantity": 22000}],
            batch_payloads=[],
            bridge_statuses=[{
                "disbursement_envelope_id": "691afb91-f96b-441e-afb9-0b039116c599",
                "funds_available_with_bank": "FUNDS_AVAILABLE",
                "funds_blocked_with_bank": "FUNDS_BLOCK_SUCCESS",
                "number_of_disbursements_shipped": 11,
                "number_of_disbursements_reconciled": 20,
                "number_of_disbursements_reversed": 0,
            }],
            bridge_monitoring_summary={
                "cash_stages": {
                    "account_lookup": {"status": "PROCESSED", "timestamp": "2026-12-07T06:06:20Z", "age_seconds": 120, "attempts": 1},
                    "funds_check": {"status": "FUNDS_AVAILABLE", "timestamp": "2026-12-07T06:47:20Z", "age_seconds": 20, "attempts": 1},
                    "funds_block": {"status": "FUNDS_BLOCK_SUCCESS", "timestamp": "2026-12-07T06:47:23Z", "age_seconds": 17, "attempts": 1},
                    "dispatch": {"status": "PROCESSED", "timestamp": "2026-12-07T06:47:26Z", "age_seconds": 14, "attempts": 1},
                    "bank_response": {
                        "shipped_count": 11,
                        "reconciled_with_statement_count": 11,
                        "reconciled_with_statement_amount": 11000.0,
                        "reconciled_zero_quantity_count": 9,
                        "reversed_count": 0,
                        "statement_count": 1,
                        "latest_statement_timestamp": "2026-12-07T06:47:34Z",
                        "latest_statement_age_seconds": 6,
                    },
                },
                "spar_lookup": {
                    "entitled_total": 22,
                    "entitled_resolved": 11,
                    "entitled_unresolved": 11,
                    "zero_quantity_total": 51,
                    "zero_quantity_resolved": 9,
                    "zero_quantity_unresolved": 42,
                },
            },
            sponsor_bank_info={"bank_name": "Stanbic Bank", "account_number": "1000000001"},
            user_tz="Asia/Kolkata",
        )
        pmh.assert_no_pii_in_payload(payload)
        self.assertEqual(payload["steps"][2]["status"], "Done")
        self.assertIn("11 of 22 entitled people have a registered bank account; 11 do not and will not be paid", payload["steps"][2]["summary"])
        self.assertEqual(payload["steps"][4]["status"], "Done")
        self.assertIn("11 payments", payload["steps"][4]["summary"])
        self.assertEqual(payload["steps"][5]["status"], "Done")
        self.assertIn("11 payments matched on the bank statement", payload["steps"][5]["summary"])
        self.assertIn("51 people had nothing to pay", payload["steps"][5]["summary"])
        html_out = pmh.render_monitoring_html(payload)
        self.assertNotIn("1000000001", html_out)
        self._assert_language_clean(html_out)

    def test_cash_stuck_zero_attempts_shows_red_needs_attention(self):
        payload = pmh.build_monitoring_payload(
            benefit_type="CASH_DIGITAL",
            measurement_unit="UGX",
            cycle_meta={
                "cycle_id": 16,
                "program_name": "Refugee Individual Cash Assistance Program",
                "cycle_name": "Cycle 2",
                "approval_status": "APPROVED",
                "eligibility_status": "complete",
                "entitlement_status": "complete",
                "envelope_status": "complete",
                "batch_status": "complete",
                "beneficiary_count": 73,
                "entitlement_count": 22,
            },
            envelopes=[{"envelope_id": "691afb91-f96b-441e-afb9-0b039116c599", "number_of_beneficiaries": 73, "total_disbursement_quantity": 22000}],
            batch_payloads=[],
            bridge_statuses=[{
                "disbursement_envelope_id": "691afb91-f96b-441e-afb9-0b039116c599",
                "funds_available_with_bank": "CHECK_IN_PROGRESS",
                "funds_blocked_with_bank": "PENDING_CHECK",
                "number_of_disbursements_shipped": 0,
                "number_of_disbursements_reconciled": 0,
                "number_of_disbursements_reversed": 0,
            }],
            bridge_monitoring_summary={
                "cash_stages": {
                    "account_lookup": {"status": "PROCESSED", "timestamp": "2026-12-07T06:06:20Z", "age_seconds": 1860, "attempts": 1},
                    "funds_check": {"status": "CHECK_IN_PROGRESS", "timestamp": "2026-12-07T06:07:01Z", "age_seconds": 1800, "attempts": 0, "latest_error_code": "ValidationError"},
                    "funds_block": {"status": "PENDING_BLOCK", "timestamp": None, "age_seconds": None, "attempts": 0},
                    "dispatch": {"status": "PENDING", "timestamp": None, "age_seconds": None, "attempts": 0},
                    "bank_response": {"shipped_count": 0, "reconciled_with_statement_count": 0, "reconciled_with_statement_amount": 0.0, "reconciled_zero_quantity_count": 0, "reversed_count": 0, "statement_count": 0},
                },
                "spar_lookup": {"entitled_total": 22, "entitled_resolved": 11, "entitled_unresolved": 11, "zero_quantity_total": 51, "zero_quantity_resolved": 9, "zero_quantity_unresolved": 42},
            },
            user_tz="Asia/Kolkata",
        )
        pmh.assert_no_pii_in_payload(payload)
        s4 = payload["steps"][3]
        self.assertEqual(s4["status"], "Needs attention")
        self.assertEqual(s4["tone"], "danger")
        self.assertIn("0 attempts after 30 minutes", s4["summary"])
        self.assertIn("Please contact IT support", s4["summary"])
        self.assertEqual(payload["steps"][4]["status"], "Not started")
        self.assertEqual(payload["steps"][5]["status"], "Not started")
        html_out = pmh.render_monitoring_html(payload)
        vis = _extract_visible_text_without_it_support(html_out)
        self.assertNotIn("ValidationError", vis)
        self._assert_language_clean(html_out)

    def test_inkind_with_live_summary_and_feed_down_grey(self):
        payload = pmh.build_monitoring_payload(
            benefit_type="COMMODITY",
            measurement_unit="kits",
            cycle_meta={"cycle_id": 13, "approval_status": "APPROVED", "eligibility_status": "complete", "entitlement_status": "complete", "envelope_status": "complete", "batch_status": "complete", "beneficiary_count": 48, "entitlement_count": 48},
            envelopes=[{"envelope_id": "8d8a12f5-fd07-4e13-b06d-2522ca30da52", "number_of_beneficiaries": 48, "total_disbursement_quantity": 600}],
            batch_payloads=[],
            bridge_statuses=[],
            bridge_monitoring_summary={
                "in_kind_stages": {
                    "geo_resolution": {"status": "PROCESSED", "timestamp": "2026-12-06T10:00:00Z", "age_seconds": 60, "attempts": 1},
                    "warehouse_allocation": {"status": "PROCESSED", "timestamp": "2026-12-06T10:00:05Z", "age_seconds": 55, "attempts": 1},
                    "agency_allocation": {"status": "PROCESSED", "timestamp": "2026-12-06T10:00:10Z", "age_seconds": 50, "attempts": 1},
                    "areas": [
                        {"zone_large": "Madi-Okollo", "zone_small": "Rhino Camp", "beneficiaries_count": 48, "total_quantity": 600.0, "warehouse_name": "Rhino Camp Store", "warehouse_notification_status": "PROCESSED", "warehouse_notification_attempts": 1, "agency_name": "WFP Uganda", "agency_notification_status": "PROCESSED", "agency_notification_attempts": 1},
                    ],
                },
                "notification_log_count": 0,
            },
            user_tz="Asia/Kolkata",
        )
        pmh.assert_no_pii_in_payload(payload)
        self.assertEqual(payload["steps"][2]["status"], "Done")
        self.assertEqual(payload["steps"][3]["status"], "Done")
        self.assertEqual(payload["steps"][4]["status"], "Done")
        self.assertEqual(payload["steps"][6]["status"], "Waiting for confirmation")
        self._assert_language_clean(pmh.render_monitoring_html(payload))

        # Feed-down fixture: must show grey "Not available right now", NOT amber "Waiting"
        down_payload = pmh.build_monitoring_payload(
            benefit_type="CASH_DIGITAL",
            measurement_unit="UGX",
            cycle_meta={"cycle_id": 16, "approval_status": "APPROVED", "eligibility_status": "complete", "entitlement_status": "complete", "envelope_status": "complete", "batch_status": "complete", "beneficiary_count": 73, "entitlement_count": 22},
            envelopes=[{"envelope_id": "691afb91-f96b-441e-afb9-0b039116c599", "number_of_beneficiaries": 73, "total_disbursement_quantity": 22000}],
            batch_payloads=[],
            bridge_statuses=[],
            bridge_unavailable_reason="Bridge monitoring feed timed out",
            user_tz="Asia/Kolkata",
        )
        for st in down_payload["steps"][2:]:
            self.assertEqual(st["status"], "Not available right now")
            self.assertEqual(st["tone"], "muted")
        self._assert_language_clean(pmh.render_monitoring_html(down_payload))

    def test_inkind_delivery_confirmation_states(self):
        batch = json.dumps([{"beneficiary_id": f"e{i}", "entitlement": 1} for i in range(17)] + [{"beneficiary_id": f"z{i}", "entitlement": 0} for i in range(31)])
        for pods, exp_status, exp_time, exp_sentence in (
            (0, "Waiting for confirmation", "Waiting for confirmation", "waiting for proof of delivery from field agencies"),
            (12, "Partly confirmed", "Partly confirmed (12 of 17)", "12 of 17 deliveries confirmed so far."),
            (17, "Done", "Confirmed ", "All 17 of 17 deliveries confirmed."),
        ):
            payload = pmh.build_monitoring_payload(
                benefit_type="COMMODITY",
                measurement_unit="kit",
                cycle_meta={"cycle_id": 7, "cycle_name": "Cycle 7", "approval_status": "APPROVED", "eligibility_status": "complete", "entitlement_status": "complete", "envelope_status": "complete", "batch_status": "complete", "beneficiary_count": 48, "entitlement_count": 17},
                envelopes=[{"envelope_id": "8d8a12f5-68fd-44b9-a843-769b94eaa789", "number_of_beneficiaries": 48, "total_disbursement_quantity": 17}],
                batch_payloads=[batch],
                bridge_statuses=[{"no_of_pods_received": None}],
                bridge_monitoring_summary={
                    "in_kind_stages": {
                        "geo_resolution": {"status": "PROCESSED", "attempts": 1},
                        "warehouse_allocation": {"status": "PROCESSED", "attempts": 1},
                        "agency_allocation": {"status": "PROCESSED", "attempts": 1},
                        "no_of_pods_received": pods,
                        "pod_confirmed_at": "2026-12-09T06:00:00Z" if pods > 0 else None,
                        "areas": [{"zone_large": "Madi-Okollo", "zone_small": "Rhino Camp", "beneficiaries_count": 48, "total_quantity": 17.0, "warehouse_name": "Rhino Camp Store", "agency_name": "WFP Uganda"}],
                    },
                    "notification_log_count": 0,
                },
                user_tz="Asia/Kolkata",
            )
            step7 = payload["steps"][6]
            self.assertEqual(step7["status"], exp_status)
            self.assertIn(exp_time, step7["time_display"])
            self.assertIn(exp_sentence, " ".join(payload["end_report"]["sentences"]))
            if pods == 17:
                self.assertIn("IST", step7["time_display"])
            self._assert_language_clean(pmh.render_monitoring_html(payload))

    def test_step6_partner_messages_skipped_waiting_and_sent(self):
        batch = json.dumps([{"beneficiary_id": f"e{i}", "entitlement": 1} for i in range(17)])
        base_meta = {"cycle_id": 7, "cycle_name": "Cycle 7", "approval_status": "APPROVED", "eligibility_status": "complete", "entitlement_status": "complete", "envelope_status": "complete", "batch_status": "complete", "beneficiary_count": 48, "entitlement_count": 17}
        base_env = [{"envelope_id": "8d8a12f5-68fd-44b9-a843-769b94eaa789", "number_of_beneficiaries": 48, "total_disbursement_quantity": 17}]

        # 1) Suppressed (PROCESSED + 0 logs) -> Skipped in demo (muted)
        p_skip = pmh.build_monitoring_payload(
            benefit_type="COMMODITY",
            measurement_unit="kit",
            cycle_meta=base_meta,
            envelopes=base_env,
            batch_payloads=[batch],
            bridge_statuses=[{"no_of_pods_received": None}],
            bridge_monitoring_summary={
                "in_kind_stages": {
                    "geo_resolution": {"status": "PROCESSED", "attempts": 1},
                    "warehouse_allocation": {"status": "PROCESSED", "attempts": 1},
                    "agency_allocation": {"status": "PROCESSED", "attempts": 1},
                    "no_of_pods_received": 17,
                    "pod_confirmed_at": "2026-12-09T09:40:00Z",
                    "areas": [{"zone_large": "Madi-Okollo", "zone_small": "Rhino Camp", "beneficiaries_count": 48, "total_quantity": 17.0, "warehouse_name": "Rhino Camp Store", "agency_name": "WFP Uganda", "warehouse_notification_status": "PROCESSED", "agency_notification_status": "PROCESSED"}],
                },
                "notification_log_count": 0,
            },
            user_tz="Asia/Kolkata",
        )
        s6_skip = p_skip["steps"][5]
        self.assertEqual(s6_skip["status"], "Skipped in demo")
        self.assertEqual(s6_skip["tone"], "muted")
        self.assertEqual(s6_skip["time_display"], "Skipped (notifications switched off)")
        self._assert_language_clean(pmh.render_monitoring_html(p_skip))

        # 2) Pending (PENDING + 0 logs) -> Waiting (warning), NOT Skipped
        p_wait = pmh.build_monitoring_payload(
            benefit_type="COMMODITY",
            measurement_unit="kit",
            cycle_meta=base_meta,
            envelopes=base_env,
            batch_payloads=[batch],
            bridge_statuses=[{"no_of_pods_received": None}],
            bridge_monitoring_summary={
                "in_kind_stages": {
                    "geo_resolution": {"status": "PROCESSED", "attempts": 1},
                    "warehouse_allocation": {"status": "PROCESSED", "attempts": 1},
                    "agency_allocation": {"status": "PROCESSED", "attempts": 1},
                    "no_of_pods_received": 0,
                    "areas": [{"zone_large": "Madi-Okollo", "zone_small": "Rhino Camp", "beneficiaries_count": 48, "total_quantity": 17.0, "warehouse_name": "Rhino Camp Store", "agency_name": "WFP Uganda", "warehouse_notification_status": "PENDING", "agency_notification_status": "PENDING"}],
                },
                "notification_log_count": 0,
            },
            user_tz="Asia/Kolkata",
        )
        s6_wait = p_wait["steps"][5]
        self.assertEqual(s6_wait["status"], "Waiting")
        self.assertEqual(s6_wait["tone"], "warning")

        # 3) Really sent (notif_log_count > 0) -> Done (success)
        p_sent = pmh.build_monitoring_payload(
            benefit_type="COMMODITY",
            measurement_unit="kit",
            cycle_meta=base_meta,
            envelopes=base_env,
            batch_payloads=[batch],
            bridge_statuses=[{"no_of_pods_received": None}],
            bridge_monitoring_summary={
                "in_kind_stages": {
                    "geo_resolution": {"status": "PROCESSED", "attempts": 1},
                    "warehouse_allocation": {"status": "PROCESSED", "attempts": 1},
                    "agency_allocation": {"status": "PROCESSED", "attempts": 1},
                    "no_of_pods_received": 17,
                    "areas": [{"zone_large": "Madi-Okollo", "zone_small": "Rhino Camp", "beneficiaries_count": 48, "total_quantity": 17.0, "warehouse_name": "Rhino Camp Store", "agency_name": "WFP Uganda", "warehouse_notification_status": "PROCESSED", "agency_notification_status": "PROCESSED"}],
                },
                "notification_log_count": 6,
            },
            user_tz="Asia/Kolkata",
        )
        s6_sent = p_sent["steps"][5]
        self.assertEqual(s6_sent["status"], "Done")
        self.assertEqual(s6_sent["tone"], "success")
        self.assertIn("6 messages sent", s6_sent["key_numbers"])

    def test_step2_stuck_processing_and_step3_spar_unreachable(self):
        """Step 2 stuck in processing while envelopes exist shows Needs attention; Step 3 distinguishes SPAR unreachable."""
        from datetime import datetime, timezone
        now = datetime(2026, 12, 11, 5, 30, tzinfo=timezone.utc)
        payload = pmh.build_monitoring_payload(
            benefit_type="CASH_DIGITAL",
            measurement_unit="UGX",
            cycle_meta={
                "program_name": "Refugee Individual Cash Assistance Program",
                "cycle_name": "Cycle 4",
                "approval_status": "APPROVED",
                "eligibility_status": "complete",
                "entitlement_status": "complete",
                "envelope_status": "processing",
                "batch_status": "processing",
                "beneficiary_count": 73,
                "entitlement_count": 22,
                "last_update": "2026-12-11T05:10:00Z",
            },
            envelopes=[{"envelope_id": "env-s2-stuck-1", "number_of_beneficiaries": 73, "total_disbursement_quantity": 22000.0}],
            batch_payloads=[[{"entitlement": 1000.0}] * 22 + [{"entitlement": 0.0}] * 51],
            bridge_statuses=[{"funds_available_with_bank": "PENDING_CHECK"}],
            bridge_monitoring_summary={
                "cash_stages": {
                    "account_lookup": {"status": "FAILED", "attempts": 3, "latest_error_code": "SPAR_CONNECT_TIMEOUT"},
                    "funds_check": {"status": "PENDING_CHECK", "attempts": 0},
                    "funds_block": {"status": "PENDING_CHECK", "attempts": 0},
                    "dispatch": {"status": "PENDING", "attempts": 0},
                    "bank_response": {"shipped_count": 0, "reconciled_with_statement_count": 0, "reversed_count": 0},
                },
                "spar_lookup": {"entitled_total": 22, "entitled_resolved": 0, "entitled_unresolved": 22},
            },
            user_tz="Asia/Kolkata",
            now=now,
        )
        pmh.assert_no_pii_in_payload(payload)
        s2 = payload["steps"][1]
        self.assertEqual(s2["status"], "Needs attention")
        self.assertEqual(s2["tone"], "danger")
        self.assertIn("processing", s2["summary"])
        s3 = payload["steps"][2]
        self.assertEqual(s3["status"], "Needs attention")
        self.assertIn("SPAR could not be reached", s3["summary"])

    def test_step4_missing_bank_config_and_zero_accounts_step3_step5_step6(self):
        """Missing sponsor bank shows clear setup message; 0 SPAR accounts gives plain Step 3/5/6 messages."""
        from datetime import datetime, timezone
        now = datetime(2026, 12, 11, 5, 30, tzinfo=timezone.utc)
        # Case A: Step 4 stuck at 0 attempts with unconfigured sponsor bank
        p_nobank = pmh.build_monitoring_payload(
            benefit_type="CASH_DIGITAL",
            measurement_unit="UGX",
            cycle_meta={
                "program_name": "Refugee Individual Cash Assistance Program",
                "cycle_name": "Cycle 5",
                "approval_status": "APPROVED",
                "eligibility_status": "complete",
                "entitlement_status": "complete",
                "envelope_status": "complete",
                "batch_status": "complete",
                "beneficiary_count": 73,
                "entitlement_count": 22,
                "last_update": "2026-12-11T05:00:00Z",
            },
            envelopes=[{"envelope_id": "env-nobank-1", "number_of_beneficiaries": 73, "total_disbursement_quantity": 22000.0}],
            batch_payloads=[[{"entitlement": 1000.0}] * 22 + [{"entitlement": 0.0}] * 51],
            bridge_statuses=[{"funds_available_with_bank": "CHECK_IN_PROGRESS", "funds_available_attempts": 0}],
            bridge_monitoring_summary={
                "cash_stages": {
                    "account_lookup": {"status": "PROCESSED", "attempts": 1},
                    "funds_check": {"status": "CHECK_IN_PROGRESS", "attempts": 0, "timestamp": "2026-12-11T05:10:00Z", "age_seconds": 1200},
                    "funds_block": {"status": "PENDING_CHECK", "attempts": 0},
                    "dispatch": {"status": "PENDING", "attempts": 0},
                    "bank_response": {"shipped_count": 0, "reconciled_with_statement_count": 0, "reversed_count": 0},
                },
                "spar_lookup": {"entitled_total": 22, "entitled_resolved": 11, "entitled_unresolved": 11},
            },
            sponsor_bank_info={"configured": False},
            user_tz="Asia/Kolkata",
            now=now,
        )
        pmh.assert_no_pii_in_payload(p_nobank)
        s4 = p_nobank["steps"][3]
        self.assertEqual(s4["status"], "Needs attention")
        self.assertEqual(
            s4["summary"],
            "The sponsor bank is not set up for this programme. Ask your administrator to complete the bank setup, then create a new cycle.",
        )

        # Case B: 0 of 22 accounts in SPAR -> Step 3, Step 5, and grey Step 6 Nothing to reconcile
        p_zero = pmh.build_monitoring_payload(
            benefit_type="CASH_DIGITAL",
            measurement_unit="UGX",
            cycle_meta={
                "program_name": "Refugee Individual Cash Assistance Program",
                "cycle_name": "Cycle 6",
                "approval_status": "APPROVED",
                "eligibility_status": "complete",
                "entitlement_status": "complete",
                "envelope_status": "complete",
                "batch_status": "complete",
                "beneficiary_count": 73,
                "entitlement_count": 22,
                "last_update": "2026-12-11T05:00:00Z",
            },
            envelopes=[{"envelope_id": "env-zero-1", "number_of_beneficiaries": 73, "total_disbursement_quantity": 22000.0}],
            batch_payloads=[[{"entitlement": 1000.0}] * 22 + [{"entitlement": 0.0}] * 51],
            bridge_statuses=[{"funds_available_with_bank": "FUNDS_AVAILABLE", "funds_blocked_with_bank": "FUNDS_BLOCK_SUCCESS"}],
            bridge_monitoring_summary={
                "cash_stages": {
                    "account_lookup": {"status": "PROCESSED", "attempts": 1, "timestamp": "2026-12-11T05:05:00Z"},
                    "funds_check": {"status": "FUNDS_AVAILABLE", "attempts": 1, "timestamp": "2026-12-11T05:06:00Z"},
                    "funds_block": {"status": "FUNDS_BLOCK_SUCCESS", "attempts": 1, "timestamp": "2026-12-11T05:07:00Z"},
                    "dispatch": {"status": "PROCESSED", "attempts": 1, "timestamp": "2026-12-11T05:08:00Z"},
                    "bank_response": {"shipped_count": 0, "reconciled_with_statement_count": 0, "reversed_count": 0},
                },
                "spar_lookup": {"entitled_total": 22, "entitled_resolved": 0, "entitled_unresolved": 22, "zero_quantity_total": 51},
            },
            sponsor_bank_info={"configured": True, "bank_name": "Stanbic Bank Uganda (Demo)", "account_number": "1000000001"},
            user_tz="Asia/Kolkata",
            now=now,
        )
        pmh.assert_no_pii_in_payload(p_zero)
        self.assertEqual(p_zero["steps"][2]["status"], "Done")
        self.assertIn("0 of 22 entitled accounts found; none registered in SPAR yet.", p_zero["steps"][2]["summary"])
        self.assertEqual(p_zero["steps"][4]["status"], "Done")
        self.assertIn("none of the 22 entitled people have a registered bank account", p_zero["steps"][4]["summary"])
        s6 = p_zero["steps"][5]
        self.assertEqual(s6["status"], "Nothing to reconcile")
        self.assertEqual(s6["tone"], "muted")
        self.assertIn("Nothing to reconcile (0 payments sent, so no bank statement is expected)", s6["summary"])


if __name__ == "__main__":
    unittest.main()
