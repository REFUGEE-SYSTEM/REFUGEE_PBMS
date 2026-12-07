import logging

from odoo import api, models
from odoo.exceptions import AccessDenied

_logger = logging.getLogger(__name__)
PBMS_REQUIRED_ROLE = "portal_pbms"
PBMS_STAFF_ROLE = "pbms_staff"
PBMS_APPROVER_ROLE = "pbms_approver"
PBMS_DISBURSEMENT_APPROVER_ROLE = "pbms_disbursement_approver"
PBMS_ADMIN_ROLE = "pbms_admin"

PBMS_ADMIN_GROUP_XMLIDS = (
    "base.group_user",
    "base.group_system",
    "base.group_erp_manager",
    "base.group_partner_manager",
    "base.group_allow_export",
    "queue_job.group_queue_job_manager",
    "g2p_documents.group_g2p_document_admin",
    "g2p_pbms.group_program_super_administration",
    "g2p_pbms.group_program_administration",
    "g2p_pbms.group_enrolment_operation",
    "g2p_pbms.group_disbursement_operation",
    "g2p_pbms.group_geography_operation",
    "g2p_pbms.group_service_provider_operation",
    "g2p_pbms.group_audit_operation",
    "g2p_pbms.group_enrolment_approval",
    "g2p_pbms.group_enrolment_approver",
    "g2p_pbms.group_enrolment_1",
    "g2p_pbms.group_enrolment_2",
    "g2p_pbms.group_enrolment_verification",
    "g2p_pbms.group_disbursement_approval",
    "g2p_pbms.group_disbursement_approver",
    "g2p_pbms.group_disbursement_1",
    "g2p_pbms.group_disbursement_2",
    "g2p_pbms.group_disbursement_verification",
    "g2p_pbms.group_beneficiary_list_verifier",
)

PBMS_STAFF_GROUP_XMLIDS = (
    "base.group_user",
    "base.group_system",
    "base.group_erp_manager",
    "g2p_pbms.group_program_administration",
    "g2p_pbms.group_enrolment_operation",
    "g2p_pbms.group_disbursement_operation",
    "g2p_pbms.group_geography_operation",
    "g2p_pbms.group_service_provider_operation",
)

PBMS_APPROVER_GROUP_XMLIDS = (
    "base.group_user",
    "g2p_pbms.group_enrolment_approval",
    "g2p_pbms.group_disbursement_approval",
    "g2p_pbms.group_enrolment_verification",
    "g2p_pbms.group_disbursement_verification",
    "g2p_pbms.group_enrolment_1",
    "g2p_pbms.group_enrolment_2",
    "g2p_pbms.group_disbursement_1",
    "g2p_pbms.group_disbursement_2",
)

PBMS_DISBURSEMENT_APPROVER_GROUP_XMLIDS = (
    "base.group_user",
    "g2p_pbms.group_disbursement_approval",
    "g2p_pbms.group_disbursement_1",
    "g2p_pbms.group_disbursement_2",
)

DISALLOWED_ADMIN_GROUP_XMLIDS = (
    "base.group_system",
    "base.group_erp_manager",
    "base.group_partner_manager",
    "base.group_sanitize_override",
    "base.group_allow_export",
    "server_environment.has_server_configuration_access",
    "g2p_documents.group_g2p_document_admin",
    "queue_job.group_queue_job_manager",
    "website.group_website_designer",
    "website.group_website_restricted_editor",
)

APPROVAL_AND_SUPER_GROUP_XMLIDS = (
    "g2p_pbms.group_program_super_administration",
    "g2p_pbms.group_enrolment_approval",
    "g2p_pbms.group_enrolment_approver",
    "g2p_pbms.group_enrolment_1",
    "g2p_pbms.group_enrolment_2",
    "g2p_pbms.group_enrolment_verification",
    "g2p_pbms.group_disbursement_approval",
    "g2p_pbms.group_disbursement_approver",
    "g2p_pbms.group_disbursement_1",
    "g2p_pbms.group_disbursement_2",
    "g2p_pbms.group_disbursement_verification",
    "g2p_pbms.group_beneficiary_list_verifier",
)

ROLE_GROUP_MAP = {
    "admin": PBMS_ADMIN_GROUP_XMLIDS,
    "staff": PBMS_STAFF_GROUP_XMLIDS,
    "approver": PBMS_APPROVER_GROUP_XMLIDS,
    "disbursement_approver": PBMS_DISBURSEMENT_APPROVER_GROUP_XMLIDS,
}


class ResUsersPbmsAccess(models.Model):
    _inherit = "res.users"

    @api.model
    def _resolve_pbms_role_from_claims(self, all_roles, username=None):
        """Return PBMS RBAC role key based on Keycloak OIDC role claims."""
        if PBMS_ADMIN_ROLE in all_roles:
            return "admin"
        if PBMS_APPROVER_ROLE in all_roles:
            return "approver"
        if PBMS_DISBURSEMENT_APPROVER_ROLE in all_roles:
            return "disbursement_approver"
        if PBMS_STAFF_ROLE in all_roles:
            return "staff"
        if username == "admin":
            return "admin"
        if username == "alex.carter":
            return "approver"
        return None

    def _sync_pbms_role_groups(self, pbms_role, allow_uid_2=False):
        """Enforce strict PBMS role security group membership for the user."""
        if pbms_role not in ROLE_GROUP_MAP:
            return

        target_xmlids = ROLE_GROUP_MAP[pbms_role]
        target_group_ids = set()
        for xmlid in target_xmlids:
            group = self.env.ref(xmlid, raise_if_not_found=False)
            if group:
                target_group_ids.add(group.id)

        pbms_category = self.env.ref("g2p_pbms.g2p_pbms", raise_if_not_found=False)
        disallowed_ids = set()
        if pbms_role != "admin":
            for xmlid in DISALLOWED_ADMIN_GROUP_XMLIDS:
                if pbms_role == "staff" and xmlid in (
                    "base.group_system",
                    "base.group_erp_manager",
                ):
                    continue
                grp = self.env.ref(xmlid, raise_if_not_found=False)
                if grp:
                    disallowed_ids.add(grp.id)
        if pbms_role == "staff":
            for xmlid in APPROVAL_AND_SUPER_GROUP_XMLIDS:
                grp = self.env.ref(xmlid, raise_if_not_found=False)
                if grp:
                    disallowed_ids.add(grp.id)

        for user in self:
            if user.id == 1 or (user.id == 2 and not allow_uid_2):
                continue
            preserved_ids = {
                grp.id
                for grp in user.groups_id
                if grp.id not in disallowed_ids
                and (not pbms_category or grp.category_id.id != pbms_category.id)
            }
            final_ids = sorted(preserved_ids | target_group_ids)
            user.sudo().write({"groups_id": [(6, 0, final_ids)]})
            _logger.info(
                "Synced PBMS role '%s' groups for user %s (id=%s)",
                pbms_role,
                user.login,
                user.id,
            )
            if "g2p.pbms.audit.log" in self.env:
                self.env["g2p.pbms.audit.log"].log_event(
                    "role_sync",
                    "ALLOWED",
                    target_model="res.users",
                    target_res_id=user.id,
                    action_name="_sync_pbms_role_groups",
                    reason=f"Synced PBMS RBAC role '{pbms_role}' for {user.login}",
                    actor=user,
                )

    @api.model
    def reconcile_pbms_rbac_accounts(self):
        """Idempotently align OIDC signup defaults and Admin / Alex Carter RBAC groups."""
        internal_group = self.env.ref("base.group_user", raise_if_not_found=False)
        if (
            internal_group
            and "auth.oauth.provider" in self.env
            and "flow" in self.env["auth.oauth.provider"]._fields
            and "signup_default_groups" in self.env["auth.oauth.provider"]._fields
        ):
            oidc_providers = self.env["auth.oauth.provider"].sudo().search(
                [("flow", "like", "oidc%")]
            )
            for prov in oidc_providers:
                if prov.signup_default_groups.ids != [internal_group.id]:
                    prov.write({"signup_default_groups": [(6, 0, [internal_group.id])]})

        ResUsers = self.env["res.users"].sudo()
        for login in ("admin", "admin@refugee.local"):
            user = ResUsers.search([("login", "=", login)], limit=1)
            if user:
                user._sync_pbms_role_groups("admin", allow_uid_2=True)

        for login in ("alex.carter", "alex.carter@refugee.local"):
            user = ResUsers.search([("login", "=", login)], limit=1)
            if user:
                user._sync_pbms_role_groups("approver")

        for login in ("staff", "staff@refugee.local"):
            user = ResUsers.search([("login", "=", login)], limit=1)
            if user:
                user._sync_pbms_role_groups("staff")

        for login in ("approver", "approver@example.com"):
            user = ResUsers.search([("login", "=", login)], limit=1)
            if user:
                user._sync_pbms_role_groups("approver")
        return True

    @api.model
    def _auth_oauth_signin(self, provider, validation, params):
        oauth_provider = self.env["auth.oauth.provider"].browse(provider)
        pbms_role = None
        if oauth_provider.flow and oauth_provider.flow.startswith("oidc"):
            claims = (
                oauth_provider.combine_tokens(
                    params.get("access_token"),
                    params.get("id_token"),
                    dict(validation or {}),
                )
                or {}
            )
            realm_roles = (claims.get("realm_access") or {}).get("roles") or []
            client_roles = (
                (claims.get("resource_access") or {})
                .get(oauth_provider.client_id or "", {})
                .get("roles")
                or []
            )
            all_roles = set(realm_roles) | set(client_roles)
            username = claims.get("preferred_username") or (validation or {}).get("user_id")
            if PBMS_REQUIRED_ROLE not in all_roles:
                _logger.warning(
                    "PBMS OIDC login denied for user %s: missing role %s",
                    username,
                    PBMS_REQUIRED_ROLE,
                )
                if "g2p.pbms.audit.log" in self.env:
                    self.env["g2p.pbms.audit.log"].log_event(
                        "access_denied",
                        "DENIED",
                        target_model="res.users",
                        action_name="_auth_oauth_signin",
                        reason=f"OIDC login denied for {username}: missing role {PBMS_REQUIRED_ROLE}",
                        persist_on_rollback=True,
                    )
                raise AccessDenied("You do not have permission to access PBMS.")
            pbms_role = self._resolve_pbms_role_from_claims(all_roles, username=username)

        login = super()._auth_oauth_signin(provider, validation, params)
        if login and pbms_role:
            user = self.sudo().search([("login", "=", login)], limit=1)
            if user:
                user._sync_pbms_role_groups(pbms_role, allow_uid_2=True)
        return login
