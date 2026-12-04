#!/usr/bin/env bash
set -euo pipefail

if [[ "${1:-}" == "--help" || "${1:-}" == "-h" ]]; then
  cat <<'EOF'
Usage: ./scripts/up.sh

Starts the standalone Refugee-PBMS stack and runs idempotent initialization.
EOF
  exit 0
fi

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

if [[ ! -f .env ]]; then
  echo "[up] .env not found; running ./scripts/init-env.sh ..."
  ./scripts/init-env.sh
fi

set -a
# shellcheck disable=SC1091
source .env
set +a

echo "[up] Ensuring Keycloak realm, roles, and OIDC client exist ..."
python3 ./scripts/setup-keycloak.py --optional

set -a
# shellcheck disable=SC1091
source .env
set +a

ODOO_DB="${PBMS_ODOO_DB:-pbmsdb}"
DB_USER="${PBMS_DB_USER:-pbmsuser}"

echo "[up] Starting Postgres and Redis ..."
docker compose up -d --wait postgres redis

HAS_ODOO="$(docker compose exec -T postgres psql -U "$DB_USER" -d "$ODOO_DB" -tAc \
  "SELECT 1 FROM information_schema.tables WHERE table_schema='public' AND table_name='ir_module_module'" || true)"

REQUIRED_MODULES="base,queue_job,g2p_pbms,g2p_pbms_program_access,g2p_auth_oidc,g2p_auth_oidc_keycloak,g2p_disable_password_login,g2p_registry_type_refugee"

if [[ "$HAS_ODOO" != "1" ]]; then
  echo "[up] Initializing Odoo database '${ODOO_DB}' with ${REQUIRED_MODULES} ..."
  docker compose run --rm --no-deps -T pbms-odoo \
    odoo -d "$ODOO_DB" -i "$REQUIRED_MODULES" --stop-after-init --without-demo=all

  echo "[up] Setting Odoo admin password ..."
  ADMIN_HASH="$(docker compose run --rm --no-deps --entrypoint python3 -T -e NEW_PW="$PBMS_ODOO_ADMIN_PASSWORD" pbms-odoo \
    -c 'import os; from passlib.context import CryptContext; print(CryptContext(["pbkdf2_sha512"]).hash(os.environ["NEW_PW"]))')"
  docker compose exec -T postgres psql -v ON_ERROR_STOP=1 -U "$DB_USER" -d "$ODOO_DB" -v pw_hash="$ADMIN_HASH" <<'SQL'
UPDATE res_users SET password = :'pw_hash' WHERE login = 'admin';
SQL
else
  MISSING_MODS="$(docker compose exec -T postgres psql -U "$DB_USER" -d "$ODOO_DB" -tAc \
    "SELECT string_agg(name, ',') FROM ir_module_module WHERE name IN ('g2p_pbms_program_access','g2p_auth_oidc','g2p_auth_oidc_keycloak','g2p_disable_password_login','g2p_registry_type_refugee') AND state != 'installed'" || true)"
  echo "[up] Ensuring required modules are installed and upgrading g2p_registry_type_refugee in '${ODOO_DB}' ..."
  docker compose stop pbms-odoo >/dev/null 2>&1 || true
  if [[ -n "$MISSING_MODS" ]]; then
    docker compose run --rm --no-deps -T pbms-odoo \
      odoo -d "$ODOO_DB" -i "$MISSING_MODS" -u g2p_registry_type_refugee --stop-after-init --without-demo=all
  else
    docker compose run --rm --no-deps -T pbms-odoo \
      odoo -d "$ODOO_DB" -u g2p_registry_type_refugee --stop-after-init --without-demo=all
  fi
fi

echo "[up] Configuring PBMS ir_config_parameter URLs and Keycloak OIDC provider ..."
STAFF_URL="http://pbms-staff-api:8000"
BRIDGE_URL="http://host.docker.internal:${BRIDGE_API_PORT:-8395}"
KC_ISSUER="${PBMS_KEYCLOAK_ISSUER_URL:-http://localhost:8280/realms/refugee}"
KC_ISSUER="${KC_ISSUER%/}"
KC_CLIENT_ID="${PBMS_KEYCLOAK_CLIENT_ID:-refugee-pbms-odoo}"
KC_CLIENT_SECRET="${PBMS_KEYCLOAK_CLIENT_SECRET:-}"
KC_AUTH_URL="${KC_ISSUER}/protocol/openid-connect/auth"
KC_TOKEN_URL="${KC_ISSUER}/protocol/openid-connect/token"
KC_USERINFO_URL="${KC_ISSUER}/protocol/openid-connect/userinfo"
KC_JWKS_URL="${KC_ISSUER}/protocol/openid-connect/certs"
KC_LOGOUT_URL="${KC_ISSUER}/protocol/openid-connect/logout?client_id=${KC_CLIENT_ID}&post_logout_redirect_uri=http%3A%2F%2Flocalhost%3A${PBMS_ODOO_PORT:-8369}%2Fweb"

docker compose exec -T postgres psql -v ON_ERROR_STOP=1 -U "$DB_USER" -d "$ODOO_DB" \
  -v staff_url="$STAFF_URL" -v bridge_url="$BRIDGE_URL" \
  -v kc_client_id="$KC_CLIENT_ID" -v kc_client_secret="$KC_CLIENT_SECRET" \
  -v kc_auth="$KC_AUTH_URL" -v kc_token="$KC_TOKEN_URL" \
  -v kc_userinfo="$KC_USERINFO_URL" -v kc_jwks="$KC_JWKS_URL" \
  -v kc_logout="$KC_LOGOUT_URL" <<'SQL'
INSERT INTO ir_config_parameter (key, value, create_uid, create_date, write_uid, write_date)
VALUES
  ('g2p_pbms.staff_portal_api_url', :'staff_url', 1, NOW(), 1, NOW()),
  ('g2p_pbms.g2p_bridge_api_url', :'bridge_url', 1, NOW(), 1, NOW()),
  ('g2p_pbms.keymanager_sign_application_id', 'pbms', 1, NOW(), 1, NOW()),
  ('auth_oauth.authorization_header', 'True', 1, NOW(), 1, NOW())
ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, write_date = NOW();

UPDATE auth_oauth_provider
SET client_id = :'kc_client_id',
    client_secret = :'kc_client_secret',
    auth_endpoint = :'kc_auth',
    token_endpoint = :'kc_token',
    validation_endpoint = :'kc_userinfo',
    jwks_uri = :'kc_jwks',
    logout_uri = :'kc_logout',
    allow_signup = 'yes',
    sync_user_groups = 'never',
    enabled = true,
    token_map = 'email:user_id name:name email:email phone_number:phone birthdate:birthdate gender:gender address:address picture:picture client_roles:groups'
WHERE flow LIKE 'oidc%';

INSERT INTO ir_config_parameter (key, value, create_uid, create_date, write_uid, write_date)
SELECT 'g2p_disable_password_login.direct_oauth_provider', id::text, 1, NOW(), 1, NOW()
FROM auth_oauth_provider
WHERE flow LIKE 'oidc%' AND enabled = true
ORDER BY id
LIMIT 1
ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, write_date = NOW();
SQL

if docker ps --filter "label=com.docker.compose.project=refugee-registry" --filter "label=com.docker.compose.service=postgres" -q | grep -q .; then
  echo "[up] Granting read-only access on Refugee-Registry Postgres ..."
  ./scripts/grant-registry-readonly.sh || true
fi

echo "[up] Building and starting all Refugee-PBMS services ..."
docker compose up -d --build --wait

echo "[up] Reconciling PBMS RBAC accounts and OIDC signup defaults ..."
docker compose exec -T pbms-odoo odoo shell -c /etc/odoo/odoo.conf -d "$ODOO_DB" --no-http <<'PY' >/dev/null
env["res.users"].reconcile_pbms_rbac_accounts()
env.cr.commit()
PY

echo "[up] Refugee-PBMS is ready!"
echo "  PBMS Odoo:     http://localhost:${PBMS_ODOO_PORT:-8369}/web/login"
echo "  Staff API:     http://localhost:${PBMS_STAFF_API_PORT:-8350}/docs"
