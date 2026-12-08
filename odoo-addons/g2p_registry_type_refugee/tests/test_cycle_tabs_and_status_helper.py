import json
import os
import sys
import unittest

sys.path.insert(
    0,
    os.path.join(os.path.dirname(__file__), "..", "models"),
)

from cycle_tabs_and_status_helper import (
    build_disbursement_list_rows,
    build_processing_scorecard,
    compute_bank_details_summary,
    compute_percentage,
    format_process_status_label,
    format_workflow_status_label,
)


class TestCycleTabsAndStatusHelper(unittest.TestCase):
    def test_compute_percentage(self):
        self.assertEqual(compute_percentage(0, 10), 0)
        self.assertEqual(compute_percentage(3, 10), 30)
        self.assertEqual(compute_percentage(10, 10), 100)
        self.assertEqual(compute_percentage(15, 10), 100)
        self.assertIsNone(compute_percentage(5, 0))
        self.assertIsNone(compute_percentage(None, 10))
        self.assertIsNone(compute_percentage(-1, 10))

    def test_label_mappings(self):
        self.assertEqual(format_workflow_status_label("PENDING"), "Waiting for Approval")
        self.assertEqual(format_workflow_status_label("APPROVED"), "Approved")
        self.assertEqual(format_workflow_status_label("REJECTED"), "Rejected")

        self.assertEqual(format_process_status_label("pending", 0, 10), "Processing")
        self.assertEqual(format_process_status_label("pending", 4, 10), "Processing (40%)")
        self.assertEqual(format_process_status_label("processing", 10, 10), "Processing (100%)")
        self.assertEqual(format_process_status_label("complete", 4, 10), "complete")
        self.assertEqual(format_process_status_label("failed", 0, 10), "failed")
        self.assertEqual(format_process_status_label("not_applicable"), "not_applicable")

    def test_bank_details_cash_and_inkind(self):
        batch_json = json.dumps(
            [
                {"beneficiary_id": "b1", "entitlement": 50},
                {"beneficiary_id": "b2", "entitlement": 50},
                {"beneficiary_id": "b3", "entitlement": 0},
            ]
        )
        res = compute_bank_details_summary(
            benefit_type="CASH_DIGITAL",
            measurement_unit="UGX",
            envelopes=[{"number_of_beneficiaries": 3, "total_disbursement_quantity": 100}],
            batch_payloads=[batch_json],
            bridge_statuses=[
                {
                    "funds_available_with_bank": "FUNDS_AVAILABLE",
                    "funds_blocked_with_bank": "FUNDS_BLOCK_SUCCESS",
                    "number_of_disbursements_shipped": 2,
                    "number_of_disbursements_reconciled": 1,
                    "number_of_disbursements_reversed": 0,
                }
            ],
        )
        self.assertFalse(res["is_inkind"])
        self.assertEqual(res["allocated_amount"], "100 UGX")
        self.assertIn("2 beneficiaries (100 UGX)", res["selected_summary"])
        self.assertIn("1 beneficiaries (1 zero entitlement)", res["unselected_summary"])
        self.assertIn("2 disbursements (100 UGX)", res["sent_summary"])
        self.assertIn("0 disbursements", res["not_sent_summary"])
        self.assertIn("bank amount not available to PBMS", res["funds_blocked_display"])

        inkind = compute_bank_details_summary(
            benefit_type="COMMODITY",
            measurement_unit="1",
            envelopes=[],
            batch_payloads=[],
            bridge_statuses=[],
        )
        self.assertTrue(inkind["is_inkind"])
        self.assertEqual(inkind["allocated_amount"], "Not applicable (in-kind programme)")

    def test_disbursement_list_filter_search_and_inkind(self):
        regs = [
            {"internal_record_id": "b1", "functional_record_id": "RF-001", "record_name": "Alice A"},
            {"internal_record_id": "b2", "functional_record_id": "RF-002", "record_name": "Bob B"},
        ]
        batch = json.dumps(
            [
                {"beneficiary_id": "b1", "entitlement": 50},
                {"beneficiary_id": "b2", "entitlement": 0},
            ]
        )
        rows, counts = build_disbursement_list_rows(
            registrants=regs,
            batch_payloads=[batch],
            measurement_unit="UGX",
            benefit_type="CASH_DIGITAL",
            overall_dispatch_status="sent",
            last_update="2026-11-29 10:00",
        )
        self.assertEqual(len(rows), 2)
        self.assertEqual(counts["Sent to bank (Overall only)"], 1)
        self.assertEqual(counts["Not entitled"], 1)

        filtered, _ = build_disbursement_list_rows(
            registrants=regs,
            batch_payloads=[batch],
            measurement_unit="1",
            benefit_type="COMMODITY",
            benefit_code_mnemonic="Wheelchair",
            overall_dispatch_status="queued",
            status_filter="not_entitled",
            search_query="bob",
        )
        self.assertEqual(len(filtered), 1)
        self.assertEqual(filtered[0]["functional_id"], "RF-002")
        self.assertEqual(filtered[0]["entitlement_display"], "0 units (Wheelchair)")

    def test_disbursement_list_inkind_vs_cash_wording(self):
        regs = [
            {"internal_record_id": "b1", "functional_record_id": "RF-001", "record_name": "Alice A"},
        ]
        batch = json.dumps([{"beneficiary_id": "b1", "entitlement": 1}])

        # COMMODITY queued
        rows_q, _ = build_disbursement_list_rows(
            registrants=regs,
            batch_payloads=[batch],
            measurement_unit="kit",
            benefit_type="COMMODITY",
            overall_dispatch_status="queued",
        )
        self.assertEqual(rows_q[0]["status_display"], "Queued (Overall only)")
        self.assertEqual(
            rows_q[0]["reason_note"],
            "Pending warehouse/agency dispatch (per-person status unavailable)",
        )

        # COMMODITY sent
        rows_s, counts_s = build_disbursement_list_rows(
            registrants=regs,
            batch_payloads=[batch],
            measurement_unit="kit",
            benefit_type="COMMODITY",
            overall_dispatch_status="sent",
        )
        self.assertEqual(rows_s[0]["status_display"], "Dispatched to warehouse/agency")
        self.assertIn("Dispatched to warehouse/agency", rows_s[0]["reason_note"])
        self.assertEqual(counts_s["Dispatched to warehouse/agency"], 1)

        # CASH_DIGITAL unchanged
        cash_q, _ = build_disbursement_list_rows(
            registrants=regs,
            batch_payloads=[batch],
            measurement_unit="UGX",
            benefit_type="CASH_DIGITAL",
            overall_dispatch_status="queued",
        )
        self.assertEqual(cash_q[0]["reason_note"], "Pending bank dispatch (per-person status unavailable)")

        cash_s, _ = build_disbursement_list_rows(
            registrants=regs,
            batch_payloads=[batch],
            measurement_unit="UGX",
            benefit_type="CASH_DIGITAL",
            overall_dispatch_status="sent",
        )
        self.assertEqual(cash_s[0]["status_display"], "Sent to bank (Overall only)")
        self.assertEqual(
            cash_s[0]["reason_note"],
            "Envelope shipped to bank (per-person status unavailable)",
        )

    def test_processing_scorecard(self):
        disb_failed = build_processing_scorecard(
            list_stage="disbursement",
            eligibility_status="failed",
            eligibility_attempts=5,
            eligibility_error="'NoneType' object is not iterable",
            computation_status="not_applicable",
            envelope_status="not_applicable",
            batch_status="not_applicable",
            beneficiary_count=0,
            total_entitlements=0,
            envelope_count=0,
            batch_count=0,
        )
        self.assertIn("0%", disb_failed["summary"])
        self.assertIn("No approved Enrolment Cycle exists", disb_failed["html"])
        self.assertIn("attempt 5", disb_failed["html"])

        disb_retry = build_processing_scorecard(
            list_stage="disbursement",
            eligibility_status="failed",
            eligibility_attempts=5,
            eligibility_error="'NoneType' object is not iterable",
            has_approved_enrolment=True,
        )
        self.assertIn("Retry Failed Task", disb_retry["html"])

        disb_done = build_processing_scorecard(
            list_stage="disbursement",
            eligibility_status="complete",
            eligibility_attempts=1,
            eligibility_error="",
            computation_status="complete",
            envelope_status="complete",
            batch_status="complete",
            beneficiary_count=18,
            total_entitlements=18,
            envelope_count=1,
            batch_count=1,
        )
        self.assertEqual(disb_done["percentage"], 100)
        self.assertIn("100%", disb_done["summary"])
        self.assertIn("18 entitled of 18 checked", disb_done["html"])


if __name__ == "__main__":
    unittest.main()
