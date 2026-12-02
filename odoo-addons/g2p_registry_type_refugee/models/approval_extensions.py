from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError


class G2PWorkflowStageHistoryRefugee(models.Model):
    _inherit = "g2p.workflow.stage.history"

    program_id = fields.Many2one(
        "g2p.program.definition",
        related="list_id.program_id",
        string="Programme",
        store=True,
        readonly=True,
    )
    program_mnemonic = fields.Char(
        related="list_id.program_id.program_mnemonic",
        string="Programme Name",
        store=True,
        readonly=True,
    )
    cycle_name = fields.Char(
        string="Cycle #",
        compute="_compute_cycle_and_list_summary",
        store=False,
    )
    list_number = fields.Integer(
        related="list_id.list_number",
        string="List #",
        store=False,
    )
    number_of_registrants = fields.Integer(
        related="list_id.number_of_registrants",
        string="# Beneficiaries",
        store=False,
    )

    @api.depends(
        "list_id.enrollment_cycle_id.cycle_name",
        "list_id.disbursement_cycle_id.cycle_name",
    )
    def _compute_cycle_and_list_summary(self):
        for rec in self:
            cycle = rec.list_id.enrollment_cycle_id or rec.list_id.disbursement_cycle_id
            rec.cycle_name = cycle.cycle_name if cycle else "-"


class G2PBeneficiaryListApprovalRefugee(models.Model):
    _inherit = "g2p.beneficiary.list"

    def _get_sod_and_permission_issue(self, pending=None):
        """Return descriptive blocking reason if current user violates RBAC or SoD, else None."""
        self.ensure_one()
        user = self.env.user
        # Allow Odoo internal system environment (uid == 1 & su) only
        if self.env.su and user.id == 1:
            return None

        if self.list_stage == "enrollment":
            if not user.has_group("g2p_pbms.group_enrolment_approver"):
                return _("You must hold the Enrolment Approver role to act on enrolment lists.")
        elif self.list_stage == "disbursement":
            if not user.has_group("g2p_pbms.group_disbursement_approver"):
                return _("You must hold the Disbursement Approver role to act on disbursement lists.")

        stage = pending.current_stage_id if pending else self.pending_stage_ids[:1].current_stage_id
        if stage and stage.group_id and stage.group_id not in user.groups_id:
            return _(
                "Role-based access check: stage '%(stage)s' requires group '%(group)s'."
            ) % {"stage": stage.stage_name, "group": stage.group_id.display_name}

        cycle = self.enrollment_cycle_id or self.disbursement_cycle_id
        if self.create_uid and self.create_uid.id == user.id:
            return _(
                "Separation of duties: you cannot approve or reject a beneficiary list you created."
            )
        if cycle and cycle.create_uid and cycle.create_uid.id == user.id:
            return _(
                "Separation of duties: the cycle creator cannot approve or reject lists in this cycle."
            )
        prior_acted = self.stage_history_ids.filtered(
            lambda h: h.status in ("APPROVED", "REJECTED") and h.acted_by.id == user.id
        )
        if prior_acted:
            return _(
                "Separation of duties: you have already reviewed a previous stage of this beneficiary list."
            )
        return None

    def _check_approval_permissions_and_sod(self, pending=None):
        self.ensure_one()
        issue = self._get_sod_and_permission_issue(pending=pending)
        if issue:
            if "Role-based access" in issue or "role to act" in issue:
                raise AccessError(issue)
            raise UserError(issue)

    def action_approve_stage(self, reason=None):
        for rec in self:
            pending = rec.pending_stage_ids[:1]
            rec._check_approval_permissions_and_sod(pending=pending)
        return super().action_approve_stage(reason=reason)

    def action_reject_stage(self, reason=None):
        for rec in self:
            if not (reason or "").strip():
                raise ValidationError(_("A rejection reason is required when rejecting a beneficiary list."))
            pending = rec.pending_stage_ids[:1]
            rec._check_approval_permissions_and_sod(pending=pending)
        return super().action_reject_stage(reason=reason)


class G2PWorkflowPendingStageRefugee(models.Model):
    _inherit = "g2p.workflow.pending.stage"

    list_created_by = fields.Many2one(
        "res.users",
        related="list_id.create_uid",
        string="Submitted By",
        readonly=True,
    )
    can_current_user_act = fields.Boolean(
        string="Can Approve / Reject",
        compute="_compute_user_approval_eligibility",
        store=False,
    )
    sod_block_reason = fields.Char(
        string="Approval Restriction Notice",
        compute="_compute_user_approval_eligibility",
        store=False,
    )

    @api.depends(
        "list_id",
        "list_id.create_uid",
        "list_id.stage_history_ids.acted_by",
        "current_stage_id.group_id",
    )
    @api.depends_context("uid")
    def _compute_user_approval_eligibility(self):
        for rec in self:
            if not rec.list_id:
                rec.can_current_user_act = False
                rec.sod_block_reason = False
                continue
            issue = rec.list_id._get_sod_and_permission_issue(pending=rec)
            rec.can_current_user_act = not bool(issue)
            rec.sod_block_reason = issue or False

    def action_approve(self):
        self.ensure_one()
        self.list_id._check_approval_permissions_and_sod(pending=self)
        return super().action_approve()

    def action_reject(self):
        self.ensure_one()
        self.list_id._check_approval_permissions_and_sod(pending=self)
        return super().action_reject()

    @api.model
    def get_approval_overview_stats(self):
        """Return queue & history counts across pending, approved, and rejected workflow records."""
        queue_domain = self.get_approval_queue_domain()
        pending_count = self.search_count(queue_domain)
        History = self.env["g2p.workflow.stage.history"]
        approved_count = History.search_count([("status", "=", "APPROVED")])
        rejected_count = History.search_count([("status", "=", "REJECTED")])
        return {
            "pending": pending_count,
            "approved": approved_count,
            "rejected": rejected_count,
            "all_history": approved_count + rejected_count,
        }


class G2PApprovalReasonWizardRefugee(models.TransientModel):
    _inherit = "g2p.approval.reason.wizard"

    program_mnemonic = fields.Char(
        related="pending_stage_id.program_mnemonic",
        string="Programme",
        readonly=True,
    )
    cycle_name = fields.Char(
        related="pending_stage_id.cycle_name",
        string="Cycle",
        readonly=True,
    )
    list_number = fields.Integer(
        related="pending_stage_id.list_number",
        string="List #",
        readonly=True,
    )
    list_stage = fields.Selection(
        related="pending_stage_id.list_stage",
        string="Type",
        readonly=True,
    )
    current_stage_name = fields.Char(
        related="pending_stage_id.current_stage_name",
        string="Stage",
        readonly=True,
    )
    number_of_registrants = fields.Integer(
        related="pending_stage_id.number_of_registrants",
        string="# Beneficiaries",
        readonly=True,
    )
    confirmation_message = fields.Char(
        string="Confirmation",
        compute="_compute_confirmation_message",
        store=False,
    )

    @api.depends(
        "action_type",
        "program_mnemonic",
        "cycle_name",
        "list_number",
        "current_stage_name",
        "number_of_registrants",
    )
    def _compute_confirmation_message(self):
        for rec in self:
            verb = "APPROVE" if rec.action_type == "approve" else "REJECT"
            rec.confirmation_message = _(
                "Confirm %(verb)s: %(prog)s / %(cycle)s / List #%(list_num)s "
                "(%(count)s beneficiaries) at stage '%(stage)s'."
            ) % {
                "verb": verb,
                "prog": rec.program_mnemonic or "-",
                "cycle": rec.cycle_name or "-",
                "list_num": rec.list_number or 1,
                "count": rec.number_of_registrants or 0,
                "stage": rec.current_stage_name or "-",
            }

    def action_confirm(self):
        self.ensure_one()
        if self.action_type == "reject" and not (self.reason or "").strip():
            raise ValidationError(_("A non-empty rejection reason is required."))
        pending = self.pending_stage_id
        if pending and pending.list_id:
            pending.list_id._check_approval_permissions_and_sod(pending=pending)
        return super().action_confirm()


class G2PWorkflowStageDefinitionRefugee(models.Model):
    _inherit = "g2p.workflow.stage.definition"

    def unlink(self):
        if not self.env.context.get("deleting_parent_program"):
            History = self.env["g2p.workflow.stage.history"].sudo()
            Pending = self.env["g2p.workflow.pending.stage"].sudo()
            for stage in self:
                if History.search_count([("stage_id", "=", stage.id)]) or Pending.search_count(
                    [("current_stage_id", "=", stage.id)]
                ):
                    raise UserError(
                        _(
                            "Cannot remove workflow stage '%s' because approval history or pending queue records already reference it. "
                            "Archive the programme or keep existing stages intact."
                        )
                        % (stage.stage_name or stage.stage_number)
                    )
        return super().unlink()
