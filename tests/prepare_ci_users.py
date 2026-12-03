#!/usr/bin/env python3
"""Create deterministic Odoo test users and reconcile their PBMS role groups."""
import os
import xmlrpc.client
from pathlib import Path


def load_env(path=".env"):
    values = {}
    for line in Path(path).read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            values[key] = value
    return values


def main():
    env = load_env()
    url = os.getenv("PBMS_ODOO_URL", f"http://127.0.0.1:{env.get('PBMS_ODOO_PORT', '8369')}")
    db = env.get("PBMS_ODOO_DB", "pbmsdb")
    admin_password = env["PBMS_ODOO_ADMIN_PASSWORD"]
    common = xmlrpc.client.ServerProxy(f"{url}/xmlrpc/2/common")
    models = xmlrpc.client.ServerProxy(f"{url}/xmlrpc/2/object")
    uid = common.authenticate(db, "admin", admin_password, {})
    if not uid:
        raise RuntimeError("Cannot authenticate to Odoo with the configured admin credentials")

    def execute(model, method, args=None, kwargs=None):
        return models.execute_kw(db, uid, admin_password, model, method, args or [], kwargs or {})

    group_rows = execute(
        "ir.model.data", "search_read",
        [[("module", "=", "base"), ("name", "=", "group_user")]],
        {"fields": ["res_id"], "limit": 1},
    )
    if not group_rows:
        raise RuntimeError("Odoo internal-user group base.group_user was not found")
    internal_group_id = group_rows[0]["res_id"]

    users = [
        ("admin@refugee.local", "PBMS CI Administrator", "PBMS_CI_ADMIN_PASSWORD", "ci-admin-password"),
        ("alex.carter@refugee.local", "Alex Carter (PBMS CI Approver)", "PBMS_CI_ALEX_PASSWORD", "ci-alex-password"),
    ]
    for login, name, env_key, default_password in users:
        password = os.getenv(env_key, default_password)
        existing = execute("res.users", "search", [[("login", "=", login)]], {"limit": 1})
        values = {
            "name": name,
            "login": login,
            "email": login,
            "password": password,
            "groups_id": [(6, 0, [internal_group_id])],
        }
        if existing:
            execute("res.users", "write", [existing, values])
        else:
            execute("res.users", "create", [values])

    execute("res.users", "reconcile_pbms_rbac_accounts")
    print("Prepared Odoo CI users and reconciled PBMS RBAC groups.")


if __name__ == "__main__":
    main()
