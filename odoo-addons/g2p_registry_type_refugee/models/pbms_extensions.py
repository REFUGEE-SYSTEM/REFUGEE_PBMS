from datetime import datetime
import json
import logging
import requests

from odoo import api, fields, models

from .cycle_tabs_and_status_helper import (
    build_disbursement_list_rows,
    compute_bank_details_summary,
    format_process_status_label,
    format_workflow_status_label,
)
from .registry_type import G2PRegistryType

_logger = logging.getLogger(__name__)


class G2PProgramDefinitionRefugee(models.Model):
    _inherit = "g2p.program.definition"

    target_registry = fields.Selection(
        selection_add=[("refugees", "Refugees")],
        ondelete={"refugees": "cascade"},
    )


class G2PEligibilityRuleDefinitionRefugee(models.Model):
    _inherit = "g2p.eligibility.rule.definition"

    target_registry = fields.Selection(
        selection_add=[("refugees", "Refugees")],
        ondelete={"refugees": "cascade"},
    )


class G2PEntitlementRuleDefinitionRefugee(models.Model):
    _inherit = "g2p.entitlement.rule.definition"

    target_registry = fields.Selection(
        selection_add=[("refugees", "Refugees")],
        ondelete={"refugees": "cascade"},
    )


class G2PPriorityRuleDefinitionRefugee(models.Model):
    _inherit = "g2p.priority.rule.definition"

    target_registry = fields.Selection(
        selection_add=[("refugees", "Refugees")],
        ondelete={"refugees": "cascade"},
    )


class G2PRefugeeDisbursementListLine(models.TransientModel):
    _name = "g2p.refugee.disbursement.list.line"
    _description = "Refugee Disbursement List Line"

    wizard_id = fields.Many2one("g2p.bgtask.summary.wizard", string="Wizard", ondelete="cascade")
    functional_id = fields.Char(string="Functional ID")
    beneficiary_name = fields.Char(string="Name")
    entitlement_display = fields.Char(string="Entitlement")
    status_code = fields.Char(string="Status Code")
    status_display = fields.Char(string="Status")
    reason_note = fields.Char(string="Reason / Note")
    last_update_display = fields.Char(string="Last Update")


class G2PBgtaskSummaryWizardRefugee(models.TransientModel):
    _inherit = "g2p.bgtask.summary.wizard"

    target_registry = fields.Selection(
        selection=lambda self: G2PRegistryType.selection(),
        string="Registry Type",
        required=True,
    )

    # --- Part C: Display-only status labels & refresh timestamp ---
    workflow_status_display = fields.Char(
        string="Status",
        compute="_compute_status_displays",
        store=False,
    )
    resolution_status_display = fields.Char(
        string="Resolution Status",
        compute="_compute_status_displays",
        store=False,
    )
    computation_status_display = fields.Char(
        string="Computation Status",
        compute="_compute_status_displays",
        store=False,
    )
    envelope_status_display = fields.Char(
        string="Envelope Status",
        compute="_compute_status_displays",
        store=False,
    )
    batch_status_display = fields.Char(
        string="Batch Status",
        compute="_compute_status_displays",
        store=False,
    )
    as_of_display = fields.Char(
        string="As of",
        compute="_compute_status_displays",
        store=False,
    )

    # --- Part B1: Bank Details tab fields ---
    is_inkind_program = fields.Boolean(
        string="Is In-Kind Programme",
        compute="_compute_bank_details_fields",
        store=False,
    )
    bank_allocated_amount = fields.Char(
        string="Allocated for this cycle (envelope total)",
        compute="_compute_bank_details_fields",
        store=False,
    )
    bank_selected_summary = fields.Char(
        string="Selected Beneficiaries",
        compute="_compute_bank_details_fields",
        store=False,
    )
    bank_unselected_summary = fields.Char(
        string="Unselected Beneficiaries",
        compute="_compute_bank_details_fields",
        store=False,
    )
    bank_sent_summary = fields.Char(
        string="Amount / Count Sent",
        compute="_compute_bank_details_fields",
        store=False,
    )
    bank_not_sent_summary = fields.Char(
        string="Amount / Count Not Sent",
        compute="_compute_bank_details_fields",
        store=False,
    )
    bank_funds_available_status = fields.Char(
        string="Funds Available Status",
        compute="_compute_bank_details_fields",
        store=False,
    )
    bank_funds_blocked_display = fields.Char(
        string="Funds Blocked",
        compute="_compute_bank_details_fields",
        store=False,
    )
    bank_reconciled_summary = fields.Char(
        string="Reconciled",
        compute="_compute_bank_details_fields",
        store=False,
    )
    bank_reversed_summary = fields.Char(
        string="Reversed",
        compute="_compute_bank_details_fields",
        store=False,
    )
    bank_notes = fields.Text(
        string="Notes",
        compute="_compute_bank_details_fields",
        store=False,
    )

    # --- Part B2: Disbursement List tab fields ---
    disbursement_list_status_filter = fields.Selection(
        [
            ("all", "All"),
            ("not_entitled", "Not entitled"),
            ("queued", "Queued (Overall only)"),
            ("sent", "Sent to bank (Overall only)"),
            ("reconciled", "Reconciled (Overall only)"),
            ("failed", "Failed (Overall only)"),
        ],
        string="Filter by Status",
        default="all",
    )
    disbursement_list_search = fields.Char(string="Search Name or ID")
    disbursement_list_counts_summary = fields.Char(
        string="Status Counts",
        compute="_compute_disbursement_list_lines",
        store=False,
    )
    refugee_disbursement_line_ids = fields.One2many(
        "g2p.refugee.disbursement.list.line",
        "wizard_id",
        string="Disbursement List",
        compute="_compute_disbursement_list_lines",
        store=False,
    )

    def action_refresh_snapshot(self):
        """Recompute wizard snapshot in place without leaving the page."""
        self.ensure_one()
        return self.action_refresh_data()

    @api.depends(
        "current_approval_status",
        "eligibility_process_status",
        "computation_status",
        "envelope_status",
        "disbursement_batch_status",
        "current_beneficiary_count",
        "total_entitlements",
        "disbursement_envelope_line_ids",
        "disbursement_batch_line_ids",
    )
    def _compute_status_displays(self):
        now_str = datetime.now().strftime("%H:%M:%S")
        for rec in self:
            rec.workflow_status_display = format_workflow_status_label(rec.current_approval_status)
            rec.resolution_status_display = format_process_status_label(
                rec.eligibility_process_status
            )
            rec.computation_status_display = format_process_status_label(
                rec.computation_status,
                numerator=rec.total_entitlements,
                denominator=rec.current_beneficiary_count,
            )
            rec.envelope_status_display = format_process_status_label(rec.envelope_status)
            env_benes = sum(e.number_of_beneficiaries or 0 for e in rec.disbursement_envelope_line_ids)
            batch_disbs = sum(b.number_of_disbursements or 0 for b in rec.disbursement_batch_line_ids)
            rec.batch_status_display = format_process_status_label(
                rec.disbursement_batch_status,
                numerator=batch_disbs if env_benes > 0 else None,
                denominator=env_benes if env_benes > 0 else None,
            )
            rec.as_of_display = now_str

    def _fetch_bridge_envelope_statuses(self):
        self.ensure_one()
        api_url = self.env["ir.config_parameter"].sudo().get_param("g2p_pbms.g2p_bridge_api_url")
        sender_id = self.env["ir.config_parameter"].sudo().get_param("g2p_pbms.keymanager_sign_application_id")
        if not api_url or not self.disbursement_envelope_line_ids:
            return []
        statuses = []
        endpoint = f"{api_url}/get_disbursement_envelope_status"
        for env_line in self.disbursement_envelope_line_ids:
            if not env_line.disbursement_envelope_id:
                continue
            payload = {
                "request_header": {
                    "sender_app_mnemonic": sender_id or "PBMS",
                    "sender_app_url": "",
                    "request_id": "pbms-bank-details",
                    "request_timestamp": datetime.utcnow().isoformat(),
                    "instance_id": "pbms",
                },
                "request_body": {"request_payload": env_line.disbursement_envelope_id},
            }
            try:
                jwt_token = self.env["keymanager.provider"].jwt_sign_keymanager(
                    json.dumps(payload, indent=None, separators=(",", ":"), sort_keys=True)
                )
                headers = {
                    "Accept": "application/json",
                    "Content-Type": "application/json",
                    "Signature": jwt_token,
                }
                resp = requests.post(endpoint, json=payload, headers=headers, timeout=5)
                resp.raise_for_status()
                body = resp.json().get("response_body") or {}
                rp = body.get("response_payload")
                if isinstance(rp, dict):
                    statuses.append(rp)
            except Exception as exc:
                _logger.warning(
                    "Bridge envelope status fetch failed for %s: %s",
                    env_line.disbursement_envelope_id,
                    exc,
                )
        return statuses

    def _get_program_benefit_meta(self):
        env_lines = self.disbursement_envelope_line_ids
        benefit_type = env_lines[0].benefit_type if env_lines else False
        unit = env_lines[0].measurement_unit if env_lines else False
        mnemonic = env_lines[0].benefit_code_mnemonic if env_lines else False
        if not benefit_type and self.program_id:
            bc = getattr(self.program_id, "benefit_code_id", False)
            if bc:
                benefit_type = getattr(bc, "benefit_type", False)
                unit = unit or getattr(bc, "measurement_unit", False)
                mnemonic = mnemonic or getattr(bc, "benefit_mnemonic", False)
        return benefit_type, unit, mnemonic

    @api.depends(
        "list_stage",
        "program_id",
        "disbursement_envelope_line_ids",
        "disbursement_batch_line_ids",
    )
    def _compute_bank_details_fields(self):
        for rec in self:
            if (rec.list_stage or "").lower() != "disbursement":
                rec.is_inkind_program = False
                rec.bank_allocated_amount = ""
                rec.bank_selected_summary = ""
                rec.bank_unselected_summary = ""
                rec.bank_sent_summary = ""
                rec.bank_not_sent_summary = ""
                rec.bank_funds_available_status = ""
                rec.bank_funds_blocked_display = ""
                rec.bank_reconciled_summary = ""
                rec.bank_reversed_summary = ""
                rec.bank_notes = ""
                continue

            benefit_type, unit, _ = rec._get_program_benefit_meta()
            envelopes = [
                {
                    "number_of_beneficiaries": e.number_of_beneficiaries,
                    "total_disbursement_quantity": e.total_disbursement_quantity,
                }
                for e in rec.disbursement_envelope_line_ids
            ]
            batch_payloads = [b.disbursements for b in rec.disbursement_batch_line_ids]
            bridge_statuses = rec._fetch_bridge_envelope_statuses()
            summary = compute_bank_details_summary(
                benefit_type=benefit_type,
                measurement_unit=unit,
                envelopes=envelopes,
                batch_payloads=batch_payloads,
                bridge_statuses=bridge_statuses,
            )
            rec.is_inkind_program = summary["is_inkind"]
            rec.bank_allocated_amount = summary["allocated_amount"]
            rec.bank_selected_summary = summary["selected_summary"]
            rec.bank_unselected_summary = summary["unselected_summary"]
            rec.bank_sent_summary = summary["sent_summary"]
            rec.bank_not_sent_summary = summary["not_sent_summary"]
            rec.bank_funds_available_status = summary["funds_available_status"]
            rec.bank_funds_blocked_display = summary["funds_blocked_display"]
            rec.bank_reconciled_summary = summary["reconciled_summary"]
            rec.bank_reversed_summary = summary["reversed_summary"]
            rec.bank_notes = summary["notes"]

    @api.depends(
        "list_stage",
        "beneficiary_list_uuid",
        "disbursement_envelope_line_ids",
        "disbursement_batch_line_ids",
        "disbursement_list_status_filter",
        "disbursement_list_search",
    )
    def _compute_disbursement_list_lines(self):
        for rec in self:
            rec.refugee_disbursement_line_ids = [(5, 0, 0)]
            if (rec.list_stage or "").lower() != "disbursement":
                rec.disbursement_list_counts_summary = ""
                continue

            registrants = []
            if isinstance(rec.id, int) and rec.beneficiary_list_uuid:
                try:
                    res = rec.get_beneficiaries(rec.id, 1, 500, "[]")
                    rp = (res.get("response_body") or {}).get("response_payload") or {}
                    registrants = rp.get("beneficiaries") or []
                except Exception as exc:
                    _logger.warning("Disbursement list registrant fetch failed: %s", exc)

            benefit_type, unit, mnemonic = rec._get_program_benefit_meta()
            bridge_statuses = rec._fetch_bridge_envelope_statuses()
            overall = "queued"
            if (rec.disbursement_batch_status or "").lower() == "failed" or (rec.envelope_status or "").lower() == "failed":
                overall = "failed"
            elif bridge_statuses:
                shipped = sum(int(s.get("number_of_disbursements_shipped") or 0) for s in bridge_statuses)
                reconciled = sum(int(s.get("number_of_disbursements_reconciled") or 0) for s in bridge_statuses)
                declared = sum(int(s.get("number_of_disbursements_declared") or 0) for s in bridge_statuses)
                if declared > 0 and reconciled >= declared:
                    overall = "reconciled"
                elif shipped > 0:
                    overall = "sent"

            last_upd = rec.current_acted_at.strftime("%Y-%m-%d %H:%M") if rec.current_acted_at else ""
            rows, counts = build_disbursement_list_rows(
                registrants=registrants,
                batch_payloads=[b.disbursements for b in rec.disbursement_batch_line_ids],
                measurement_unit=unit,
                benefit_type=benefit_type,
                benefit_code_mnemonic=mnemonic,
                overall_dispatch_status=overall,
                last_update=last_upd,
                status_filter=rec.disbursement_list_status_filter or "all",
                search_query=rec.disbursement_list_search or "",
            )
            rec.disbursement_list_counts_summary = (
                " | ".join(f"{k}: {v}" for k, v in counts.items()) if counts else "No records"
            )
            rec.refugee_disbursement_line_ids = [(0, 0, row) for row in rows]
