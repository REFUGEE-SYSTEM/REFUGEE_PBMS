#!/usr/bin/env python3
"""Idempotently provision Keycloak realm, roles, refugee-pbms-odoo client, and PBMS users."""

from __future__ import annotations

import json
import os
import secrets
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
OPTIONAL = "--optional" in sys.argv

REALM_ROLES = [
    ("portal_intake", "Access Intake Form application"),
    ("portal_registry", "Access Refugee Registry application"),
    ("portal_pbms", "Access PBMS application"),
    ("portal_dashboard", "Access Dashboard applications"),
    ("pbms_staff", "PBMS Staff: create programs, enrolment cycles, and disbursement cycles"),
    ("pbms_approver", "PBMS Approver: approve or reject enrolment and disbursement cycles"),
    ("pbms_disbursement_approver", "PBMS Disbursement Approver: approve or reject disbursement cycles only"),
    ("pbms_admin", "PBMS System Administrator: manage users, roles, programs, master data, and system config (no approvals)"),
]

DEFAULT_USERS = [
    ("staff", "Local", "Developer", "staff@refugee.local", "staff", ["portal_intake", "portal_registry", "portal_pbms", "portal_dashboard", "pbms_staff"]),
    ("alex.carter", "Alex", "Carter", "alex.carter@refugee.local", "staff", ["portal_registry", "portal_pbms", "pbms_approver"]),
    ("admin", "Portal", "Administrator", "admin@refugee.local", "admin", ["portal_intake", "portal_registry", "portal_pbms", "portal_dashboard", "pbms_admin"]),
]
REMOVED_USERS = ("approver",)


def load_env_file(path: Path) -> dict[str, str]:
    data: dict[str, str] = {}
    if not path.is_file():
        return data
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        data[k.strip()] = v.strip().strip('"').strip("'")
    return data


def upsert_env_var(env_path: Path, key: str, value: str) -> None:
    if not env_path.is_file():
        return
    lines = env_path.read_text(encoding="utf-8").splitlines()
    updated = False
    out = []
    for line in lines:
        if line.startswith(f"{key}="):
            out.append(f"{key}={value}")
            updated = True
        else:
            out.append(line)
    if not updated:
        out.append(f"{key}={value}")
    env_path.write_text("\n".join(out) + "\n", encoding="utf-8")


def kc_req(base_url: str, path: str, method: str = "GET", token: str | None = None, body=None, form: dict | None = None):
    headers: dict[str, str] = {}
    payload = None
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if form is not None:
        headers["Content-Type"] = "application/x-www-form-urlencoded"
        payload = urllib.parse.urlencode(form).encode()
    elif body is not None:
        headers["Content-Type"] = "application/json"
        payload = json.dumps(body).encode()

    req = urllib.request.Request(f"{base_url}{path}", data=payload, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=8) as resp:
            raw = resp.read().decode()
            return json.loads(raw) if raw else None
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode(errors="replace")
        raise RuntimeError(f"HTTP {exc.code} on {method} {path}: {detail}") from exc


def parse_issuer(issuer_url: str) -> tuple[str, str]:
    clean = issuer_url.rstrip("/")
    if "/realms/" in clean:
        base, realm = clean.split("/realms/", 1)
        return base, realm.split("/", 1)[0]
    return clean, "refugee"


def is_keycloak_reachable(kc_base: str) -> bool:
    try:
        with urllib.request.urlopen(
            f"{kc_base}/realms/master/.well-known/openid-configuration",
            timeout=2,
        ) as resp:
            return resp.status == 200
    except Exception:
        return False


def ensure_keycloak_running(kc_base: str, auto_start: bool) -> None:
    if is_keycloak_reachable(kc_base) or not auto_start:
        return
    parsed = urllib.parse.urlparse(kc_base)
    if parsed.hostname not in ("localhost", "127.0.0.1"):
        return
    compose_file = ROOT_DIR / "docker-compose.keycloak.yml"
    if not compose_file.is_file():
        return
    print(f"[setup-keycloak] Keycloak not reachable at {kc_base}; starting standalone Keycloak ...")
    try:
        subprocess.run(
            ["docker", "compose", "-f", str(compose_file), "up", "-d"],
            cwd=str(ROOT_DIR),
            check=True,
        )
    except Exception as exc:
        print(f"[setup-keycloak] Could not start standalone Keycloak ({exc}).")
        return
    deadline = time.time() + 45
    while time.time() < deadline:
        if is_keycloak_reachable(kc_base):
            return
        time.sleep(1.5)


def main() -> int:
    pbms_env = load_env_file(ROOT_DIR / ".env")
    reg_env = load_env_file(ROOT_DIR.parent / "Refugee-Registry" / ".env")
    if not reg_env:
        reg_env = load_env_file(ROOT_DIR.parent.parent / "Refugee-Registry" / ".env")

    def get_val(key: str, default: str = "") -> str:
        return os.environ.get(key) or pbms_env.get(key) or default

    issuer_url = get_val("PBMS_KEYCLOAK_ISSUER_URL", "http://localhost:8280/realms/refugee")
    kc_base, realm = parse_issuer(issuer_url)
    client_id = get_val("PBMS_KEYCLOAK_CLIENT_ID", "refugee-pbms-odoo")
    client_secret = get_val("PBMS_KEYCLOAK_CLIENT_SECRET", "")
    odoo_port = get_val("PBMS_ODOO_PORT", "8369")
    admin_user = (
        get_val("PBMS_KEYCLOAK_ADMIN")
        or reg_env.get("REFUGEE_KEYCLOAK_ADMIN")
        or reg_env.get("KEYCLOAK_ADMIN")
        or "admin"
    )
    admin_pass = (
        get_val("PBMS_KEYCLOAK_ADMIN_PASSWORD")
        or reg_env.get("REFUGEE_KEYCLOAK_ADMIN_PASSWORD")
        or reg_env.get("KEYCLOAK_ADMIN_PASSWORD")
        or "admin"
    )
    auto_start = get_val("PBMS_AUTO_KEYCLOAK", "true").lower() != "false"

    ensure_keycloak_running(kc_base, auto_start=auto_start)
    reachable = is_keycloak_reachable(kc_base)

    try:
        tok_resp = kc_req(
            kc_base,
            "/realms/master/protocol/openid-connect/token",
            method="POST",
            form={
                "grant_type": "password",
                "client_id": "admin-cli",
                "username": admin_user,
                "password": admin_pass,
            },
        )
    except Exception as exc:
        msg = f"[setup-keycloak] Keycloak setup failed at {kc_base} ({exc})."
        if OPTIONAL and not reachable:
            print(f"{msg} Skipping OIDC client sync because Keycloak is not reachable.")
            return 0
        print(
            f"ERROR: {msg}\n"
            "Set PBMS_KEYCLOAK_ADMIN / PBMS_KEYCLOAK_ADMIN_PASSWORD in .env if your Keycloak uses custom admin credentials.",
            file=sys.stderr,
        )
        return 1

    tok = tok_resp["access_token"]

    # 1. Ensure realm exists
    try:
        kc_req(kc_base, f"/admin/realms/{urllib.parse.quote(realm)}", token=tok)
    except RuntimeError as exc:
        if "HTTP 404" not in str(exc):
            raise
        kc_req(
            kc_base,
            "/admin/realms",
            method="POST",
            token=tok,
            body={
                "realm": realm,
                "enabled": True,
                "sslRequired": "none",
                "loginWithEmailAllowed": True,
                "resetPasswordAllowed": True,
            },
        )
        print(f"[setup-keycloak] Created realm '{realm}'.")

    # 2. Ensure realm roles exist
    existing_roles = {
        r["name"]: r
        for r in kc_req(kc_base, f"/admin/realms/{urllib.parse.quote(realm)}/roles", token=tok)
    }
    for rname, rdesc in REALM_ROLES:
        if rname not in existing_roles:
            kc_req(
                kc_base,
                f"/admin/realms/{urllib.parse.quote(realm)}/roles",
                method="POST",
                token=tok,
                body={"name": rname, "description": rdesc},
            )
    roles_by_name = {
        r["name"]: r
        for r in kc_req(kc_base, f"/admin/realms/{urllib.parse.quote(realm)}/roles", token=tok)
    }

    # 3. Ensure refugee-pbms-odoo client exists and secret/URIs align with .env
    redirect_uris = [f"http://localhost:{odoo_port}/*", f"http://127.0.0.1:{odoo_port}/*"]
    web_origins = [f"http://localhost:{odoo_port}", f"http://127.0.0.1:{odoo_port}"]
    post_logout = f"http://localhost:{odoo_port}/*##http://127.0.0.1:{odoo_port}/*"
    desired_scopes = ["web-origins", "acr", "profile", "roles", "basic", "email"]

    found_clients = kc_req(
        kc_base,
        f"/admin/realms/{urllib.parse.quote(realm)}/clients?clientId={urllib.parse.quote(client_id)}",
        token=tok,
    )
    if not client_secret or client_secret == "__CHANGE_ME__":
        if found_clients and found_clients[0].get("secret"):
            client_secret = found_clients[0]["secret"]
        else:
            client_secret = secrets.token_urlsafe(24).replace("-", "A").replace("_", "B")
        upsert_env_var(ROOT_DIR / ".env", "PBMS_KEYCLOAK_CLIENT_SECRET", client_secret)
        upsert_env_var(ROOT_DIR / ".env", "PBMS_KEYCLOAK_CLIENT_ID", client_id)

    if not found_clients:
        kc_req(
            kc_base,
            f"/admin/realms/{urllib.parse.quote(realm)}/clients",
            method="POST",
            token=tok,
            body={
                "clientId": client_id,
                "name": "Refugee PBMS Odoo",
                "enabled": True,
                "protocol": "openid-connect",
                "publicClient": False,
                "clientAuthenticatorType": "client-secret",
                "secret": client_secret,
                "standardFlowEnabled": True,
                "implicitFlowEnabled": False,
                "directAccessGrantsEnabled": False,
                "fullScopeAllowed": True,
                "redirectUris": redirect_uris,
                "webOrigins": web_origins,
                "attributes": {
                    "pkce.code.challenge.method": "S256",
                    "post.logout.redirect.uris": post_logout,
                    "backchannel.logout.session.required": "true",
                },
                "defaultClientScopes": desired_scopes,
            },
        )
        found_clients = kc_req(
            kc_base,
            f"/admin/realms/{urllib.parse.quote(realm)}/clients?clientId={urllib.parse.quote(client_id)}",
            token=tok,
        )
        print(f"[setup-keycloak] Created client '{client_id}'.")
    else:
        existing = found_clients[0]
        merged_redirects = sorted(set((existing.get("redirectUris") or []) + redirect_uris))
        merged_origins = sorted(set((existing.get("webOrigins") or []) + web_origins))
        attrs = dict(existing.get("attributes") or {})
        attrs.setdefault("pkce.code.challenge.method", "S256")
        attrs["post.logout.redirect.uris"] = post_logout
        attrs.setdefault("backchannel.logout.session.required", "true")
        updated = dict(existing)
        updated.update(
            {
                "enabled": True,
                "publicClient": False,
                "clientAuthenticatorType": "client-secret",
                "secret": client_secret,
                "standardFlowEnabled": True,
                "redirectUris": merged_redirects,
                "webOrigins": merged_origins,
                "attributes": attrs,
            }
        )
        kc_req(
            kc_base,
            f"/admin/realms/{urllib.parse.quote(realm)}/clients/{existing['id']}",
            method="PUT",
            token=tok,
            body=updated,
        )

    client_uuid = found_clients[0]["id"]
    realm_scopes = {
        s["name"]: s
        for s in kc_req(kc_base, f"/admin/realms/{urllib.parse.quote(realm)}/client-scopes", token=tok)
    }
    attached_scopes = {
        s["name"]
        for s in kc_req(
            kc_base,
            f"/admin/realms/{urllib.parse.quote(realm)}/clients/{client_uuid}/default-client-scopes",
            token=tok,
        )
    }
    for sname in desired_scopes:
        if sname in realm_scopes and sname not in attached_scopes:
            kc_req(
                kc_base,
                f"/admin/realms/{urllib.parse.quote(realm)}/clients/{client_uuid}/default-client-scopes/{realm_scopes[sname]['id']}",
                method="PUT",
                token=tok,
            )

    # 4. Ensure default users and realm roles exist
    for uname, fn, ln, email, pw, rnames in DEFAULT_USERS:
        users = kc_req(
            kc_base,
            f"/admin/realms/{urllib.parse.quote(realm)}/users?username={urllib.parse.quote(uname)}&exact=true",
            token=tok,
        )
        if not users:
            kc_req(
                kc_base,
                f"/admin/realms/{urllib.parse.quote(realm)}/users",
                method="POST",
                token=tok,
                body={
                    "username": uname,
                    "firstName": fn,
                    "lastName": ln,
                    "email": email,
                    "enabled": True,
                    "emailVerified": True,
                    "credentials": [{"type": "password", "value": pw, "temporary": False}],
                },
            )
            users = kc_req(
                kc_base,
                f"/admin/realms/{urllib.parse.quote(realm)}/users?username={urllib.parse.quote(uname)}&exact=true",
                token=tok,
            )
        uid = users[0]["id"]
        current = {
            r["name"]: r
            for r in kc_req(
                kc_base,
                f"/admin/realms/{urllib.parse.quote(realm)}/users/{uid}/role-mappings/realm",
                token=tok,
            )
        }
        missing = [
            {"id": roles_by_name[r]["id"], "name": r}
            for r in rnames
            if r in roles_by_name and r not in current
        ]
        if missing:
            kc_req(
                kc_base,
                f"/admin/realms/{urllib.parse.quote(realm)}/users/{uid}/role-mappings/realm",
                method="POST",
                token=tok,
                body=missing,
            )
        managed_role_names = {r[0] for r in REALM_ROLES}
        extra = [
            {"id": current[r]["id"], "name": r}
            for r in current
            if r in managed_role_names and r not in rnames
        ]
        if extra:
            kc_req(
                kc_base,
                f"/admin/realms/{urllib.parse.quote(realm)}/users/{uid}/role-mappings/realm",
                method="DELETE",
                token=tok,
                body=extra,
            )

    # 5. Remove deprecated users from the application realm
    for old_uname in REMOVED_USERS:
        old_users = kc_req(
            kc_base,
            f"/admin/realms/{urllib.parse.quote(realm)}/users?username={urllib.parse.quote(old_uname)}&exact=true",
            token=tok,
        )
        for old_u in old_users:
            kc_req(
                kc_base,
                f"/admin/realms/{urllib.parse.quote(realm)}/users/{old_u['id']}",
                method="DELETE",
                token=tok,
            )
            print(f"[setup-keycloak] Removed deprecated user '{old_uname}' from realm '{realm}'.")

    print(f"[setup-keycloak] Keycloak realm '{realm}' & client '{client_id}' ready.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
