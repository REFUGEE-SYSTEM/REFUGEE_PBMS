"""Unit, language, PII, and PDF tests for final_report_helper.py."""

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import types
import unittest
from datetime import datetime, timezone

_MODELS_DIR = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "models")
)


def _load_mod(name):
    path = os.path.join(_MODELS_DIR, f"{name}.py")
    spec = importlib.util.spec_from_file_location(f"_fr_pkg.{name}", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[f"_fr_pkg.{name}"] = mod
    spec.loader.exec_module(mod)
    return mod


if "_fr_pkg" not in sys.modules:
    pkg = types.ModuleType("_fr_pkg")
    pkg.__path__ = [_MODELS_DIR]
    sys.modules["_fr_pkg"] = pkg

_load_mod("cycle_tabs_and_status_helper")
pmh = _load_mod("process_monitoring_helper")
frh = _load_mod("final_report_helper")


class FinalReportTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 8, 6, 0, 0, tzinfo=timezone.utc)

    def _base_cycle_meta(self, **overrides):
        meta = {
            "wizard_id": 405,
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
            "created_on": "2026-12-07 06:05:09",
            "created_by": "Administrator",
            "approved_on": "2026-12-07 06:06:16",
            "last_update": "2026-12-07 06:47:36",
        }
        meta.update(overrides)
        return meta

    def test_cash_complete_with_unregistered_accounts(self):
        batch = json.dumps(
            [{"beneficiary_id": f"e{i}", "entitlement": 1000} for i in range(22)]
            + [{"beneficiary_id": f"z{i}", "entitlement": 0} for i in range(51)]
        )
        mon = pmh.build_monitoring_payload(
            benefit_type="CASH_DIGITAL",
            measurement_unit="UGX",
            cycle_meta=self._base_cycle_meta(),
            envelopes=[{"envelope_id": "691afb91-f96b-441e-afb9-0b039116c599", "number_of_beneficiaries": 73, "total_disbursement_quantity": 22000}],
            batch_payloads=[batch],
            bridge_statuses=[{"funds_available_with_bank": "FUNDS_AVAILABLE", "funds_blocked_with_bank": "FUNDS_BLOCK_SUCCESS", "number_of_disbursements_shipped": 11, "number_of_disbursements_reconciled": 20, "number_of_disbursements_reversed": 0}],
            bridge_monitoring_summary={
                "cash_stages": {
                    "account_lookup": {"status": "PROCESSED", "timestamp": "2026-12-07T06:06:20Z", "attempts": 1},
                    "funds_check": {"status": "FUNDS_AVAILABLE", "timestamp": "2026-12-07T06:47:20Z", "attempts": 1},
                    "funds_block": {"status": "FUNDS_BLOCK_SUCCESS", "timestamp": "2026-12-07T06:47:23Z", "attempts": 1},
                    "dispatch": {"status": "PROCESSED", "timestamp": "2026-12-07T06:47:26Z", "attempts": 1},
                    "bank_response": {"shipped_count": 11, "reconciled_with_statement_count": 11, "reconciled_with_statement_amount": 11000.0, "reconciled_zero_quantity_count": 9, "reversed_count": 0, "statement_count": 1, "latest_statement_timestamp": "2026-12-07T06:47:34Z"},
                },
                "spar_lookup": {"entitled_total": 22, "entitled_resolved": 11, "entitled_unresolved": 11, "zero_quantity_total": 51, "zero_quantity_resolved": 9, "zero_quantity_unresolved": 42},
                "failure_categories": {"Missing registered bank account": 11},
            },
            user_tz="Asia/Kolkata",
            now=self.now,
        )
        rep = frh.build_final_report_payload(
            monitoring_payload=mon,
            cycle_meta=self._base_cycle_meta(),
            generated_by="Administrator",
            user_tz="Asia/Kolkata",
            now=self.now,
        )
        self.assertEqual(rep["status_line"], "Complete")
        self.assertEqual(rep["filename"], "Final_Report_RICAP_Cycle_2_2026-12-08.pdf")
        flat = {r["label"]: r["value"] for s in rep["sections"] for r in s["rows"]}
        self.assertEqual(flat["Envelope reference"], "691afb91")
        self.assertEqual(flat["Entitled people with a registered bank account"], "11 of 22")
        self.assertEqual(flat["Payments sent"], "11 payments (11,000 UGX)")
        self.assertEqual(flat["Entitled people not paid"], "11 people (no registered bank account)")
        html_doc = frh.render_final_report_html(rep)
        frh.assert_final_report_clean(rep, html_doc)

    def test_cash_complete(self):
        batch_all = json.dumps([{"beneficiary_id": f"e{i}", "entitlement": 1000} for i in range(5)])
        mon_all = pmh.build_monitoring_payload(
            benefit_type="CASH_DIGITAL",
            measurement_unit="UGX",
            cycle_meta=self._base_cycle_meta(beneficiary_count=5, entitlement_count=5),
            envelopes=[{"envelope_id": "aaaa1111-0000-0000-0000-000000000001", "number_of_beneficiaries": 5, "total_disbursement_quantity": 5000}],
            batch_payloads=[batch_all],
            bridge_statuses=[{"funds_available_with_bank": "FUNDS_AVAILABLE", "funds_blocked_with_bank": "FUNDS_BLOCK_SUCCESS", "number_of_disbursements_shipped": 5, "number_of_disbursements_reconciled": 5, "number_of_disbursements_reversed": 0}],
            bridge_monitoring_summary={
                "cash_stages": {
                    "account_lookup": {"status": "PROCESSED", "attempts": 1},
                    "funds_check": {"status": "FUNDS_AVAILABLE", "attempts": 1},
                    "funds_block": {"status": "FUNDS_BLOCK_SUCCESS", "attempts": 1},
                    "dispatch": {"status": "PROCESSED", "attempts": 1},
                    "bank_response": {"shipped_count": 5, "reconciled_with_statement_count": 5, "reconciled_with_statement_amount": 5000.0, "reconciled_zero_quantity_count": 0, "reversed_count": 0, "statement_count": 1, "latest_statement_timestamp": "2026-12-07T06:47:34Z"},
                },
                "spar_lookup": {"entitled_total": 5, "entitled_resolved": 5, "entitled_unresolved": 0},
            },
            now=self.now,
        )
        rep_all = frh.build_final_report_payload(monitoring_payload=mon_all, cycle_meta=self._base_cycle_meta(beneficiary_count=5), generated_by="Staff Officer", now=self.now)
        self.assertEqual(rep_all["status_line"], "Complete")
        flat_all = {r["label"]: r["value"] for s in rep_all["sections"] for r in s["rows"]}
        self.assertEqual(flat_all["Entitled people with a registered bank account"], "5 of 5")
        self.assertEqual(flat_all["Payments sent"], "5 payments (5,000 UGX)")
        self.assertEqual(flat_all["Entitled people not paid"], "0 people")
        self.assertEqual(flat_all["Status"], "Nothing needs attention")
        frh.assert_final_report_clean(rep_all, frh.render_final_report_html(rep_all))

    def test_nobody_entitled(self):
        batch_zero = json.dumps([{"beneficiary_id": f"z{i}", "entitlement": 0} for i in range(10)])
        mon_zero = pmh.build_monitoring_payload(
            benefit_type="CASH_DIGITAL",
            measurement_unit="UGX",
            cycle_meta=self._base_cycle_meta(beneficiary_count=10, entitlement_count=0),
            envelopes=[{"envelope_id": "bbbb2222-0000-0000-0000-000000000002", "number_of_beneficiaries": 10, "total_disbursement_quantity": 0}],
            batch_payloads=[batch_zero],
            bridge_statuses=[{"funds_available_with_bank": "FUNDS_AVAILABLE", "funds_blocked_with_bank": "FUNDS_BLOCK_SUCCESS", "number_of_disbursements_shipped": 0, "number_of_disbursements_reconciled": 10, "number_of_disbursements_reversed": 0}],
            bridge_monitoring_summary={
                "cash_stages": {
                    "account_lookup": {"status": "PROCESSED", "attempts": 1},
                    "funds_check": {"status": "FUNDS_AVAILABLE", "attempts": 1},
                    "funds_block": {"status": "FUNDS_BLOCK_SUCCESS", "attempts": 1},
                    "dispatch": {"status": "PROCESSED", "attempts": 1},
                    "bank_response": {"shipped_count": 0, "reconciled_with_statement_count": 0, "reconciled_with_statement_amount": 0.0, "reconciled_zero_quantity_count": 10, "reversed_count": 0, "statement_count": 0},
                },
                "spar_lookup": {"entitled_total": 0, "entitled_resolved": 0, "entitled_unresolved": 0},
            },
            now=self.now,
        )
        rep_zero = frh.build_final_report_payload(monitoring_payload=mon_zero, cycle_meta=self._base_cycle_meta(beneficiary_count=10), generated_by="Staff Officer", now=self.now)
        flat_zero = {r["label"]: r["value"] for s in rep_zero["sections"] for r in s["rows"]}
        self.assertEqual(flat_zero["People entitled"], "0 people")
        self.assertEqual(flat_zero["Entitled people not paid"], "0 people (no one on the list is entitled)")
        frh.assert_final_report_clean(rep_zero, frh.render_final_report_html(rep_zero))

    def test_inkind_complete(self):
        batch_ik = json.dumps(
            [{"beneficiary_id": f"e{i}", "entitlement": 1} for i in range(13)]
            + [{"beneficiary_id": f"z{i}", "entitlement": 0} for i in range(35)]
        )
        mon_ik = pmh.build_monitoring_payload(
            benefit_type="COMMODITY",
            measurement_unit="kit",
            cycle_meta=self._base_cycle_meta(program_name="Refugee Women & Children Nutrition Support Program", cycle_name="Cycle 4", beneficiary_count=48, entitlement_count=13),
            envelopes=[{"envelope_id": "8d8a12f5-68fd-44b9-a843-769b94eaa789", "number_of_beneficiaries": 48, "total_disbursement_quantity": 13}],
            batch_payloads=[batch_ik],
            bridge_statuses=[{"no_of_pods_received": None}],
            bridge_monitoring_summary={
                "in_kind_stages": {
                    "geo_resolution": {"status": "PROCESSED", "attempts": 1},
                    "warehouse_allocation": {"status": "PROCESSED", "attempts": 1},
                    "agency_allocation": {"status": "PROCESSED", "attempts": 1},
                    "no_of_pods_received": 13,
                    "pod_confirmed_at": "2026-12-09T06:00:00Z",
                    "areas": [
                        {"zone_large": "Madi-Okollo", "zone_small": "Rhino Camp", "beneficiaries_count": 48, "total_quantity": 13.0, "warehouse_name": "Rhino Camp Store", "agency_name": "WFP Uganda"},
                    ],
                },
                "notification_log_count": 0,
            },
            now=self.now,
        )
        rep_ik = frh.build_final_report_payload(monitoring_payload=mon_ik, cycle_meta=self._base_cycle_meta(program_name="Refugee Women & Children Nutrition Support Program", cycle_name="Cycle 4", beneficiary_count=48), generated_by="Administrator", now=self.now)
        self.assertEqual(rep_ik["status_line"], "Complete")
        flat_ik = {r["label"]: r["value"] for s in rep_ik["sections"] for r in s["rows"]}
        self.assertIn("Rhino Camp Store", flat_ik["Warehouses assigned"])
        self.assertIn("WFP Uganda", flat_ik["Agencies assigned"])
        self.assertEqual(flat_ik["Total declared"], "13 kits")
        self.assertNotIn("UGX", frh.render_final_report_html(rep_ik))
        frh.assert_final_report_clean(rep_ik, frh.render_final_report_html(rep_ik))

    def test_in_progress(self):
        batch = json.dumps([{"beneficiary_id": f"e{i}", "entitlement": 1000} for i in range(10)])
        mon_prog = pmh.build_monitoring_payload(
            benefit_type="CASH_DIGITAL",
            measurement_unit="UGX",
            cycle_meta=self._base_cycle_meta(approval_status="APPROVED", beneficiary_count=10, entitlement_count=10),
            envelopes=[{"envelope_id": "cccc3333-0000-0000-0000-000000000003", "number_of_beneficiaries": 10, "total_disbursement_quantity": 10000}],
            batch_payloads=[batch],
            bridge_statuses=[{"funds_available_with_bank": "FUNDS_AVAILABLE", "funds_blocked_with_bank": "PENDING"}],
            bridge_monitoring_summary={
                "cash_stages": {
                    "account_lookup": {"status": "PROCESSED", "attempts": 1},
                    "funds_check": {"status": "FUNDS_AVAILABLE", "attempts": 1},
                    "funds_block": {"status": "PENDING", "attempts": 0},
                    "dispatch": {"status": "PENDING", "attempts": 0},
                    "bank_response": {"shipped_count": 0, "reconciled_with_statement_count": 0, "reconciled_with_statement_amount": 0.0, "reconciled_zero_quantity_count": 0, "reversed_count": 0, "statement_count": 0},
                },
                "spar_lookup": {"entitled_total": 10, "entitled_resolved": 10, "entitled_unresolved": 0},
            },
            now=self.now,
        )
        rep_prog = frh.build_final_report_payload(monitoring_payload=mon_prog, cycle_meta=self._base_cycle_meta(beneficiary_count=10), generated_by="Administrator", now=self.now)
        self.assertEqual(rep_prog["status_line"], "In progress: figures may still change")
        flat_prog = {r["label"]: r["value"] for s in rep_prog["sections"] for r in s["rows"]}
        self.assertEqual(flat_prog["Entitled people with a registered bank account"], "10 of 10")
        self.assertEqual(flat_prog["Payments sent"], "0 payments")
        frh.assert_final_report_clean(rep_prog, frh.render_final_report_html(rep_prog))

    def test_bridge_feed_unavailable(self):
        mon_down = pmh.build_monitoring_payload(
            benefit_type="CASH_DIGITAL",
            measurement_unit="UGX",
            cycle_meta=self._base_cycle_meta(approval_status="PENDING", envelope_status="pending", batch_status="pending"),
            envelopes=[{"envelope_id": "691afb91-f96b-441e-afb9-0b039116c599", "number_of_beneficiaries": 73, "total_disbursement_quantity": 22000}],
            batch_payloads=[],
            bridge_statuses=[],
            bridge_unavailable_reason="Bridge monitoring feed timed out",
            now=self.now,
        )
        rep_down = frh.build_final_report_payload(monitoring_payload=mon_down, cycle_meta=self._base_cycle_meta(approval_status="PENDING"), generated_by="Administrator", now=self.now)
        self.assertEqual(rep_down["status_line"], "In progress: figures may still change")
        flat_down = {r["label"]: r["value"] for s in rep_down["sections"] for r in s["rows"]}
        self.assertEqual(flat_down["Payments sent"], "Not available right now")
        frh.assert_final_report_clean(rep_down, frh.render_final_report_html(rep_down))

    def test_language_and_pii_guards(self):
        bad_payload = {
            "sections": [{"title": "DETAILS", "rows": [{"label": "Note", "value": "Check CASH_DIGITAL spar_lookup"}]}]
        }
        with self.assertRaises(AssertionError):
            frh.assert_final_report_clean(bad_payload, "<html><body>Check CASH_DIGITAL</body></html>")
        pii_payload = {
            "beneficiary_name": "Jane Doe",
            "sections": [{"title": "DETAILS", "rows": [{"label": "Note", "value": "Check"}]}],
        }
        with self.assertRaises(AssertionError):
            frh.assert_final_report_clean(pii_payload, "<html><body>Clean</body></html>")

    def test_pdf_generation_and_text(self):
        batch = json.dumps(
            [{"beneficiary_id": f"e{i}", "entitlement": 1000} for i in range(22)]
            + [{"beneficiary_id": f"z{i}", "entitlement": 0} for i in range(51)]
        )
        mon = pmh.build_monitoring_payload(
            benefit_type="CASH_DIGITAL",
            measurement_unit="UGX",
            cycle_meta=self._base_cycle_meta(),
            envelopes=[{"envelope_id": "691afb91-f96b-441e-afb9-0b039116c599", "number_of_beneficiaries": 73, "total_disbursement_quantity": 22000}],
            batch_payloads=[batch],
            bridge_statuses=[{"funds_available_with_bank": "FUNDS_AVAILABLE", "funds_blocked_with_bank": "FUNDS_BLOCK_SUCCESS", "number_of_disbursements_shipped": 11, "number_of_disbursements_reconciled": 20, "number_of_disbursements_reversed": 0}],
            bridge_monitoring_summary={
                "cash_stages": {
                    "account_lookup": {"status": "PROCESSED", "attempts": 1},
                    "funds_check": {"status": "FUNDS_AVAILABLE", "attempts": 1},
                    "funds_block": {"status": "FUNDS_BLOCK_SUCCESS", "attempts": 1},
                    "dispatch": {"status": "PROCESSED", "attempts": 1},
                    "bank_response": {"shipped_count": 11, "reconciled_with_statement_count": 11, "reconciled_with_statement_amount": 11000.0, "reconciled_zero_quantity_count": 9, "reversed_count": 0, "statement_count": 1, "latest_statement_timestamp": "2026-12-07T06:47:34Z"},
                },
                "spar_lookup": {"entitled_total": 22, "entitled_resolved": 11, "entitled_unresolved": 11},
                "failure_categories": {"Missing registered bank account": 11},
            },
            user_tz="Asia/Kolkata",
            now=self.now,
        )
        rep = frh.build_final_report_payload(monitoring_payload=mon, cycle_meta=self._base_cycle_meta(), generated_by="Administrator", user_tz="Asia/Kolkata", now=self.now)
        html_doc = frh.render_final_report_html(rep, include_toolbar=False)
        with tempfile.TemporaryDirectory() as tmpdir:
            html_path = os.path.join(tmpdir, "report.html")
            pdf_path = os.path.join(tmpdir, "report.pdf")
            with open(html_path, "w", encoding="utf-8") as f:
                f.write(html_doc)
            subprocess.run(
                ["wkhtmltopdf", "--quiet", "--page-size", "A4", "--orientation", "Portrait", html_path, pdf_path],
                check=True,
            )
            with open(pdf_path, "rb") as f:
                pdf_bytes = f.read()
            self.assertTrue(len(pdf_bytes) > 1000)
            self.assertTrue(pdf_bytes.startswith(b"%PDF"))
            txt = subprocess.check_output(["pdftotext", pdf_path, "-"], text=True)
            self.assertIn("Final Report", txt)
            self.assertIn("73 people", txt)
            self.assertIn("22 people", txt)
            self.assertIn("11 of 22", txt)
            self.assertIn("11 payments (11,000 UGX)", txt)
            self.assertNotIn("_", txt)

    def test_inkind_delivery_confirmation_states(self):
        batch_ik = json.dumps([{"beneficiary_id": f"r{i}", "entitlement": 1} for i in range(17)] + [{"beneficiary_id": f"z{i}", "entitlement": 0} for i in range(31)])
        for pods, expected_status in (
            (0, "Awaiting delivery confirmation (0 of 17)"),
            (12, "Awaiting delivery confirmation (12 of 17)"),
            (17, "Complete"),
        ):
            mon_ik = pmh.build_monitoring_payload(
                benefit_type="COMMODITY",
                measurement_unit="kit",
                cycle_meta=self._base_cycle_meta(program_name="Refugee Women & Children Nutrition Support Program", cycle_name="Cycle 7", beneficiary_count=48, entitlement_count=17),
                envelopes=[{"envelope_id": "8d8a12f5-68fd-44b9-a843-769b94eaa789", "number_of_beneficiaries": 48, "total_disbursement_quantity": 17}],
                batch_payloads=[batch_ik],
                bridge_statuses=[{"no_of_pods_received": None}],
                bridge_monitoring_summary={
                    "in_kind_stages": {
                        "geo_resolution": {"status": "PROCESSED", "attempts": 1},
                        "warehouse_allocation": {"status": "PROCESSED", "attempts": 1},
                        "agency_allocation": {"status": "PROCESSED", "attempts": 1},
                        "no_of_pods_received": pods,
                        "pod_confirmed_at": "2026-12-09T06:00:00Z" if pods > 0 else None,
                        "areas": [
                            {"zone_large": "Madi-Okollo", "zone_small": "Rhino Camp", "beneficiaries_count": 48, "total_quantity": 17.0, "warehouse_name": "Rhino Camp Store", "agency_name": "WFP Uganda"},
                        ],
                    },
                    "notification_log_count": 0,
                },
                user_tz="Asia/Kolkata",
                now=self.now,
            )
            rep_ik = frh.build_final_report_payload(
                monitoring_payload=mon_ik,
                cycle_meta=self._base_cycle_meta(program_name="Refugee Women & Children Nutrition Support Program", cycle_name="Cycle 7", beneficiary_count=48),
                generated_by="Administrator",
                user_tz="Asia/Kolkata",
                now=self.now,
            )
            self.assertEqual(rep_ik["status_line"], expected_status)
            html_doc = frh.render_final_report_html(rep_ik)
            frh.assert_final_report_clean(rep_ik, html_doc)
            self.assertIn(f"{pods} of 17", html_doc)


if __name__ == "__main__":
    unittest.main()
