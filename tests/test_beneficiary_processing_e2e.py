#!/usr/bin/env python3
"""Live PBMS eligibility -> approval -> entitlement pipeline against a disposable registry DB."""
import json
import os
import requests
import subprocess
import time
import unittest
import uuid
import xmlrpc.client
from pathlib import Path


def read_env():
    values = {}
    for line in Path(".env").read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            values[key] = value
    return values


class BeneficiaryProcessingE2ETests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        env = read_env()
        cls.url = os.getenv("PBMS_ODOO_URL", f"http://127.0.0.1:{env.get('PBMS_ODOO_PORT', '8369')}")
        cls.db = env.get("PBMS_ODOO_DB", "pbmsdb")
        cls.admin_password = env["PBMS_ODOO_ADMIN_PASSWORD"]
        cls.approver_password = os.getenv("PBMS_CI_ALEX_PASSWORD", "ci-alex-password")
        cls.common = xmlrpc.client.ServerProxy(f"{cls.url}/xmlrpc/2/common")
        cls.models = xmlrpc.client.ServerProxy(f"{cls.url}/xmlrpc/2/object")
        cls.admin_uid = cls.common.authenticate(cls.db, "admin", cls.admin_password, {})
        cls.approver_uid = cls.common.authenticate(
            cls.db, "alex.carter@refugee.local", cls.approver_password, {}
        )
        cls.admin_http = requests.Session()
        auth_response = cls.admin_http.post(
            f"{cls.url}/web/session/authenticate",
            json={
                "jsonrpc": "2.0", "method": "call", "id": 1,
                "params": {"db": cls.db, "login": "admin", "password": cls.admin_password},
            },
            timeout=30,
        )
        auth_response.raise_for_status()
        if not auth_response.json().get("result", {}).get("uid"):
            raise RuntimeError("Could not establish PBMS CI administrator JSON-RPC session")
        if not cls.admin_uid or not cls.approver_uid:
            raise RuntimeError("Could not authenticate PBMS CI administrator/approver users")

    def rpc(self, uid, password, model, method, args=None, kwargs=None):
        print(f"[PBMS RPC] {model}.{method}", flush=True)
        try:
            return self.models.execute_kw(
                self.db, uid, password, model, method, args or [], kwargs or {}
            )
        except xmlrpc.client.Fault as exc:
            raise AssertionError(
                f"PBMS XML-RPC call {model}.{method} failed: {exc.faultString}"
            ) from exc

    def admin(self, model, method, args=None, kwargs=None):
        return self.rpc(self.admin_uid, self.admin_password, model, method, args, kwargs)

    def approver(self, model, method, args=None, kwargs=None):
        return self.rpc(self.approver_uid, self.approver_password, model, method, args, kwargs)

    def admin_jsonrpc(self, model, method, args=None, kwargs=None):
        """Call the same JSON-RPC transport used by the Odoo web client."""
        response = self.admin_http.post(
            f"{self.url}/web/dataset/call_kw",
            json={
                "jsonrpc": "2.0", "method": "call", "id": 2,
                "params": {
                    "model": model, "method": method,
                    "args": args or [], "kwargs": kwargs or {},
                },
            },
            timeout=60,
        )
        response.raise_for_status()
        payload = response.json()
        if payload.get("error"):
            raise AssertionError(f"PBMS JSON-RPC call {model}.{method} failed: {payload['error']}")
        return payload.get("result")

    def update_registry_row(self, field, value):
        allowed = {
            "gender": {"FEMALE"},
            "legal_status": {"RECOGNISED_REFUGEE"},
        }
        if field not in allowed or value not in allowed[field]:
            raise ValueError("Unsupported CI fixture mutation")
        sql = (
            f"UPDATE public.g2p_register_refugees SET {field} = '{value}' "
            "WHERE internal_record_id = 'ci-refugee-006'"
        )
        result = subprocess.run(
            ["docker", "compose", "-p", "refugee-registry", "-f",
             "tests/fixtures/registry-compose.yml", "exec", "-T", "postgres",
             "psql", "-U", "registry_admin", "-d", "refugee_registry_db",
             "-v", "ON_ERROR_STOP=1", "-c", sql],
            capture_output=True, text=True,
        )
        if result.returncode != 0:
            self.fail(f"Could not update late-eligible fixture record: {result.stderr}")

    def wait_for_eligibility(self, list_id, timeout=240):
        deadline = time.time() + timeout
        last = None
        while time.time() < deadline:
            rows = self.admin(
                "g2p.beneficiary.list", "read", [[list_id]],
                {"fields": ["eligibility_process_status", "number_of_registrants"]},
            )
            last = rows[0]
            status = last.get("eligibility_process_status")
            if status == "complete":
                return last
            if status == "failed":
                self.fail(f"Eligibility worker failed for list {list_id}: {last}")
            time.sleep(5)
        self.fail(f"Eligibility worker did not complete in {timeout}s; last state: {last}")

    def wait_for_entitlements(self, beneficiary_list_uuid, timeout=240):
        env = read_env()
        db_user = env.get("PBMS_DB_USER", "pbmsuser")
        bg_db = env.get("PBMS_BGTASK_DB", "bgtaskdb")
        sql = (
            "SELECT count(*) || '|' || count(*) FILTER (WHERE entitlement_process_status='complete') "
            "FROM beneficiary_list_details "
            f"WHERE beneficiary_list_id = '{beneficiary_list_uuid}'"
        )
        deadline = time.time() + timeout
        last = "0|0"
        while time.time() < deadline:
            result = subprocess.run(
                ["docker", "compose", "exec", "-T", "postgres", "psql", "-U", db_user,
                 "-d", bg_db, "-tAc", sql],
                capture_output=True, text=True,
            )
            if result.returncode != 0:
                self.fail(f"Could not query PBMS background-task DB: {result.stderr}")
            last = result.stdout.strip()
            total, complete = [int(x) for x in last.split("|")]
            if total > 0 and complete == total:
                positive_sql = (
                    "SELECT count(*) FROM beneficiary_list_details d, "
                    "LATERAL jsonb_array_elements(d.registrant_details::jsonb) item, "
                    "LATERAL jsonb_each_text(COALESCE(item->'entitlement', '{}'::jsonb)) e "
                    f"WHERE d.beneficiary_list_id = '{beneficiary_list_uuid}' "
                    "AND e.value ~ '^-?[0-9]+([.][0-9]+)?$' AND e.value::numeric > 0"
                )
                positive = subprocess.run(
                    ["docker", "compose", "exec", "-T", "postgres", "psql", "-U", db_user,
                     "-d", bg_db, "-tAc", positive_sql],
                    capture_output=True, text=True,
                )
                if positive.returncode != 0:
                    self.fail(f"Could not inspect calculated entitlements: {positive.stderr}")
                return total, int(positive.stdout.strip())
            time.sleep(5)
        self.fail(f"Entitlement tasks did not complete in {timeout}s; background DB state={last}")

    def process_program(self, program_name, expected_eligible, expected_positive_entitlements):
        program_rows = self.admin(
            "g2p.program.definition", "search_read",
            [[("program_mnemonic", "=", program_name)]],
            {"fields": ["id", "program_mnemonic"], "limit": 1},
        )
        self.assertEqual(len(program_rows), 1, f"Seeded programme not found: {program_name}")
        program_id = program_rows[0]["id"]
        suffix = uuid.uuid4().hex[:8].upper()
        group_rows = self.admin(
            "ir.model.data", "search_read",
            [[("module", "=", "g2p_pbms"), ("name", "=", "group_enrolment_approval")]],
            {"fields": ["res_id"], "limit": 1},
        )
        self.assertTrue(group_rows, "Enrolment approval group is missing")
        enrol_group_id = group_rows[0]["res_id"]
        disb_group_rows = self.admin(
            "ir.model.data", "search_read",
            [[("module", "=", "g2p_pbms"), ("name", "=", "group_disbursement_approval")]],
            {"fields": ["res_id"], "limit": 1},
        )
        self.assertTrue(disb_group_rows, "Disbursement approval group is missing")
        disb_group_id = disb_group_rows[0]["res_id"]

        for cycle_type, stage_name, group_id in (
            ("ENROLMENT", "CI Enrolment Approval", enrol_group_id),
            ("DISBURSEMENT", "CI Disbursement Approval", disb_group_id),
        ):
            self.admin(
                "g2p.workflow.stage.definition", "create",
                [{"program_id": program_id, "cycle_type": cycle_type, "stage_number": 1,
                  "stage_name": f"{stage_name} {suffix}", "group_id": group_id}],
            )

        enrol_cycle_id = self.admin(
            "g2p.enrollment.cycle", "create",
            [{"program_id": program_id, "cycle_name": f"CI Enrolment {suffix}",
              "cycle_number": int(suffix[:4], 16)}],
        )
        enrol_list_id = self.admin(
            "g2p.beneficiary.list", "create",
            [{"mnemonic": f"CI_ENROL_{suffix}", "enrollment_cycle_id": enrol_cycle_id,
              "list_stage": "enrollment", "eligibility_process_status": "pending"}],
        )
        enrol_result = self.wait_for_eligibility(enrol_list_id)
        self.assertEqual(
            enrol_result["number_of_registrants"], expected_eligible,
            f"Unexpected eligible count for {program_name}: {enrol_result}",
        )

        # Open the same summary wizard used by the Odoo staff UI and exercise
        # its public RPC methods through the correct model.
        summary_action = self.admin(
            "g2p.beneficiary.list", "action_open_summary_wizard", [[enrol_list_id]]
        )
        self.assertEqual(summary_action.get("res_model"), "g2p.bgtask.summary.wizard")
        summary_wizard_id = summary_action.get("res_id")
        self.assertTrue(summary_wizard_id, "Enrolment cycle did not open its summary wizard")

        page = self.admin_jsonrpc(
            "g2p.bgtask.summary.wizard", "search_enrolment_beneficiaries",
            [summary_wizard_id, {"page": 1, "page_size": 2, "eligibility_filter": "eligible"}],
        )
        self.assertEqual(page["total_count"], expected_eligible)
        self.assertEqual(page["summary"]["eligible"], expected_eligible)
        self.assertEqual(len(page["records"]), min(2, expected_eligible))
        self.assertEqual(page["page"], 1)
        selected_id = (
            page["records"][0].get("internal_record_id")
            or page["records"][0].get("functional_record_id")
        )
        self.assertTrue(selected_id, "Eligible registry row is missing its stable identifier")

        validation = self.admin_jsonrpc(
            "g2p.bgtask.summary.wizard", "validate_selected_beneficiaries",
            [summary_wizard_id, [selected_id]],
        )
        self.assertEqual(validation["checked_count"], 1)
        self.assertEqual(validation["eligible_count"], 1)
        self.assertEqual(validation["ineligible_count"], 0)

        export = self.admin_jsonrpc(
            "g2p.bgtask.summary.wizard", "export_enrolment_beneficiaries_csv",
            [summary_wizard_id, {"selected_ids": [selected_id]}],
        )
        self.assertEqual(export["row_count"], 1)
        self.assertIn(str(selected_id), export["csv_content"])

        # A Disbursement Cycle must not be created until an Enrolment Cycle is
        # finally approved. Use the real wizard so this guards the UI/API path.
        disb_wizard_model = "g2p.disbursement.cycle.create.wizard"
        disb_wizard_fields = self.admin(disb_wizard_model, "fields_get", [], {"attributes": ["type"]})
        disb_wizard_values = self.admin(
            disb_wizard_model, "default_get", [list(disb_wizard_fields.keys())]
        )
        disb_wizard_values["program_id"] = program_id
        disb_wizard_values["cycle_name"] = f"CI Disbursement Before Approval {suffix}"
        disb_wizard_id = self.admin(disb_wizard_model, "create", [disb_wizard_values])
        with self.assertRaises(xmlrpc.client.Fault) as blocked:
            self.models.execute_kw(
                self.db, self.admin_uid, self.admin_password,
                disb_wizard_model, "action_confirm", [[disb_wizard_id]], {},
            )
        self.assertIn(
            "no enrolment cycle has completed final approval",
            blocked.exception.faultString.lower(),
        )

        # The model-level create API must enforce the same boundary; callers
        # must not be able to bypass the wizard with a direct RPC create.
        with self.assertRaises(xmlrpc.client.Fault) as direct_blocked:
            self.models.execute_kw(
                self.db, self.admin_uid, self.admin_password,
                "g2p.disbursement.cycle", "create",
                [{"program_id": program_id, "cycle_number": int(suffix[4:], 16) + 1}], {},
            )
        self.assertIn(
            "no enrolment cycle has completed final approval",
            direct_blocked.exception.faultString.lower(),
        )

        # Approval is performed through the real approver role and workflow, not by direct status writes.
        approval_result = self.approver(
            "g2p.beneficiary.list", "action_approve_stage", [[enrol_list_id]],
            {"reason": f"CI end-to-end approval {suffix}"},
        )
        self.assertTrue(
            approval_result,
            "Approval action must return an XML-RPC-safe result after completing the workflow",
        )
        approved = self.admin(
            "g2p.beneficiary.list", "read", [[enrol_list_id]],
            {"fields": ["list_workflow_status"]},
        )[0]
        self.assertEqual(approved["list_workflow_status"], "approved_final_enrolment")

        # Simulate a registry change after enrolment approval. A new eligible
        # person must not enter this disbursement cycle without being approved
        # in the enrolled beneficiary list.
        if "RWCNSP" in program_name:
            self.update_registry_row("gender", "FEMALE")
        else:
            self.update_registry_row("legal_status", "RECOGNISED_REFUGEE")

        disb_cycle_id = self.admin(
            "g2p.disbursement.cycle", "create",
            [{"program_id": program_id, "cycle_number": int(suffix[4:], 16) + 1}],
        )
        disb_list_id = self.admin(
            "g2p.beneficiary.list", "create",
            [{"mnemonic": f"CI_DISB_{suffix}", "disbursement_cycle_id": disb_cycle_id,
              "list_stage": "disbursement", "eligibility_process_status": "pending",
              "entitlement_process_status": "pending"}],
        )
        disb_result = self.wait_for_eligibility(disb_list_id)
        self.assertEqual(
            disb_result["number_of_registrants"], expected_eligible,
            "Disbursement must be restricted to the previously approved enrolment list",
        )
        disb_uuid = self.admin(
            "g2p.beneficiary.list", "read", [[disb_list_id]], {"fields": ["beneficiary_list_id"]}
        )[0]["beneficiary_list_id"]
        detail_count, positive_count = self.wait_for_entitlements(disb_uuid)
        self.assertGreater(detail_count, 0)
        self.assertEqual(
            positive_count, expected_positive_entitlements,
            f"Unexpected positive entitlement count for {program_name}: "
            f"details={detail_count}, positive={positive_count}",
        )

        # Validate the real summary wizard contract for the disbursement cycle,
        # including the Bank Details / Disbursement List data used by the UI.
        disb_summary_action = self.admin(
            "g2p.beneficiary.list", "action_open_summary_wizard", [[disb_list_id]]
        )
        self.assertEqual(disb_summary_action.get("res_model"), "g2p.bgtask.summary.wizard")
        disb_wizard_id = disb_summary_action.get("res_id")
        self.assertTrue(disb_wizard_id, "Disbursement list did not open its summary wizard")

        summary_fields = self.admin(
            "g2p.bgtask.summary.wizard", "fields_get", [],
            {"attributes": ["string", "type"]},
        )
        required_summary_fields = {
            "workflow_status_display", "resolution_status_display",
            "computation_status_display", "envelope_status_display",
            "batch_status_display", "as_of_display", "processing_scorecard_summary",
            "processing_scorecard_html", "is_inkind_program", "bank_allocated_amount",
            "bank_selected_summary", "bank_unselected_summary", "bank_sent_summary",
            "bank_not_sent_summary", "bank_funds_available_status",
            "bank_funds_blocked_display", "bank_reconciled_summary",
            "bank_reversed_summary", "bank_notes", "disbursement_list_status_filter",
            "disbursement_list_search", "disbursement_list_counts_summary",
            "refugee_disbursement_line_ids",
        }
        self.assertTrue(
            required_summary_fields.issubset(summary_fields),
            f"Summary wizard is missing UI contract fields: {required_summary_fields - set(summary_fields)}",
        )

        snapshot = self.admin(
            "g2p.bgtask.summary.wizard", "read", [[disb_wizard_id]],
            {"fields": [
                "workflow_status_display", "resolution_status_display",
                "computation_status_display", "envelope_status_display",
                "batch_status_display", "as_of_display", "processing_scorecard_summary",
                "bank_selected_summary", "bank_not_sent_summary", "bank_notes",
                "disbursement_list_counts_summary", "refugee_disbursement_line_ids",
            ]},
        )[0]
        self.assertRegex(snapshot["as_of_display"], r"^\\d{2}:\\d{2}:\\d{2}$")
        self.assertIsNotNone(snapshot["processing_scorecard_summary"])
        self.assertIsNotNone(snapshot["disbursement_list_counts_summary"])

        refreshed = self.admin(
            "g2p.bgtask.summary.wizard", "action_refresh_snapshot", [[disb_wizard_id]]
        )
        self.assertTrue(refreshed, "Refresh action must return an XML-RPC-safe success result")

        line_fields = self.admin(
            "g2p.refugee.disbursement.list.line", "fields_get", [],
            {"attributes": ["string", "type"]},
        )
        self.assertTrue({
            "functional_id", "beneficiary_name", "entitlement_display",
            "status_code", "status_display", "reason_note", "last_update_display",
        }.issubset(line_fields))
        self.assertFalse(
            any("account" in name.lower() or "bank_account" in name.lower() for name in line_fields),
            "Disbursement List must not expose beneficiary bank account details",
        )

    def test_rwcns_and_ricap_real_eligibility_approval_entitlement_pipeline(self):
        self.process_program(
            "Refugee Women & Children Nutrition Support Program (RWCNSP)",
            expected_eligible=4,
            expected_positive_entitlements=3,
        )
        self.process_program(
            "Refugee Individual Cash Assistance Program",
            expected_eligible=4,
            expected_positive_entitlements=3,
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
