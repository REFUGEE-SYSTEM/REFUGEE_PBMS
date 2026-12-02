import os
import sys
import unittest

sys.path.insert(
    0,
    os.path.join(os.path.dirname(__file__), "..", "models"),
)

from program_enhancements_helper import (
    build_program_summary_html,
    build_unique_copy_mnemonic,
    normalize_program_status_label,
)


class TestProgramEnhancementsHelper(unittest.TestCase):
    def test_status_labels(self):
        self.assertEqual(normalize_program_status_label("DRAFT"), "Draft")
        self.assertEqual(normalize_program_status_label("ACTIVE"), "Active")
        self.assertEqual(normalize_program_status_label("PAUSED"), "Suspended")
        self.assertEqual(normalize_program_status_label("SUSPENDED"), "Suspended")
        self.assertEqual(normalize_program_status_label("CLOSED"), "Completed")
        self.assertEqual(normalize_program_status_label("COMPLETED"), "Completed")

    def test_unique_copy_mnemonic(self):
        self.assertEqual(
            build_unique_copy_mnemonic("EDU_FUND", ["EDU_FUND"]),
            "EDU_FUND_COPY",
        )
        self.assertEqual(
            build_unique_copy_mnemonic("EDU_FUND", ["EDU_FUND", "EDU_FUND_COPY"]),
            "EDU_FUND_COPY_2",
        )
        self.assertEqual(
            build_unique_copy_mnemonic(
                "EDU_FUND_COPY_2",
                ["EDU_FUND", "EDU_FUND_COPY", "EDU_FUND_COPY_2"],
            ),
            "EDU_FUND_COPY_3",
        )

    def test_build_program_summary_html(self):
        html = build_program_summary_html({
            "program_mnemonic": "REFUGEE_CASH_<TEST>",
            "description": "Emergency Cash",
            "target_registry": "Refugees",
            "program_status": "DRAFT",
            "enrollment_frequency": "Monthly",
            "disbursement_frequency": "Monthly",
            "last_draft_saved_at": "2026-12-01 12:00:00",
            "benefit_codes": ["CASH (1000)"],
            "eligibility_rules": ["Age > 18"],
            "entitlement_rules": ["Flat 500"],
            "enrolment_stages": ["#1 Reviewer"],
            "disbursement_stages": ["#1 Finance"],
            "enrollment_cycle_count": 2,
            "disbursement_cycle_count": 1,
            "create_uid": "admin",
            "create_date": "2026-11-30",
            "write_uid": "admin",
            "write_date": "2026-12-01",
        })
        self.assertIn("REFUGEE_CASH_&lt;TEST&gt;", html)
        self.assertIn("Draft", html)
        self.assertIn("Last Draft Saved: 2026-12-01 12:00:00", html)
        self.assertIn("Eligibility Rules (1)", html)
        self.assertIn("2 / 1", html)


if __name__ == "__main__":
    unittest.main()
