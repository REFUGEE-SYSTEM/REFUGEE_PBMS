#!/usr/bin/env python3
"""Verify seeded RWCNSP and RICAP programme configuration through Odoo XML-RPC."""
import os
import unittest
import xmlrpc.client
from pathlib import Path


def env_file():
    values = {}
    for line in Path(".env").read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            values[key] = value
    return values


class SeededProgramTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        env = env_file()
        cls.url = os.getenv("PBMS_ODOO_URL", f"http://127.0.0.1:{env.get('PBMS_ODOO_PORT', '8369')}")
        cls.db = env.get("PBMS_ODOO_DB", "pbmsdb")
        cls.password = env["PBMS_ODOO_ADMIN_PASSWORD"]
        cls.common = xmlrpc.client.ServerProxy(f"{cls.url}/xmlrpc/2/common")
        cls.models = xmlrpc.client.ServerProxy(f"{cls.url}/xmlrpc/2/object")
        cls.uid = cls.common.authenticate(cls.db, "admin", cls.password, {})
        if not cls.uid:
            raise RuntimeError("Odoo admin authentication failed")

    def rpc(self, model, method, args=None, kwargs=None):
        return self.models.execute_kw(self.db, self.uid, self.password, model, method, args or [], kwargs or {})

    def get_program(self, name):
        rows = self.rpc(
            "g2p.program.definition", "search_read",
            [[("program_mnemonic", "=", name)]],
            {"fields": ["id", "program_mnemonic", "target_registry", "program_status"], "limit": 2},
        )
        self.assertEqual(len(rows), 1, f"Expected exactly one programme named {name}, found {len(rows)}")
        self.assertEqual(rows[0]["target_registry"], "refugees")
        self.assertEqual(rows[0]["program_status"], "ACTIVE")
        return rows[0]

    def assert_program_rules(self, program, benefit_mnemonic, benefit_type, unit, max_quantity,
                             eligibility_mnemonic, eligibility_domain,
                             entitlement_mnemonic, entitlement_domain, quantity):
        links = self.rpc(
            "g2p.program.benefit.codes", "search_read",
            [[("program_id", "=", program["id"])]],
            {"fields": ["benefit_code_id", "max_quantity"]},
        )
        self.assertEqual(len(links), 1)
        self.assertEqual(links[0]["max_quantity"], max_quantity)
        benefit_id = links[0]["benefit_code_id"][0]
        benefit = self.rpc("g2p.benefit.codes", "read", [[benefit_id]],
                           {"fields": ["benefit_mnemonic", "benefit_type", "measurement_unit"]})[0]
        self.assertEqual(benefit["benefit_mnemonic"], benefit_mnemonic)
        self.assertEqual(benefit["benefit_type"], benefit_type)
        self.assertEqual(benefit["measurement_unit"], unit)

        eligibility = self.rpc(
            "g2p.eligibility.rule.definition", "search_read",
            [[("program_id", "=", program["id"]), ("mnemonic", "=", eligibility_mnemonic)]],
            {"fields": ["mnemonic", "pbms_domain", "target_registry"], "limit": 2},
        )
        self.assertEqual(len(eligibility), 1)
        self.assertEqual(eligibility[0]["target_registry"], "refugees")
        self.assertEqual(eligibility[0]["pbms_domain"], eligibility_domain)

        entitlement = self.rpc(
            "g2p.entitlement.rule.definition", "search_read",
            [[("program_id", "=", program["id"]), ("mnemonic", "=", entitlement_mnemonic)]],
            {"fields": ["mnemonic", "pbms_domain", "quantity", "target_registry", "benefit_code_id"], "limit": 2},
        )
        self.assertEqual(len(entitlement), 1)
        self.assertEqual(entitlement[0]["target_registry"], "refugees")
        self.assertEqual(entitlement[0]["pbms_domain"], entitlement_domain)
        self.assertEqual(entitlement[0]["quantity"], quantity)
        self.assertEqual(entitlement[0]["benefit_code_id"][0], benefit_id)

    def test_rwc_nutrition_program_configuration(self):
        program = self.get_program("Refugee Women & Children Nutrition Support Program (RWCNSP)")
        self.assert_program_rules(
            program, "MATERNAL_KIT", "COMMODITY", "kit", 1.0,
            "RWCNSP", '[("gender", "=", "FEMALE")]',
            "RWCNSP_MATERNAL_ENT", '[("lifecycle_status", "=", "ACTIVE")]', 1.0,
        )

    def test_individual_cash_program_configuration(self):
        program = self.get_program("Refugee Individual Cash Assistance Program")
        self.assert_program_rules(
            program, "INDIVIDUAL_CASH", "CASH_DIGITAL", "UGX", 1000.0,
            "RICAP_ELIGIBLE", '[("legal_status", "=", "RECOGNISED_REFUGEE")]',
            "RICAP_CASH_ENT", '[("marital_status", "=", "SINGLE")]', 1000.0,
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
