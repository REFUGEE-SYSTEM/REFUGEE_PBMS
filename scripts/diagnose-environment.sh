#!/usr/bin/env bash
set -euo pipefail

# Read-only environment diagnostic across all 6 Refugee-Project repos.
# Never prints secrets, .env values, or account numbers.
# Usage: bash scripts/diagnose-environment.sh [--root <project-parent-dir>]

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PBMS_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
ROOT_DIR="$(cd "$PBMS_DIR/.." && pwd)"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --root) ROOT_DIR="$2"; shift 2 ;;
    -h|--help)
      echo "Usage: bash scripts/diagnose-environment.sh [--root <project-parent-dir>]"
      exit 0
      ;;
    *) echo "Unknown option: $1" >&2; exit 2 ;;
  esac
done

PASS_COUNT=0
FAIL_COUNT=0
WARN_COUNT=0

rec() {
  local st="$1" check="$2" detail="$3" fix="${4:-}"
  printf "%-5s | %-38s | %s\n" "$st" "$check" "$detail"
  if [[ -n "$fix" && "$st" != "PASS" ]]; then
    printf "      | %-38s | Fix: %s\n" "" "$fix"
  fi
  case "$st" in
    PASS) PASS_COUNT=$((PASS_COUNT + 1)) ;;
    FAIL) FAIL_COUNT=$((FAIL_COUNT + 1)) ;;
    WARN) WARN_COUNT=$((WARN_COUNT + 1)) ;;
  esac
}

echo "Refugee Project Environment Diagnose ($(TZ=Asia/Kolkata date '+%d %b %Y, %H:%M IST'))"
echo "Root: $ROOT_DIR"
printf "%-5s | %-38s | %s\n" "STATE" "CHECK" "DETAIL"
printf "%-5s-+-%-38s-+-%s\n" "-----" "--------------------------------------" "----------------------------------------"

# 1. Repos & .env checks (names only)
for r in Refugee-Registry Refugee-SPAR Refugee-G2P-Bridge Refugee-PBMS Refugee-Dashboard Staff-Portal-Hub; do
  if [[ -d "$ROOT_DIR/$r/.git" ]]; then
    br="$(git -C "$ROOT_DIR/$r" branch --show-current 2>/dev/null || echo detached)"
    rec PASS "repo:$r" "present (branch: $br)"
  else
    rec FAIL "repo:$r" "directory missing" "Clone $r into $ROOT_DIR"
  fi
done

for r in Refugee-Registry Refugee-SPAR Refugee-G2P-Bridge Refugee-PBMS Refugee-Dashboard; do
  if [[ -f "$ROOT_DIR/$r/.env" ]]; then
    rec PASS "env:$r" ".env present"
  else
    rec FAIL "env:$r" ".env missing" "cd $ROOT_DIR/$r && bash scripts/init-env.sh"
  fi
done

if [[ -f "$ROOT_DIR/Refugee-G2P-Bridge/.env" ]]; then
  if grep -qE '^BRIDGE_AGENCY_DEMO_TOKEN=.+' "$ROOT_DIR/Refugee-G2P-Bridge/.env" && \
     ! grep -qE '^BRIDGE_AGENCY_DEMO_TOKEN=__CHANGE_ME__$' "$ROOT_DIR/Refugee-G2P-Bridge/.env"; then
    rec PASS "env:BRIDGE_AGENCY_DEMO_TOKEN" "configured"
  else
    rec FAIL "env:BRIDGE_AGENCY_DEMO_TOKEN" "missing or placeholder" "cd $ROOT_DIR/Refugee-G2P-Bridge && bash scripts/init-env.sh"
  fi
fi

# 2. HTTP endpoints (proxy unset)
read_port() {
  local file="$1" key="$2" def="$3"
  if [[ -f "$file" ]]; then
    local val
    val="$(grep -E "^${key}=" "$file" | tail -n 1 | cut -d= -f2- | tr -d '"' | tr -d "'")"
    [[ -n "$val" ]] && echo "$val" || echo "$def"
  else
    echo "$def"
  fi
}

PBMS_PORT="$(read_port "$ROOT_DIR/Refugee-PBMS/.env" PBMS_ODOO_PORT 8369)"
SPAR_PORT="$(read_port "$ROOT_DIR/Refugee-SPAR/.env" SPAR_MAPPER_PORT 8390)"
BRIDGE_PORT="$(read_port "$ROOT_DIR/Refugee-G2P-Bridge/.env" BRIDGE_API_PORT 8395)"
DASH_REG_PORT="$(read_port "$ROOT_DIR/Refugee-Dashboard/.env" REGISTRY_DASHBOARD_PORT 8481)"
DASH_BENE_PORT="$(read_port "$ROOT_DIR/Refugee-Dashboard/.env" PBMS_DASHBOARD_PORT 8482)"
DASH_BR_PORT="$(read_port "$ROOT_DIR/Refugee-Dashboard/.env" BRIDGE_DASHBOARD_PORT 8483)"

check_http() {
  local name="$1" url="$2" fix="$3"
  local code
  code="$(env -u http_proxy -u https_proxy -u HTTP_PROXY -u HTTPS_PROXY -u all_proxy -u ALL_PROXY \
    curl -sL -o /dev/null -w '%{http_code}' --max-time 5 "$url" || echo 000)"
  if [[ "$code" == "200" ]]; then
    rec PASS "$name" "HTTP 200 ($url)"
  else
    rec FAIL "$name" "HTTP $code ($url)" "$fix"
  fi
}

check_http "http:pbms-odoo" "http://127.0.0.1:${PBMS_PORT}/" "cd $ROOT_DIR/Refugee-PBMS && bash scripts/up.sh"
check_http "http:spar-mapper" "http://127.0.0.1:${SPAR_PORT}/ping" "cd $ROOT_DIR/Refugee-SPAR && bash scripts/up.sh"
check_http "http:bridge-api" "http://127.0.0.1:${BRIDGE_PORT}/ping" "cd $ROOT_DIR/Refugee-G2P-Bridge && bash scripts/up.sh"
check_http "http:dashboard-registry" "http://127.0.0.1:${DASH_REG_PORT}/" "cd $ROOT_DIR/Refugee-Dashboard && bash scripts/up.sh"
check_http "http:dashboard-beneficiaries" "http://127.0.0.1:${DASH_BENE_PORT}/" "cd $ROOT_DIR/Refugee-Dashboard && bash scripts/up.sh"
check_http "http:dashboard-bridge" "http://127.0.0.1:${DASH_BR_PORT}/" "cd $ROOT_DIR/Refugee-Dashboard && bash scripts/up.sh"

# 3. Database & seed checks (aggregates only)
BRIDGE_PG="${BRIDGE_PG_CONTAINER:-$(read_port "$ROOT_DIR/Refugee-G2P-Bridge/.env" COMPOSE_PROJECT_NAME refugee-g2p-bridge)-postgres-1}"
PBMS_PG="${PBMS_PG_CONTAINER:-$(read_port "$ROOT_DIR/Refugee-PBMS/.env" COMPOSE_PROJECT_NAME refugee-pbms)-postgres-1}"
SPAR_PG="${SPAR_PG_CONTAINER:-$(read_port "$ROOT_DIR/Refugee-SPAR/.env" COMPOSE_PROJECT_NAME refugee-spar)-postgres-1}"

BRIDGE_DB_USER="$(read_port "$ROOT_DIR/Refugee-G2P-Bridge/.env" BRIDGE_DB_USER bridgeuser)"
BRIDGE_DB_NAME="$(read_port "$ROOT_DIR/Refugee-G2P-Bridge/.env" BRIDGE_DB_NAME g2pbridgedb)"
PBMS_DB_USER="$(read_port "$ROOT_DIR/Refugee-PBMS/.env" PBMS_DB_USER pbmsuser)"
PBMS_DB_NAME="$(read_port "$ROOT_DIR/Refugee-PBMS/.env" PBMS_ODOO_DB pbmsdb)"
SPAR_DB_USER="$(read_port "$ROOT_DIR/Refugee-SPAR/.env" SPAR_DB_USER sparuser)"
SPAR_DB_NAME="$(read_port "$ROOT_DIR/Refugee-SPAR/.env" SPAR_DB_NAME spardb)"

if docker inspect "$BRIDGE_PG" >/dev/null 2>&1; then
  tbl="$(docker exec "$BRIDGE_PG" psql -U "$BRIDGE_DB_USER" -d "$BRIDGE_DB_NAME" -Atc \
    "SELECT to_regclass('public.delivery_confirmations') IS NOT NULL;" 2>/dev/null || echo err)"
  if [[ "$tbl" == "t" ]]; then
    rec PASS "db:delivery_confirmations" "table present in $BRIDGE_DB_NAME"
  else
    rec FAIL "db:delivery_confirmations" "table missing in $BRIDGE_DB_NAME" "Restart bridge-partner-api or run bash $ROOT_DIR/Refugee-G2P-Bridge/scripts/create-delivery-confirmations-table.sh"
  fi
else
  rec FAIL "container:$BRIDGE_PG" "not running" "cd $ROOT_DIR/Refugee-G2P-Bridge && bash scripts/up.sh"
fi

if docker inspect "$PBMS_PG" >/dev/null 2>&1; then
  prog_cnt="$(docker exec "$PBMS_PG" psql -U "$PBMS_DB_USER" -d "$PBMS_DB_NAME" -Atc \
    "SELECT COUNT(*) FROM g2p_program_definition;" 2>/dev/null || echo 0)"
  if [[ "${prog_cnt:-0}" -ge 2 ]]; then
    rec PASS "db:pbms-programmes" "${prog_cnt} programme(s) seeded"
  else
    rec FAIL "db:pbms-programmes" "only ${prog_cnt:-0} programme(s) found" "cd $ROOT_DIR/Refugee-PBMS && bash scripts/seed-programs.sh"
  fi

  bank_cfg_cnt="$(docker exec "$PBMS_PG" psql -U "$PBMS_DB_USER" -d "$PBMS_DB_NAME" -Atc \
    "SELECT COUNT(*) FROM g2p_warehouse_program_benefit_codes wpb
     JOIN g2p_warehouse w ON w.id = wpb.warehouse_id
     JOIN g2p_program_definition p ON p.id = wpb.program_id
     WHERE w.is_sponsor_bank = true
       AND p.program_mnemonic ILIKE '%Individual Cash%'
       AND COALESCE(TRIM(wpb.additional_info), '') <> '';" 2>/dev/null || echo 0)"
  if [[ "${bank_cfg_cnt:-0}" -ge 1 ]]; then
    rec PASS "db:cash-sponsor-bank" "configured (${bank_cfg_cnt} sponsor bank link(s))"
  else
    rec FAIL "db:cash-sponsor-bank" "not configured for cash programme" "cd $ROOT_DIR/Refugee-PBMS && bash scripts/fix-cash-bank-config.sh"
  fi
else
  rec FAIL "container:$PBMS_PG" "not running" "cd $ROOT_DIR/Refugee-PBMS && bash scripts/up.sh"
fi

if docker inspect "$SPAR_PG" >/dev/null 2>&1; then
  spar_cnt="$(docker exec "$SPAR_PG" psql -U "$SPAR_DB_USER" -d "$SPAR_DB_NAME" -Atc \
    "SELECT COUNT(*) FROM id_fa_mappings WHERE active = true;" 2>/dev/null || echo 0)"
  if [[ "${spar_cnt:-0}" -ge 1 ]]; then
    rec PASS "db:spar-demo-accounts" "${spar_cnt} account mapping(s) present"
  else
    rec FAIL "db:spar-demo-accounts" "0 account mappings in SPAR" "cd $ROOT_DIR/Refugee-SPAR && bash scripts/seed-demo.sh"
  fi
else
  rec FAIL "container:$SPAR_PG" "not running" "cd $ROOT_DIR/Refugee-SPAR && bash scripts/up.sh"
fi

echo ""
echo "Summary: PASS=$PASS_COUNT WARN=$WARN_COUNT FAIL=$FAIL_COUNT"
if [[ "$FAIL_COUNT" -gt 0 ]]; then
  exit 1
fi
