#!/usr/bin/env bash
set -euo pipefail

# One-command idempotent setup across all 6 Refugee-Project repos.
# Safe to run twice. Prints no secrets.
# Usage: bash scripts/bootstrap.sh [--root <project-parent-dir>]

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PBMS_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
ROOT_DIR="$(cd "$PBMS_DIR/.." && pwd)"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --root) ROOT_DIR="$2"; shift 2 ;;
    -h|--help)
      echo "Usage: bash scripts/bootstrap.sh [--root <project-parent-dir>]"
      exit 0
      ;;
    *) echo "Unknown option: $1" >&2; exit 2 ;;
  esac
done

run_step() {
  local label="$1" fix="$2"
  shift 2
  echo "[bootstrap] >>> $label"
  if "$@"; then
    echo "PASS | $label"
  else
    echo "FAIL | $label" >&2
    echo "     | Fix: $fix" >&2
    exit 1
  fi
}

# 1. Env files
for r in Refugee-Registry Refugee-SPAR Refugee-G2P-Bridge Refugee-PBMS Refugee-Dashboard; do
  if [[ -f "$ROOT_DIR/$r/scripts/init-env.sh" ]]; then
    run_step "init-env ($r)" "cd $ROOT_DIR/$r && bash scripts/init-env.sh" \
      bash -c "cd '$ROOT_DIR/$r' && bash scripts/init-env.sh"
  fi
done

# Sync cross-repo local credentials silently (never print secrets)
python3 - "$ROOT_DIR" <<'PY'
import os, sys

root = sys.argv[1]
reg_env = os.path.join(root, "Refugee-Registry", ".env")
pbms_env = os.path.join(root, "Refugee-PBMS", ".env")
if os.path.isfile(reg_env) and os.path.isfile(pbms_env):
    kc_pw = None
    with open(reg_env, encoding="utf-8") as f:
        for line in f:
            if line.startswith("REFUGEE_KEYCLOAK_ADMIN_PASSWORD="):
                kc_pw = line.split("=", 1)[1].strip()
    if kc_pw and kc_pw != "CHANGE_ME":
        with open(pbms_env, encoding="utf-8") as f:
            lines = f.readlines()
        out = []
        found = False
        for line in lines:
            if line.startswith("PBMS_KEYCLOAK_ADMIN_PASSWORD="):
                out.append(f"PBMS_KEYCLOAK_ADMIN_PASSWORD={kc_pw}\n")
                found = True
            else:
                out.append(line)
        if not found:
            out.append(f"PBMS_KEYCLOAK_ADMIN_PASSWORD={kc_pw}\n")
        with open(pbms_env, "w", encoding="utf-8") as f:
            f.writelines(out)
PY

# 2. Bring up stacks in dependency order
for r in Refugee-Registry Refugee-SPAR Refugee-G2P-Bridge Refugee-PBMS Refugee-Dashboard; do
  run_step "up ($r)" "cd $ROOT_DIR/$r && bash scripts/up.sh" \
    bash -c "cd '$ROOT_DIR/$r' && bash scripts/up.sh"
done

# 3. Seed Bridge treasury account & delivery summary view
run_step "bridge:seed-demo" "cd $ROOT_DIR/Refugee-G2P-Bridge && bash scripts/seed-demo.sh" \
  bash -c "cd '$ROOT_DIR/Refugee-G2P-Bridge' && bash scripts/seed-demo.sh"

if [[ -f "$ROOT_DIR/Refugee-G2P-Bridge/scripts/create-delivery-confirmations-summary-view.sh" ]]; then
  run_step "bridge:delivery-summary-view" "cd $ROOT_DIR/Refugee-G2P-Bridge && bash scripts/create-delivery-confirmations-summary-view.sh" \
    bash -c "cd '$ROOT_DIR/Refugee-G2P-Bridge' && bash scripts/create-delivery-confirmations-summary-view.sh"
fi

# 4. Grant PBMS read-only access on Registry (needed by PBMS and SPAR seeding)
if [[ -f "$ROOT_DIR/Refugee-PBMS/scripts/grant-registry-readonly.sh" ]]; then
  REG_PROJ="$(grep -E '^COMPOSE_PROJECT_NAME=' "$ROOT_DIR/Refugee-Registry/.env" | tail -n 1 | cut -d= -f2- | tr -d '"' | tr -d "'" || true)"
  REG_PROJ="${REG_PROJ:-refugee-registry}"
  run_step "pbms:grant-registry-readonly.sh" "cd $ROOT_DIR/Refugee-PBMS && bash scripts/grant-registry-readonly.sh $REG_PROJ" \
    bash -c "cd '$ROOT_DIR/Refugee-PBMS' && bash scripts/grant-registry-readonly.sh '$REG_PROJ'"
fi

# 5. Seed SPAR demo accounts using Registry read-only connection for this stack
run_step "spar:seed-demo" "cd $ROOT_DIR/Refugee-SPAR && bash scripts/seed-demo.sh" \
  bash -c '
    set -euo pipefail
    ROOT_DIR="$1"
    read_kv() {
      python3 - "$1" "$2" <<'PY' 2>/dev/null || true
import sys
p, k = sys.argv[1], sys.argv[2]
val = ""
with open(p, encoding="utf-8") as f:
    for l in f:
        if l.startswith(k + "="):
            val = l.split("=", 1)[1].strip().strip("\x27\"")
print(val)
PY
    }
    SR_USER="$(read_kv "$ROOT_DIR/Refugee-PBMS/.env" PBMS_SR_DB_USER)"
    SR_USER="${SR_USER:-pbms_reader}"
    SR_PASS="$(read_kv "$ROOT_DIR/Refugee-PBMS/.env" PBMS_SR_DB_PASSWORD)"
    SR_DB="$(read_kv "$ROOT_DIR/Refugee-PBMS/.env" PBMS_SR_DB_NAME)"
    SR_DB="${SR_DB:-refugee_registry_db}"
    REG_PORT="$(read_kv "$ROOT_DIR/Refugee-Registry/.env" REFUGEE_POSTGRES_PORT)"
    REG_PORT="${REG_PORT:-5535}"
    cd "$ROOT_DIR/Refugee-SPAR"
    if [[ -n "$SR_PASS" ]]; then
      REGISTRY_RO_DSN="postgresql://${SR_USER}:${SR_PASS}@host.docker.internal:${REG_PORT}/${SR_DB}" bash scripts/seed-demo.sh
    else
      bash scripts/seed-demo.sh
    fi
  ' _ "$ROOT_DIR"

# 6. Seed PBMS programmes + Uganda master data + sponsor bank configuration
run_step "pbms:seed-programs" "cd $ROOT_DIR/Refugee-PBMS && bash scripts/seed-programs.sh" \
  bash -c "cd '$ROOT_DIR/Refugee-PBMS' && bash scripts/seed-programs.sh"

# 7. Remaining read-only cross-DB grants (Bridge -> PBMS/Registry, Dashboard -> all)
if [[ -f "$ROOT_DIR/Refugee-G2P-Bridge/scripts/grant-bridge-readonly.sh" ]]; then
  run_step "bridge:grant-bridge-readonly.sh" "cd $ROOT_DIR/Refugee-G2P-Bridge && bash scripts/grant-bridge-readonly.sh" \
    bash -c "cd '$ROOT_DIR/Refugee-G2P-Bridge' && bash scripts/grant-bridge-readonly.sh"
fi

for gs in grant-dashboard-readonly.sh grant-beneficiaries-readonly.sh grant-dashboard-deliveries.sh; do
  if [[ -f "$ROOT_DIR/Refugee-Dashboard/scripts/$gs" ]]; then
    if [[ "$gs" == "grant-beneficiaries-readonly.sh" ]]; then
      echo "[bootstrap] >>> dashboard:$gs"
      if bash -c "cd '$ROOT_DIR/Refugee-Dashboard' && bash scripts/$gs"; then
        echo "PASS | dashboard:$gs"
      else
        echo "WARN | dashboard:$gs (ref_settlement_location not present yet; continuing)"
      fi
    else
      run_step "dashboard:$gs" "cd $ROOT_DIR/Refugee-Dashboard && bash scripts/$gs" \
        bash -c "cd '$ROOT_DIR/Refugee-Dashboard' && bash scripts/$gs"
    fi
  fi
done

# 7. Final environment diagnose
run_step "diagnose-environment" "bash $PBMS_DIR/scripts/diagnose-environment.sh --root $ROOT_DIR" \
  bash "$PBMS_DIR/scripts/diagnose-environment.sh" --root "$ROOT_DIR"

echo "[bootstrap] All steps completed cleanly."
