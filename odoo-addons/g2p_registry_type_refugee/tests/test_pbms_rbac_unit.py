import os
import sys
import types
import unittest
from unittest.mock import MagicMock

# Lightweight stub for odoo imports so standalone unit tests can run without Odoo runtime
if "odoo" not in sys.modules:
    odoo_mod = types.ModuleType("odoo")
    odoo_mod.api = types.SimpleNamespace(model=lambda fn: fn)
    odoo_mod.models = types.SimpleNamespace(Model=object)
    odoo_mod.exceptions = types.SimpleNamespace(AccessDenied=Exception)
    sys.modules["odoo"] = odoo_mod
    sys.modules["odoo.exceptions"] = odoo_mod.exceptions

sys.path.insert(
    0,
    os.path.join(os.path.dirname(__file__), "..", "models"),
)

from res_users_pbms_access import (  # noqa: E402
    APPROVAL_AND_SUPER_GROUP_XMLIDS,
    DISALLOWED_ADMIN_GROUP_XMLIDS,
    PBMS_ADMIN_GROUP_XMLIDS,
    PBMS_APPROVER_GROUP_XMLIDS,
    ResUsersPbmsAccess,
)


class TestPbmsRbacUnit(unittest.TestCase):
    def setUp(self):
        self.resolver = ResUsersPbmsAccess()._resolve_pbms_role_from_claims

    def test_resolve_roles_from_keycloak_claims(self):
        self.assertEqual(
            self.resolver({"portal_pbms", "pbms_admin"}, username="admin"),
            "admin",
        )
        self.assertEqual(
            self.resolver({"portal_pbms", "pbms_approver"}, username="alex.carter"),
            "approver",
        )
        self.assertEqual(
            self.resolver({"portal_pbms", "pbms_staff"}, username="staff"),
            "staff",
        )
        self.assertEqual(
            self.resolver({"portal_pbms", "pbms_disbursement_approver"}, username="finance.user"),
            "disbursement_approver",
        )
        # PBMS-specific roles alone must never grant access without the portal scope.
        self.assertIsNone(self.resolver({"pbms_admin"}, username="admin"))
        self.assertIsNone(self.resolver({"pbms_approver"}, username="alex.carter"))
        # Fallback by canonical username when role claim omitted
        self.assertEqual(self.resolver({"portal_pbms"}, username="admin"), "admin")
        self.assertEqual(
            self.resolver({"portal_pbms"}, username="alex.carter"),
            "approver",
        )
        self.assertIsNone(self.resolver({"portal_pbms"}, username="other.user"))

    def test_admin_and_approver_separation(self):
        admin_set = set(PBMS_ADMIN_GROUP_XMLIDS)
        approver_set = set(PBMS_APPROVER_GROUP_XMLIDS)
        approval_set = set(APPROVAL_AND_SUPER_GROUP_XMLIDS)
        disallowed_for_non_admin = set(DISALLOWED_ADMIN_GROUP_XMLIDS)

        # Admin must never contain super admin or any approval group
        self.assertTrue(admin_set.isdisjoint(approval_set))
        self.assertNotIn("g2p_pbms.group_program_super_administration", admin_set)
        self.assertIn("base.group_system", admin_set)
        self.assertIn("base.group_erp_manager", admin_set)
        self.assertIn("g2p_pbms.group_program_administration", admin_set)

        # Approver (Alex Carter) approves both Enrolment & Disbursement without system/program admin
        self.assertTrue(approver_set.isdisjoint(disallowed_for_non_admin))
        self.assertNotIn("g2p_pbms.group_program_administration", approver_set)
        self.assertNotIn("g2p_pbms.group_program_editor", approver_set)
        self.assertIn("g2p_pbms.group_enrolment_approval", approver_set)
        self.assertIn("g2p_pbms.group_disbursement_approval", approver_set)


if __name__ == "__main__":
    unittest.main(verbosity=2)
