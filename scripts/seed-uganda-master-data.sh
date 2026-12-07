#!/usr/bin/env bash
set -euo pipefail

if [[ "${1:-}" == "--help" || "${1:-}" == "-h" ]]; then
  cat <<'EOF'
Usage: ./scripts/seed-uganda-master-data.sh

Idempotently seeds Uganda demo Master Data in PBMS via Odoo JSON-RPC:
  - Administrative Areas (Large): Central, Eastern, Northern, Western
  - Administrative Areas (Small): 10 camp areas + Kampala linked to regions
  - Warehouses: 6 Uganda distribution/central warehouses
  - Agencies: 4 Uganda demo agencies
  - Sponsor Banks: 3 Uganda demo sponsor banks
EOF
  exit 0
fi

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

if [[ ! -f .env ]]; then
  echo "ERROR: .env not found. Run ./scripts/init-env.sh first." >&2
  exit 1
fi

python3 - <<'PY'
import json
import urllib.request

env = {}
with open(".env") as f:
    for line in f:
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            env[k] = v

url = f"http://localhost:{env.get('PBMS_ODOO_PORT', '8369')}/jsonrpc"
db = env.get("PBMS_ODOO_DB", "pbmsdb")
pw = env["PBMS_ODOO_ADMIN_PASSWORD"]
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def rpc(service, method, args):
    req = urllib.request.Request(
        url,
        data=json.dumps(
            {
                "jsonrpc": "2.0",
                "method": "call",
                "params": {"service": service, "method": method, "args": args},
                "id": 1,
            }
        ).encode(),
        headers={"Content-Type": "application/json"},
    )
    with opener.open(req, timeout=15) as resp:
        payload = json.loads(resp.read().decode())
    if "error" in payload:
        raise RuntimeError(payload["error"])
    return payload["result"]


uid = rpc("common", "authenticate", [db, "admin", pw, {}])
if not isinstance(uid, int) or uid <= 0:
    raise RuntimeError("Failed to authenticate as Odoo admin")


def kw(model, method, args):
    return rpc("object", "execute_kw", [db, uid, pw, model, method, args])


counts = {"created": 0, "updated": 0, "skipped": 0}


def upsert(model, domain, vals, compare_fields):
    rows = kw(model, "search_read", [domain, compare_fields + ["id"]])
    if not rows:
        rec_id = kw(model, "create", [vals])
        counts["created"] += 1
        return rec_id, "created"
    cur = rows[0]
    rid = cur["id"]
    changed = False
    for k in compare_fields:
        v_cur = cur.get(k)
        v_new = vals.get(k)
        if isinstance(v_cur, list) and len(v_cur) == 2 and isinstance(v_cur[0], int) and isinstance(v_new, int):
            v_cur = v_cur[0]
        if isinstance(v_new, list) and len(v_new) == 1 and isinstance(v_new[0], tuple) and v_new[0][0] == 6:
            if sorted(v_cur or []) != sorted(v_new[0][2]):
                changed = True
                break
        elif v_cur != v_new:
            changed = True
            break
    if not changed:
        counts["skipped"] += 1
        return rid, "skipped"
    kw(model, "write", [[rid], vals])
    counts["updated"] += 1
    return rid, "updated"


# 1. Administrative Areas (Large)
large_specs = [
    ("Central", "Central Region"),
    ("Eastern", "Eastern Region"),
    ("Northern", "Northern Region"),
    ("Western", "Western Region"),
]
large_ids = {}
for mnemonic, desc in large_specs:
    rid, status = upsert(
        "g2p.administrative.area.large",
        [("area_mnemonic", "=", mnemonic)],
        {"area_mnemonic": mnemonic, "area_description": desc},
        ["area_mnemonic", "area_description"],
    )
    large_ids[mnemonic] = rid
    print(f"[seed-uganda-master] Large area '{mnemonic}' id={rid} ({status})")

# 2. Administrative Areas (Small)
small_specs = [
    ("NAKIVALE", "Nakivale (Isingiro District)", "Western"),
    ("KYAKA_II", "Kyaka II (Kyegegwa District)", "Western"),
    ("RWAMWANJA", "Rwamwanja (Kamwenge District)", "Western"),
    ("KYANGWALI", "Kyangwali (Kikuube District)", "Western"),
    ("BIDI_BIDI", "Bidi Bidi (Yumbe District)", "Northern"),
    ("RHINO_CAMP", "Rhino Camp (Madi-Okollo District)", "Northern"),
    ("IMVEPI", "Imvepi (Terego District)", "Northern"),
    ("PALABEK", "Palabek (Lamwo District)", "Northern"),
    ("ADJUMANI", "Adjumani (Adjumani District)", "Northern"),
    ("KIRYANDONGO", "Kiryandongo (Kiryandongo District)", "Western"),
    ("KAMPALA", "Kampala (Urban Refugee Area)", "Central"),
]
small_ids = {}
for mnemonic, desc, region in small_specs:
    rid, status = upsert(
        "g2p.administrative.area.small",
        [("area_mnemonic", "=", mnemonic)],
        {
            "area_mnemonic": mnemonic,
            "area_description": desc,
            "administrative_area_large_id": large_ids[region],
        },
        ["area_mnemonic", "area_description", "administrative_area_large_id"],
    )
    small_ids[mnemonic] = rid
    print(f"[seed-uganda-master] Small area '{mnemonic}' id={rid} ({status})")

# 3. Warehouses
warehouse_specs = [
    ("Nakivale Distribution Warehouse", "WH_NAKIVALE_001", ["Western"], "nakivale-wh@demo.refugee.local", "+256700000101"),
    ("Bidibidi Distribution Warehouse", "WH_BIDIBIDI_001", ["Northern"], "bidibidi-wh@demo.refugee.local", "+256700000102"),
    ("Rhino Camp Distribution Warehouse", "WH_RHINO_001", ["Northern"], "rhino-wh@demo.refugee.local", "+256700000103"),
    ("Adjumani Distribution Warehouse", "WH_ADJUMANI_001", ["Northern"], "adjumani-wh@demo.refugee.local", "+256700000104"),
    ("Kiryandongo Distribution Warehouse", "WH_KIRYANDONGO_001", ["Western"], "kiryandongo-wh@demo.refugee.local", "+256700000105"),
    ("Kampala Central Warehouse", "WH_KAMPALA_001", ["Central", "Eastern"], "kampala-wh@demo.refugee.local", "+256700000106"),
]
warehouse_ids = {}
for name, code, regions, email, mobile in warehouse_specs:
    rid, status = upsert(
        "g2p.warehouse",
        ["|", ("warehouse_mnemonic", "=", code), ("name", "=", name)],
        {
            "name": name,
            "warehouse_mnemonic": code,
            "is_sponsor_bank": False,
            "admin_name": "Demo Warehouse Admin",
            "admin_email": email,
            "admin_mobile": mobile,
            "administrative_area_large_ids": [(6, 0, [large_ids[r] for r in regions])],
        },
        ["name", "warehouse_mnemonic", "is_sponsor_bank", "admin_name", "admin_email", "admin_mobile", "administrative_area_large_ids"],
    )
    warehouse_ids[code] = rid
    print(f"[seed-uganda-master] Warehouse '{name}' ({code}) id={rid} ({status})")

# 4. Agencies (ensure all 11 small areas are covered by at least one agency)
agency_specs = [
    ("Office of the Prime Minister - Refugee Desk (Demo)", "AG_OPM_UG_001", ["NAKIVALE", "BIDI_BIDI", "RHINO_CAMP", "IMVEPI", "PALABEK", "ADJUMANI"], "opm-refugee@demo.refugee.local", "+256700000201"),
    ("UNHCR Uganda (Demo)", "AG_UNHCR_UG_001", ["KYAKA_II", "BIDI_BIDI", "RHINO_CAMP", "ADJUMANI", "KAMPALA"], "unhcr-ug@demo.refugee.local", "+256700000202"),
    ("WFP Uganda (Demo)", "AG_WFP_UG_001", ["BIDI_BIDI", "NAKIVALE", "RWAMWANJA", "KYANGWALI", "KIRYANDONGO"], "wfp-ug@demo.refugee.local", "+256700000203"),
    ("Uganda Red Cross Society (Demo)", "AG_URCS_UG_001", ["RHINO_CAMP", "RWAMWANJA", "KYANGWALI", "KIRYANDONGO", "KAMPALA"], "urcs-ug@demo.refugee.local", "+256700000204"),
]
agency_ids = {}
for name, code, area_codes, email, mobile in agency_specs:
    rid, status = upsert(
        "g2p.agency",
        ["|", ("agency_mnemonic", "=", code), ("name", "=", name)],
        {
            "name": name,
            "agency_mnemonic": code,
            "admin_name": "Demo Agency Admin",
            "admin_email": email,
            "admin_mobile": mobile,
            "administrative_area_small_ids": [(6, 0, [small_ids[a] for a in area_codes])],
        },
        ["name", "agency_mnemonic", "admin_name", "admin_email", "admin_mobile", "administrative_area_small_ids"],
    )
    agency_ids[code] = rid
    print(f"[seed-uganda-master] Agency '{name}' ({code}) id={rid} ({status})")

# 4b. Additive program/benefit-code links for RWCNSP (program_id=7, MATERNAL_KIT benefit_code_id=5)
rwcnsp_prog = kw("g2p.program.definition", "search_read", [[("program_mnemonic", "ilike", "RWCNSP")], ["id"]])
maternal_bc = kw("g2p.benefit.codes", "search_read", [[("benefit_mnemonic", "=", "MATERNAL_KIT")], ["id"]])
if rwcnsp_prog and maternal_bc:
    p_id = rwcnsp_prog[0]["id"]
    bc_id = maternal_bc[0]["id"]
    for wh_code in ("WH_NAKIVALE_001", "WH_BIDIBIDI_001", "WH_KAMPALA_001"):
        wh_id = warehouse_ids[wh_code]
        existing = kw("g2p.warehouse.program.benefit.codes", "search", [[("program_id", "=", p_id), ("benefit_code_id", "=", bc_id), ("warehouse_id", "=", wh_id)]])
        if existing:
            counts["skipped"] += 1
        else:
            kw("g2p.warehouse.program.benefit.codes", "create", [{"program_id": p_id, "benefit_code_id": bc_id, "warehouse_id": wh_id}])
            counts["created"] += 1
            print(f"[seed-uganda-master] Linked warehouse {wh_code} to program={p_id}, benefit_code={bc_id}")
    for ag_code in ("AG_OPM_UG_001", "AG_UNHCR_UG_001", "AG_WFP_UG_001", "AG_URCS_UG_001"):
        ag_id = agency_ids[ag_code]
        existing = kw("g2p.agency.program.benefit.codes", "search", [[("program_id", "=", p_id), ("benefit_code_id", "=", bc_id), ("agency_id", "=", ag_id)]])
        if existing:
            counts["skipped"] += 1
        else:
            kw("g2p.agency.program.benefit.codes", "create", [{"program_id": p_id, "benefit_code_id": bc_id, "agency_id": ag_id}])
            counts["created"] += 1
            print(f"[seed-uganda-master] Linked agency {ag_code} to program={p_id}, benefit_code={bc_id}")

# 5. Sponsor Banks
bank_specs = [
    ("Stanbic Bank Uganda (Demo)", "BANK_STANBIC_UG", "stanbic-ug@demo.refugee.local", "+256700000301"),
    ("Centenary Bank (Demo)", "BANK_CENTENARY_UG", "centenary-ug@demo.refugee.local", "+256700000302"),
    ("DFCU Bank (Demo)", "BANK_DFCU_UG", "dfcu-ug@demo.refugee.local", "+256700000303"),
]
bank_ids = {}
for name, code, email, mobile in bank_specs:
    rid, status = upsert(
        "g2p.warehouse",
        ["|", ("warehouse_mnemonic", "=", code), ("name", "=", name)],
        {
            "name": name,
            "warehouse_mnemonic": code,
            "is_sponsor_bank": True,
            "admin_name": "Demo Bank Liaison",
            "admin_email": email,
            "admin_mobile": mobile,
            "administrative_area_large_ids": [(6, 0, [large_ids["Central"]])],
        },
        ["name", "warehouse_mnemonic", "is_sponsor_bank", "admin_name", "admin_email", "admin_mobile", "administrative_area_large_ids"],
    )
    bank_ids[code] = rid
    print(f"[seed-uganda-master] Sponsor Bank '{name}' ({code}) id={rid} ({status})")

# 5b. Ensure cash programme sponsor bank links carry valid additional_info for Bridge
cash_prog = kw("g2p.program.definition", "search_read", [[("program_mnemonic", "ilike", "Individual Cash")], ["id"]])
cash_bc = kw("g2p.benefit.codes", "search_read", [[("benefit_mnemonic", "=", "INDIVIDUAL_CASH")], ["id"]])
if cash_prog and cash_bc:
    cp_id = cash_prog[0]["id"]
    cbc_id = cash_bc[0]["id"]
    default_info = "#ACCOUNT#1000000001#BRANCH#MAIN#TYPE#CHECKING"
    for b_code, b_id in bank_ids.items():
        existing = kw(
            "g2p.warehouse.program.benefit.codes",
            "search_read",
            [[("program_id", "=", cp_id), ("benefit_code_id", "=", cbc_id), ("warehouse_id", "=", b_id)], ["id", "additional_info"]],
        )
        if not existing:
            kw("g2p.warehouse.program.benefit.codes", "create", [{"program_id": cp_id, "benefit_code_id": cbc_id, "warehouse_id": b_id, "additional_info": default_info}])
            counts["created"] += 1
        elif not (existing[0].get("additional_info") or "").strip():
            kw("g2p.warehouse.program.benefit.codes", "write", [[existing[0]["id"]], {"additional_info": default_info}])
            counts["updated"] += 1
        else:
            counts["skipped"] += 1

print(
    f"[seed-uganda-master] Summary: created={counts['created']}, "
    f"updated={counts['updated']}, skipped={counts['skipped']}"
)
PY
