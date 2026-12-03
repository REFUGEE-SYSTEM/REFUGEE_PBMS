import os
import sys
import unittest

sys.path.insert(
    0,
    os.path.join(os.path.dirname(__file__), "..", "models"),
)

from enrolment_management_helper import (
    detect_duplicate_beneficiaries,
    evaluate_beneficiary_eligibility,
    evaluate_domain_expression,
    export_beneficiaries_to_csv,
)


class TestEnrolmentManagementHelper(unittest.TestCase):
    def test_domain_evaluation(self):
        rec = {
            "gender": "Female",
            "legal_status": "Refugee",
            "nationality": "South Sudanese",
            "record_status": "active",
        }
        ok, failed = evaluate_domain_expression(
            rec, '[("gender", "=", "Female"), ("legal_status", "=", "Refugee")]'
        )
        self.assertTrue(ok)
        self.assertEqual(failed, [])

        ok_or, _ = evaluate_domain_expression(
            rec, '["|", ("gender", "=", "Male"), ("legal_status", "=", "Refugee")]'
        )
        self.assertTrue(ok_or)

        bad, failed_bad = evaluate_domain_expression(
            rec, '[("gender", "=", "Male")]'
        )
        self.assertFalse(bad)
        self.assertTrue(len(failed_bad) == 1)

    def test_malformed_domains_and_unknown_operators_fail_closed(self):
        record = {"gender": "Female"}
        matched, reasons = evaluate_domain_expression(record, "[this is not a domain]")
        self.assertFalse(matched)
        self.assertTrue(any("Invalid eligibility domain syntax" in reason for reason in reasons))

        matched, reasons = evaluate_domain_expression(record, [("gender", "unsupported_operator", "Female")])
        self.assertFalse(matched)
        self.assertTrue(reasons)

        matched, reasons = evaluate_domain_expression(record, ["|", ("gender", "=", "Female")])
        self.assertFalse(matched)
        self.assertTrue(any("Incomplete" in reason for reason in reasons))

        matched, reasons = evaluate_domain_expression(record, ["!"])
        self.assertFalse(matched)
        self.assertTrue(any("Incomplete" in reason for reason in reasons))

    def test_supported_domain_operators_and_missing_values(self):
        record = {
            "record_name": "Amina Hassan",
            "gender": "Female",
            "nationality": "Somali",
            "legal_status": "Recognised Refugee",
            "age": 24,
        }
        cases = [
            ('[("gender", "!=", "Male")]', True),
            ('[("record_name", "ilike", "amina")]', True),
            ('[("record_name", "not ilike", "john")]', True),
            ('[("nationality", "in", ["Somali", "Sudanese"])]', True),
            ('[("legal_status", "not in", ["Asylum Seeker"])]', True),
            ('[("age", ">=", 18)]', True),
            ('[("age", "<", 18)]', False),
            ('[("missing_field", "=", False)]', True),
        ]
        for expression, expected in cases:
            with self.subTest(expression=expression):
                matched, reasons = evaluate_domain_expression(record, expression)
                self.assertEqual(matched, expected, reasons)

    def test_polish_prefix_and_implicit_and_semantics(self):
        record = {"gender": "Female", "age": 24}
        expressions = [
            ('["|", ("gender", "=", "Female"), ("gender", "=", "Male")]', True),
            ('["&", ("gender", "=", "Female"), ("age", ">=", 18)]', True),
            ('["!", ("gender", "=", "Male")]', True),
            ('[("gender", "=", "Female"), ("age", ">=", 18)]', True),
            ('[("gender", "=", "Female"), ("age", "<", 18)]', False),
            ("[]", True),
        ]
        for expression, expected in expressions:
            with self.subTest(expression=expression):
                matched, reasons = evaluate_domain_expression(record, expression)
                self.assertEqual(matched, expected, reasons)

    def test_eligibility_and_rejection_reasons(self):
        rules = [{"name": "Active Refugee", "pbms_domain": '[("legal_status", "=", "Refugee")]'}]
        good = evaluate_beneficiary_eligibility(
            {
                "foundational_id": "FID-1",
                "functional_record_id": "RF-1",
                "legal_status": "Refugee",
                "record_status": "active",
                "lifecycle_status": "alive",
            },
            rules,
        )
        self.assertTrue(good["eligible"])
        self.assertEqual(good["reasons"], [])

        bad = evaluate_beneficiary_eligibility(
            {
                "legal_status": "Asylum Seeker",
                "record_status": "inactive",
            },
            rules,
            zero_entitlement=True,
        )
        self.assertFalse(bad["eligible"])
        self.assertGreaterEqual(len(bad["reasons"]), 4)
        self.assertTrue(any("Active Refugee" in r for r in bad["reasons"]))
        self.assertTrue(any("Zero entitlement" in r for r in bad["reasons"]))

    def test_duplicate_detection_and_csv(self):
        rows = [
            {
                "internal_record_id": "1",
                "functional_record_id": "RF-001",
                "foundational_id": "NID-99",
                "record_name": "Amina Hassan",
                "birth_date": "1995-03-10",
                "gender": "Female",
                "nationality": "Somali",
                "legal_status": "Refugee",
                "eligibility_status": "ELIGIBLE",
                "ineligibility_reasons": [],
            },
            {
                "internal_record_id": "2",
                "functional_record_id": "RF-002",
                "foundational_id": "NID-99",
                "record_name": "amina   hassan",
                "birth_date": "1995-03-10",
                "gender": "Female",
                "nationality": "Somali",
                "legal_status": "Refugee",
                "eligibility_status": "INELIGIBLE",
                "ineligibility_reasons": ["=bad_formula"],
            },
            {
                "internal_record_id": "3",
                "functional_record_id": "RF-003",
                "foundational_id": "NID-100",
                "record_name": "John Doe",
                "birth_date": "1988-01-01",
                "gender": "Male",
                "nationality": "Congolese",
                "legal_status": "Refugee",
                "eligibility_status": "ELIGIBLE",
                "ineligibility_reasons": [],
            },
        ]
        dups = detect_duplicate_beneficiaries(rows)
        self.assertTrue(dups["1"]["is_duplicate"])
        self.assertTrue(dups["2"]["is_duplicate"])
        self.assertFalse(dups["3"]["is_duplicate"])
        rows[0].update(dups["1"])
        rows[1].update(dups["2"])
        rows[2].update(dups["3"])

        csv_text = export_beneficiaries_to_csv(rows)
        self.assertIn("Functional ID", csv_text)
        self.assertIn("'=bad_formula", csv_text)
        self.assertIn("Duplicate Foundational ID", csv_text)


if __name__ == "__main__":
    unittest.main()
