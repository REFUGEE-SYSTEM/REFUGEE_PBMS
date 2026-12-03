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
    "g2p_pbms.group_program_administration",
    "g2p_pbms.group_enrolment_operation",
    "g2p_pbms.group_disbursement_operation",
    "g2p_pbms.group_geography_operation",
    "g2p_pbms.group_service_provider_operation",
    "g2p_pbms.group_audit_operation",
)

PBMS_STAFF_GROUP_XMLIDS = (
    "base.group_user",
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
        """Return a PBMS RBAC role only for identities explicitly scoped to PBMS."""
        if PBMS_REQUIRED_ROLE not in all_roles:
            return None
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
                grp = self.env.ref(xmlid, raise_if_not_found=False)
                if grp:
                    disallowed_ids.add(grp.id)
        if pbms_role in ("admin", "staff"):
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
        """Idempotently align optional OIDC signup defaults and known PBMS RBAC accounts.

        Odoo 17's built-in auth_oauth provider does not define OIDC-specific fields.
        OCA auth_oidc and other extensions may add them, so inspect the model before
        querying or writing optional fields.
        """
        Provider = self.env["auth.oauth.provider"].sudo()
        provider_fields = Provider._fields
        if "flow" in provider_fields and "signup_default_groups" in provider_fields:
            oidc_flows = ["id_token", "id_token_code", "oidc", "oidc_code"]
            oidc_providers = Provider.search([("flow", "in", oidc_flows)])
            internal_group = self.env.ref("base.group_user", raise_if_not_found=False)
            if internal_group:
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
        Provider = self.env["auth.oauth.provider"]
        oauth_provider = Provider.browse(provider).exists()
        provider_fields = Provider._fields
        flow = oauth_provider.flow if oauth_provider and "flow" in provider_fields else "access_token"
        is_oidc = flow in ("id_token", "id_token_code", "oidc", "oidc_code") or str(flow).startswith("oidc")

        # OCA auth_oidc validates the ID token before calling this method and
        # passes the decoded claims in validation. Core Odoo 17 auth_oauth also
        # passes the UserInfo response here. Do not depend on non-standard
        # combine_tokens()/flow fields that are absent from core Odoo 17.
        claims = dict(validation or {})
        if is_oidc:
            combine_tokens = getattr(oauth_provider, "combine_tokens", None)
            if callable(combine_tokens):
                claims = combine_tokens(
                    params.get("access_token"), params.get("id_token"), claims
                ) or claims

        has_role_claims = any(
            key in claims for key in ("realm_access", "resource_access", "roles")
        )
        pbms_role = None
        if is_oidc or has_role_claims:
            realm_roles = (claims.get("realm_access") or {}).get("roles") or []
            client_roles = (
                (claims.get("resource_access") or {})
                .get(oauth_provider.client_id or "" if oauth_provider else "", {})
                .get("roles")
                or []
            )
            all_roles = set(realm_roles) | set(client_roles) | set(claims.get("roles") or [])
            username = claims.get("preferred_username") or claims.get("user_id") or claims.get("sub")
            if PBMS_REQUIRED_ROLE not in all_roles:
                _logger.warning(
                    "PBMS OAuth/OIDC login denied for user %s: missing role %s",
                    username,
                    PBMS_REQUIRED_ROLE,
                )
                if "g2p.pbms.audit.log" in self.env:
                    self.env["g2p.pbms.audit.log"].log_event(
                        "access_denied",
                        "DENIED",
                        target_model="res.users",
                        action_name="_auth_oauth_signin",
                        reason=f"OAuth/OIDC login denied for {username}: missing role {PBMS_REQUIRED_ROLE}",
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
