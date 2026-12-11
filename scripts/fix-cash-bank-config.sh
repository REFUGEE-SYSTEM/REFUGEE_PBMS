#!/usr/bin/env bash
set -euo pipefail

# Fix blocked cash flow: populate missing additional_info on PBMS
# g2p.warehouse.program.benefit.codes (program_id=8, benefit_code_id=6)
# via Odoo XML-RPC, and reset stuck CHECK_IN_PROGRESS envelope 691afb91 in g2pbridgedb.
#
# Usage: bash scripts/fix-cash-bank-config.sh [--dry-run]

DRY_RUN=0
if [ "${1:-}" = "--dry-run" ]; then
  DRY_RUN=1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
ENV_FILE="$REPO_DIR/.env"

if [ ! -f "$ENV_FILE" ]; then
  echo "ERROR: $ENV_FILE not found." >&2
  exit 1
fi

read_env() {
  local key="$1"
  grep -E "^${key}=" "$ENV_FILE" | tail -n 1 | cut -d= -f2- | sed 's/^["'\'']//;s/["'\'']$//'
}

ODOO_URL="${PBMS_ODOO_URL:-http://127.0.0.1:$(read_env PBMS_ODOO_PORT)}"
[ "$ODOO_URL" = "http://127.0.0.1:" ] && ODOO_URL="http://127.0.0.1:8369"
ODOO_DB="${PBMS_ODOO_DB:-$(read_env PBMS_ODOO_DB)}"
[ -z "$ODOO_DB" ] && ODOO_DB="pbmsdb"
ODOO_USER="${PBMS_ODOO_ADMIN_USER:-admin}"
ODOO_PASS="${PBMS_ODOO_ADMIN_PASSWORD:-$(read_env PBMS_ODOO_ADMIN_PASSWORD)}"
BRIDGE_PG_CONTAINER="${BRIDGE_PG_CONTAINER:-refugee-g2p-bridge-postgres-1}"

if [ -z "$ODOO_PASS" ]; then
  echo "ERROR: PBMS_ODOO_ADMIN_PASSWORD is empty in .env." >&2
  exit 1
fi

export ODOO_URL ODOO_DB ODOO_USER ODOO_PASS DRY_RUN

python3 - << 'PY'
import os, re, urllib.request, xmlrpc.client

class NoProxyTransport(xmlrpc.client.Transport):
    def make_connection(self, host):
        return super().make_connection(host)

# Ensure localhost bypasses any http_proxy
os.environ.pop("http_proxy", None)
os.environ.pop("https_proxy", None)
os.environ.pop("HTTP_PROXY", None)
os.environ.pop("HTTPS_PROXY", None)

url = os.environ["ODOO_URL"].rstrip("/")
db = os.environ["ODOO_DB"]
user = os.environ["ODOO_USER"]
pw = os.environ["ODOO_PASS"]
dry_run = os.environ["DRY_RUN"] == "1"

TARGET_INFO = "#ACCOUNT#1000000001#BRANCH#MAIN#TYPE#CHECKING"
PROG_MNEMONIC = os.environ.get("PROGRAM_MNEMONIC", "Refugee Individual Cash Assistance Program")
BENEFIT_MNEMONIC = os.environ.get("BENEFIT_MNEMONIC", "INDIVIDUAL_CASH")

def extract(tag, data):
    if not data or f"#{tag}#" not in data:
        return None
    m = re.search(rf"#{tag}#([^#]*)", data)
    return m.group(1) if m else None

def is_valid_info(data):
    return bool(extract("ACCOUNT", data) and extract("BRANCH", data) and extract("TYPE", data))

common = xmlrpc.client.ServerProxy(f"{url}/xmlrpc/2/common")
uid = common.authenticate(db, user, pw, {})
if not uid:
    raise SystemExit("ERROR: Odoo XML-RPC authentication failed")
models = xmlrpc.client.ServerProxy(f"{url}/xmlrpc/2/object")

progs = models.execute_kw(
    db, uid, pw,
    "g2p.program.definition",
    "search_read",
    [[("program_mnemonic", "ilike", PROG_MNEMONIC)], ["id", "program_mnemonic"]],
    {"limit": 1},
)
if not progs:
    raise SystemExit(f"ERROR: Programme matching '{PROG_MNEMONIC}' not found")
prog_id = progs[0]["id"]

bcs = models.execute_kw(
    db, uid, pw,
    "g2p.benefit.codes",
    "search_read",
    [[("benefit_mnemonic", "=", BENEFIT_MNEMONIC)], ["id", "benefit_mnemonic"]],
    {"limit": 1},
)
if not bcs:
    raise SystemExit(f"ERROR: Benefit code '{BENEFIT_MNEMONIC}' not found")
bc_id = bcs[0]["id"]

rows = models.execute_kw(
    db, uid, pw,
    "g2p.warehouse.program.benefit.codes",
    "search_read",
    [[("program_id", "=", prog_id), ("benefit_code_id", "=", bc_id)], ["id", "warehouse_id", "warehouse_mnemonic", "additional_info"]],
)

counts = {"created": 0, "updated": 0, "skipped": 0, "dry_run": 0}
if not rows:
    banks = models.execute_kw(
        db, uid, pw,
        "g2p.warehouse",
        "search_read",
        [[("is_sponsor_bank", "=", True)], ["id", "warehouse_mnemonic"]],
    )
    for b in banks:
        if dry_run:
            print(f"[fix-cash-bank] Sponsor bank {b.get('warehouse_mnemonic')}: WOULD create link with additional_info")
            counts["dry_run"] += 1
        else:
            new_id = models.execute_kw(
                db, uid, pw,
                "g2p.warehouse.program.benefit.codes",
                "create",
                [{"program_id": prog_id, "benefit_code_id": bc_id, "warehouse_id": b["id"], "additional_info": TARGET_INFO}],
            )
            print(f"[fix-cash-bank] Created link id={new_id} ({b.get('warehouse_mnemonic')}) with additional_info")
            counts["created"] += 1

for r in rows:
    rid = r["id"]
    cur = r.get("additional_info") or ""
    if cur.strip() and is_valid_info(cur):
        print(f"[fix-cash-bank] Row id={rid} ({r.get('warehouse_mnemonic')}): skipped (already valid)")
        counts["skipped"] += 1
        continue
    if dry_run:
        print(f"[fix-cash-bank] Row id={rid} ({r.get('warehouse_mnemonic')}): WOULD update additional_info")
        counts["dry_run"] += 1
    else:
        models.execute_kw(
            db, uid, pw,
            "g2p.warehouse.program.benefit.codes",
            "write",
            [[rid], {"additional_info": TARGET_INFO}],
        )
        print(f"[fix-cash-bank] Row id={rid} ({r.get('warehouse_mnemonic')}): updated additional_info")
        counts["updated"] += 1

print(f"[fix-cash-bank] PBMS summary: created={counts['created']}, updated={counts['updated']}, skipped={counts['skipped']}, dry_run={counts['dry_run']}")
PY

echo "[fix-cash-bank] Checking Bridge stuck envelope 691afb91..."
if [ "$DRY_RUN" -eq 1 ]; then
  docker exec "$BRIDGE_PG_CONTAINER" sh -c 'psql -U "${POSTGRES_USER:-postgres}" -d g2pbridgedb -c "
    SELECT left(disbursement_envelope_id, 8) AS env, funds_available_with_bank AS current_status, funds_available_attempts AS attempts
    FROM envelope_batch_status_for_cash
    WHERE disbursement_envelope_id LIKE '\''691afb91%'\'' AND funds_available_with_bank = '\''CHECK_IN_PROGRESS'\'' AND funds_available_attempts = 0;
  "'
else
  docker exec "$BRIDGE_PG_CONTAINER" sh -c 'psql -v ON_ERROR_STOP=1 -U "${POSTGRES_USER:-postgres}" -d g2pbridgedb -c "
    BEGIN;
    UPDATE envelope_batch_status_for_cash
       SET funds_available_with_bank = '\''PENDING_CHECK'\''
     WHERE disbursement_envelope_id LIKE '\''691afb91%'\''
       AND funds_available_with_bank = '\''CHECK_IN_PROGRESS'\''
       AND funds_available_attempts = 0
    RETURNING left(disbursement_envelope_id, 8) AS env, '\''CHECK_IN_PROGRESS'\'' AS old_status, funds_available_with_bank AS new_status;
    COMMIT;
  "'
fi
