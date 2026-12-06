import json
import sys
import unittest
from pathlib import Path

MODELS_DIR = Path(__file__).resolve().parents[1] / "models"
sys.path.insert(0, str(MODELS_DIR))

from envelope_funds_helper import (  # noqa: E402
    compute_envelope_entitlement_and_funds,
    format_quantity_with_unit,
    parse_entitled_count_from_batches,
)


class EnvelopeFundsHelperTests(unittest.TestCase):
    def test_zero_quantity_rows_counted_accurately(self):
        rows = [{"entitlement": 50.0} for _ in range(10)] + [
            {"entitlement": 0.0} for _ in range(3)
        ]
        entitled = parse_entitled_count_from_batches([json.dumps(rows)])
        self.assertEqual(entitled, 10)
        res = compute_envelope_entitlement_and_funds(
            benefit_type="CASH_DIGITAL",
            measurement_unit="UGX",
            number_of_beneficiaries_declared=13,
            total_disbursement_quantity_declared="500 UGX",
            funds_blocked_with_bank="FUNDS_BLOCK_SUCCESS",
            entitled_count=entitled,
        )
        self.assertEqual(res["people_entitled_display"], "10 (of 13 declared)")
        self.assertEqual(res["total_fund_display"], "500 UGX")
        self.assertEqual(
            res["blocked_fund_label"],
            "Blocked fund (equals declared total; bank amount not available to PBMS)",
        )
        self.assertEqual(res["blocked_fund_display"], "500 UGX")
        self.assertEqual(res["remaining_fund_display"], "0 UGX")

    def test_no_block_yet_shows_not_yet_available(self):
        res = compute_envelope_entitlement_and_funds(
            benefit_type="CASH_DIGITAL",
            measurement_unit="UGX",
            number_of_beneficiaries_declared=5,
            total_disbursement_quantity_declared=1000,
            funds_blocked_with_bank="PENDING_CHECK",
            entitled_count=None,
        )
        self.assertEqual(res["people_entitled_display"], "-")
        self.assertEqual(res["total_fund_display"], "1,000 UGX")
        self.assertEqual(res["blocked_fund_display"], "Not yet available")
        self.assertIsNone(res["remaining_fund_display"])

    def test_inkind_envelope_shows_units_and_na(self):
        rows = [{"entitlement": 1.0} for _ in range(14)]
        entitled = parse_entitled_count_from_batches([json.dumps(rows)])
        res = compute_envelope_entitlement_and_funds(
            benefit_type="COMMODITY",
            measurement_unit="1",
            number_of_beneficiaries_declared=14,
            total_disbursement_quantity_declared="14 1",
            funds_blocked_with_bank=None,
            entitled_count=entitled,
            benefit_code_mnemonic="Wheelchair",
        )
        self.assertEqual(res["people_entitled_display"], "14 (of 14 declared)")
        self.assertEqual(res["total_fund_display"], "14 units (Wheelchair)")
        self.assertEqual(res["blocked_fund_label"], "Blocked fund")
        self.assertEqual(res["blocked_fund_display"], "N/A (in-kind)")
        self.assertIsNone(res["remaining_fund_display"])

        res_no_mnemonic = compute_envelope_entitlement_and_funds(
            benefit_type="COMMODITY",
            measurement_unit="",
            number_of_beneficiaries_declared=14,
            total_disbursement_quantity_declared=14,
            funds_blocked_with_bank=None,
            entitled_count=entitled,
        )
        self.assertEqual(res_no_mnemonic["total_fund_display"], "14 units")

    def test_batch_with_zero_entitled_rows_shows_zero_of_declared(self):
        rows = [{"entitlement": 0.0} for _ in range(5)]
        entitled = parse_entitled_count_from_batches([json.dumps(rows)])
        self.assertEqual(entitled, 0)
        res = compute_envelope_entitlement_and_funds(
            benefit_type="CASH_DIGITAL",
            measurement_unit="UGX",
            number_of_beneficiaries_declared=5,
            total_disbursement_quantity_declared="0 UGX",
            funds_blocked_with_bank="PENDING_CHECK",
            entitled_count=entitled,
        )
        self.assertEqual(res["people_entitled_display"], "0 (of 5 declared)")

    def test_python_repr_single_quote_batch_string_supported(self):
        rows = [{"entitlement": 50.0} for _ in range(10)] + [
            {"entitlement": 0.0} for _ in range(3)
        ]
        self.assertEqual(parse_entitled_count_from_batches([str(rows)]), 10)

    def test_rounding_and_currency_formatting(self):
        self.assertEqual(format_quantity_with_unit(500.0, "UGX"), "500 UGX")
        self.assertEqual(format_quantity_with_unit(1234.5, "UGX"), "1,234.50 UGX")
        self.assertEqual(format_quantity_with_unit(1000.004, ""), "1,000")

    def test_summary_report_received_labels_clarified(self):
        import os
        import xml.etree.ElementTree as ET

        xml_path = os.path.join(
            os.path.dirname(__file__),
            "..",
            "views",
            "disbursement_envelope_summary_report_ext.xml",
        )
        tree = ET.parse(xml_path)
        strongs = [el.text for el in tree.findall(".//strong") if el.text]
        self.assertIn("No. of Beneficiaries Received by Bridge (declared):", strongs)
        self.assertIn("No. of Disbursements Received by Bridge (declared):", strongs)


if __name__ == "__main__":
    unittest.main()
