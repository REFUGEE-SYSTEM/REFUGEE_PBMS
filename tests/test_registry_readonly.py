#!/usr/bin/env python3
"""Verify the PBMS registry account can read, but cannot mutate, registry data."""
import subprocess
import unittest
from pathlib import Path


def load_env():
    values = {}
    for line in Path(".env").read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            values[key] = value
    return values


class RegistryReadOnlyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        env = load_env()
        cls.db = env.get("PBMS_SR_DB_NAME", "refugee_registry_db")
        cls.user = env.get("PBMS_SR_DB_USER", "pbms_reader")
        cls.password = env["PBMS_SR_DB_PASSWORD"]
        result = subprocess.run(
            ["docker", "ps", "--filter", "label=com.docker.compose.project=refugee-registry",
             "--filter", "label=com.docker.compose.service=postgres", "-q"],
            check=True, capture_output=True, text=True,
        )
        ids = result.stdout.strip().splitlines()
        if not ids:
            raise RuntimeError("Mock Refugee Registry PostgreSQL container is not running")
        cls.container_id = ids[0]

    def psql(self, sql):
        return subprocess.run(
            ["docker", "exec", "-e", f"PGPASSWORD={self.password}", self.container_id,
             "psql", "-h", "127.0.0.1", "-U", self.user, "-d", self.db,
             "-v", "ON_ERROR_STOP=1", "-tAc", sql],
            capture_output=True, text=True,
        )

    def test_read_only_user_can_select_registry_rows(self):
        result = self.psql("SELECT count(*) FROM public.g2p_register_refugees")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(int(result.stdout.strip()), 6)

    def test_read_only_user_cannot_insert_or_update(self):
        insert = self.psql(
            "INSERT INTO public.g2p_register_refugees (internal_record_id) VALUES ('ci-should-not-insert')"
        )
        self.assertNotEqual(insert.returncode, 0, "PBMS registry account unexpectedly has INSERT permission")
        update = self.psql(
            "UPDATE public.g2p_register_refugees SET record_name='tampered' WHERE internal_record_id='ci-refugee-001'"
        )
        self.assertNotEqual(update.returncode, 0, "PBMS registry account unexpectedly has UPDATE permission")

    def test_role_is_not_privileged(self):
        result = self.psql(
            "SELECT rolsuper, rolcreatedb, rolcreaterole FROM pg_roles WHERE rolname = current_user"
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "f|f|f")


if __name__ == "__main__":
    unittest.main(verbosity=2)
