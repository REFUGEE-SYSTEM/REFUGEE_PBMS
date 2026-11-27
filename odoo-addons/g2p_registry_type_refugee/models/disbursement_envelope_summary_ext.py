from odoo import api, fields, models

from .envelope_funds_helper import (
    compute_envelope_entitlement_and_funds,
    parse_entitled_count_from_batches,
)


class DisbursementEnvelopeSummaryWizardExt(models.TransientModel):
    _inherit = "g2p.disbursement.envelope.summary.wizard"

    people_entitled_display = fields.Char(
        string="People Entitled",
        compute="_compute_entitlement_and_funds",
        store=False,
        readonly=True,
    )
    total_fund_display = fields.Char(
        string="Total Fund",
        compute="_compute_entitlement_and_funds",
        store=False,
        readonly=True,
    )
    blocked_fund_label = fields.Char(
        string="Blocked Fund Label",
        compute="_compute_entitlement_and_funds",
        store=False,
        readonly=True,
    )
    blocked_fund_display = fields.Char(
        string="Blocked Fund",
        compute="_compute_entitlement_and_funds",
        store=False,
        readonly=True,
    )
    remaining_fund_display = fields.Char(
        string="Remaining / Unblocked Difference",
        compute="_compute_entitlement_and_funds",
        store=False,
        readonly=True,
    )

    @api.depends(
        "disbursement_envelope_id",
        "benefit_code_mnemonic",
        "benefit_type",
        "measurement_unit",
        "number_of_beneficiaries_declared",
        "total_disbursement_quantity_declared",
        "funds_blocked_with_bank",
        "wizard_id",
    )
    def _compute_entitlement_and_funds(self):
        BatchLine = self.env["g2p.api.disbursement.batch.line"]
        for rec in self:
            batch_payloads = []
            if rec.disbursement_envelope_id:
                if rec.wizard_id and rec.wizard_id.disbursement_batch_line_ids:
                    batch_payloads = [
                        b.disbursements
                        for b in rec.wizard_id.disbursement_batch_line_ids
                        if b.disbursement_envelope_id == rec.disbursement_envelope_id
                    ]
                if not batch_payloads:
                    lines = BatchLine.search(
                        [("disbursement_envelope_id", "=", rec.disbursement_envelope_id)]
                    )
                    batch_payloads = [b.disbursements for b in lines]

            entitled_count = parse_entitled_count_from_batches(batch_payloads)
            computed = compute_envelope_entitlement_and_funds(
                benefit_type=rec.benefit_type,
                measurement_unit=rec.measurement_unit,
                number_of_beneficiaries_declared=rec.number_of_beneficiaries_declared,
                total_disbursement_quantity_declared=rec.total_disbursement_quantity_declared,
                funds_blocked_with_bank=rec.funds_blocked_with_bank,
                entitled_count=entitled_count,
                benefit_code_mnemonic=rec.benefit_code_mnemonic,
            )
            rec.people_entitled_display = computed["people_entitled_display"]
            rec.total_fund_display = computed["total_fund_display"]
            rec.blocked_fund_label = computed["blocked_fund_label"]
            rec.blocked_fund_display = computed["blocked_fund_display"]
            rec.remaining_fund_display = computed["remaining_fund_display"] or False
