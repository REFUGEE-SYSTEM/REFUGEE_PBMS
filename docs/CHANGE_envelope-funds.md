# Phase 0 Analysis: Disbursement Envelope Summary — Entitlement and Funds

## 1. Report Location & Data Flow
- **Core Module**: `/opt/odoo/extraaddons/pbms-core/g2p_pbms/` (inside `openg2p/openg2p-pbms-core` image).
- **Addon Extension Path in Repo**: `./odoo-addons` is bind-mounted read-only into `pbms-odoo` at `/opt/odoo/extraaddons/refugee-addons:ro` (`docker-compose.yml`). Extending via `odoo-addons/g2p_registry_type_refugee` (which already depends on `g2p_pbms`) requires **no** changes to the core image, Bridge, or SPAR.
- **QWeb Template & Report Action**: `views/g2p_bridge/disbursement_envelope_summary_report.xml`
  - Action: `g2p_pbms.action_generate_disbursement_envelope_summary` (`ir.actions.report`, `report_type="qweb-html"`, `report_name="g2p_pbms.print_disbursement_envelope_summary"`).
  - Form View: `views/g2p_bridge/envelope_summary_view.xml`.
- **Model & Populator**:
  - Wizard model: `g2p.disbursement.envelope.summary.wizard` (`models/g2p_bridge/disbursement_envelope_summary.py`).
  - Populated by `G2PAPIDisbursementEnvelopeLine.action_view_disbursement_envelope()` (`models/beneficiary_list/bgtask_summary_wizard.py:996–1140`), which calls Bridge `POST {g2p_bridge_api_url}/get_disbursement_envelope_status`.
  - Existing fields populated from Bridge:
    - Details: `disbursement_envelope_id`, `benefit_code_id`, `benefit_code_mnemonic`, `benefit_type`, `measurement_unit`
    - Counts & Totals: `number_of_beneficiaries_declared`, `number_of_beneficiaries_received`, `number_of_disbursements_declared`, `number_of_disbursements_received`, `total_disbursement_quantity_declared`, `total_disbursement_quantity_received`
    - Funds: `funds_available_with_bank`, `funds_available_latest_timestamp`, `funds_available_latest_error_code`, `funds_available_attempts`, `funds_blocked_with_bank`, `funds_blocked_latest_timestamp`, `funds_blocked_latest_error_code`, `funds_blocked_attempts`, `funds_blocked_reference_number`
    - Statuses: `number_of_disbursements_shipped`, `number_of_disbursements_reconciled`, `number_of_disbursements_reversed`
    - In-kind/physical: `no_of_warehouses_*`, `no_of_agencies_*`, `no_of_beneficiaries_notified`, `no_of_pods_received`, `disbursement_envelope_summary_geo_ids`

## 2. Definitions & Live Data Verification (`8c18012a-...` & `fd24a569-...`)

### A. People Entitled (`entitlement > 0`)
- **Why it differs from `number_of_beneficiaries_declared` (`13`)**: Both envelopes contain `13` total disbursement rows, of which `3` have `entitlement = 0` and only **`10`** have `entitlement > 0`.
- **Authoritative Source**:
  - In `bgtaskdb`: `disbursement_batch.disbursements` (JSON array of `{"beneficiary_id", "disbursement_id", "entitlement"}`). Already loaded into `self.wizard_id.disbursement_batch_ids` on `g2p.bgtask.summary.wizard` (no new cross-service call needed!).
  - In `g2pbridgedb`: `disbursements.disbursement_quantity > 0`.
- **Live Query & Result**:
  ```sql
  SELECT db.disbursement_envelope_id,
         COUNT(*) AS total_rows,
         SUM(CASE WHEN (elem->>'entitlement')::numeric > 0 THEN 1 ELSE 0 END) AS entitled_gt_zero,
         SUM((elem->>'entitlement')::numeric) AS total_entitlement
  FROM disbursement_batch db, json_array_elements(db.disbursements) AS elem
  GROUP BY db.disbursement_envelope_id;
  ```
  - `fd24a569-a7f1-4d72-acc4-42f50ceb8744`: `total_rows = 13`, `entitled_gt_zero = 10`, `total_entitlement = 500.0`
  - `8c18012a-a262-49f8-bb15-429d64772bf5`: `total_rows = 13`, `entitled_gt_zero = 10`, `total_entitlement = 500.0`

### B. Total Fund
- **Authoritative Source**: `message.total_disbursement_quantity_declared` from Bridge `get_disbursement_envelope_status` (matches `bgtaskdb.disbursement_envelope.total_disbursement_quantity` and `SUM(entitlement)` = `500` `UGX` for both envelopes).

### C. Blocked Fund
- **Bridge Schema**: `g2pbridgedb.envelope_batch_status_for_cash` (and `DisbursementEnvelopeStatusResponse`) stores only `funds_blocked_with_bank` (status enum: `FUNDS_BLOCK_SUCCESS`, `PENDING_CHECK`, etc.) and `funds_blocked_reference_number`; it has **no** `blocked_amount` column.
- **What Example Bank Actually Blocks (`examplebankdb.fund_blocks`)**:
  - `6654ebcc-acd4-480c-b426-fb44e287070d` (envelope `fd24a569-...`): `currency = 'UGX'`, `amount = 500`, `amount_released = 350`, `active = true`
  - `b09296ce-ab3b-4e81-bdf6-e8ee02b2ec28` (envelope `8c18012a-...`): `currency = 'UGX'`, `amount = 500`, `amount_released = 350`, `active = true`
- **Least-Invasive Derivation in Odoo (no Bridge/SPAR changes)**:
  - For cash envelopes (`benefit_type != 'COMMODITY'`): when `funds_blocked_with_bank == 'FUNDS_BLOCK_SUCCESS'`, blocked fund = `total_disbursement_quantity_declared` (with `measurement_unit` currency, e.g., `500 UGX`), and remaining/unblocked difference = `0 UGX` (computed as `total_fund - blocked_fund` when both are known).
  - When `funds_blocked_with_bank` is missing or not `FUNDS_BLOCK_SUCCESS` (e.g. `PENDING_CHECK`), display `"Not yet available"` (never a wrong zero).

## 3. In-Kind (`COMMODITY`) Envelopes
- **People entitled**: count of `entitlement > 0` from `disbursement_batch.disbursements` (or `"-"` if no batch lines).
- **Total fund**: `total_disbursement_quantity_declared` + `measurement_unit` (units, no currency).
- **Blocked fund**: `"N/A (in-kind)"`.

## 4. Programmes in `pbmsdb` (Drives Part B)
| `id` | `program_mnemonic` | `benefit_mnemonic` | `benefit_type` | `measurement_unit` | Enrollment Cycles | Disbursement Cycles | Latest List Registrants |
|---|---|---|---|---|---|---|---|
| 1 | `Emergency Cash Assistance` | `UGX_CASH` | `CASH_DIGITAL` | `UGX` | 2 | 1 | 20 |
| 2 | `Disability Program` | `Wheelchair` | `COMMODITY` | `1` | 4 | 1 | 14 |
| 3 | `Refugee Cash Program` | `UGX_CASH` | `CASH_DIGITAL` | `UGX` | 2 | 2 (envelopes `fd24a569-...`, `8c18012a-...`) | 13 (`10` entitled each) |

## 5. Deployment Path for `pbms-odoo`
- `./odoo-addons` is mounted at `/opt/odoo/extraaddons/refugee-addons:ro`.
- After adding the extension to `odoo-addons/g2p_registry_type_refugee/`:
  1. Upgrade module in `pbmsdb`:
     `docker compose exec -T pbms-odoo odoo -d pbmsdb --db_host=postgres --db_port=5432 --db_user=pbmsuser --db_password="$PBMS_DB_PASSWORD" -u g2p_registry_type_refugee --stop-after-init`
  2. Restart `pbms-odoo` only:
     `docker compose restart pbms-odoo`
- **Estimated downtime**: ~10–15 seconds for `pbms-odoo` only; no other containers touched.
