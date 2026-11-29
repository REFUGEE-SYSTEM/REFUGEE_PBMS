# Phase 0 Analysis: PBMS Cycle Tabs & Status Labels (Parts B & C)

Branch: `feature/cycle-tabs-and-status` (branched from `feature/envelope-entitlement-funds`, commit `55b457a`).

## 1. Summary Wizard & Existing Tabs
- Model: `g2p.bgtask.summary.wizard` (`g2p_pbms/models/beneficiary_list/bgtask_summary_wizard.py`).
- View: `g2p_pbms.view_g2p_eligibility_summary_wizard_form` (`g2p_pbms/views/bgtask_summary/bgtask_summary_view.xml`).
- Existing disbursement tabs: `Statistics`, `Beneficiaries`, `Approval History`, `Previous Versions` (conditional), `Disbursement Rules`, `Disbursement Envelopes`, `Disbursement Batches`.
- New tabs (`Bank Details`, `Disbursement List`) are inherited via `xpath` after `//page[@string='Disbursement Batches']` in `g2p_registry_type_refugee`.

## 2. Part B: Definitions, Bridge Data & Live Cycle Numbers
- **Allocated amount for the programme**: Searched `g2p.program.definition`, `g2p.benefit.codes`, and `g2p.entitlement.rule.definition` — **no** programme budget/allocation field exists in `g2p_pbms`. Therefore, `Bank Details` displays `"Allocated for this cycle (envelope total)"` using the cycle's envelope `total_disbursement_quantity`. Adding a real programme budget field is surfaced as a Decision at Checkpoint.
- **Selected / Unselected**:
  - From `bgtaskdb.disbursement_batch.disbursements` JSON (`[{"beneficiary_id", "disbursement_id", "entitlement", "compute_elements"}]`):
    - **Selected**: rows with `entitlement > 0`.
    - **Unselected**: rows in the list/batch not included with `entitlement > 0` (e.g. `entitlement == 0` -> "Zero entitlement").
- **Sent / Not Sent & Bridge APIs**:
  - PBMS already calls `{g2p_bridge_api_url}/get_disbursement_envelope_status` (`number_of_beneficiaries_declared`, `number_of_beneficiaries_received`, `total_disbursement_quantity_declared`, `total_disbursement_quantity_received`, `funds_available_with_bank`, `funds_blocked_with_bank`, `funds_blocked_reference_number`, `number_of_disbursements_shipped`, `number_of_disbursements_reconciled`, `number_of_disbursements_reversed`) and `{g2p_bridge_api_url}/get_disbursement_batch_control` (`fa_resolution_status`, `sponsor_bank_dispatch_status`, latest error codes).
  - **Limitation**: Neither Bridge endpoint returns per-beneficiary status or per-disbursement bank status/amounts. Therefore:
    - `Bank Details` shows envelope-level counts (`number_of_disbursements_shipped`, `reconciled`, `reversed`, derived `not_sent = selected_count - shipped_count`) and notes where per-disbursement amounts are unavailable.
    - `Disbursement List` joins `{staff_portal_api_url}/search_beneficiaries` (for Functional ID and Name) with `disbursement_batch_line_ids` (for Entitlement and Unit) and labels Status as `"Overall only"` (`Not entitled` when `entitlement <= 0`, otherwise derived from envelope/batch dispatch state, with no bank account numbers).
- **Live Cycle Numbers (`Refugee Cash Program`, `bgtaskdb` read-only SELECT)**:
  - Cycle 1: `13` batch rows, `10` entitled (`500.0` UGX), `3` zero-entitlement.
  - Cycle 2: `13` batch rows, `10` entitled (`500.0` UGX), `3` zero-entitlement.
  - Cycle 3: `14` batch rows, `9` entitled (`450.0` UGX), `5` zero-entitlement.

## 3. Part C: Status Labels & Per-Field Percentage Table
Stored values on `g2p.beneficiary.list` (`pending`, `processing`, `complete`, `failed`, `not_applicable`) and `current_approval_status` (`PENDING`, `APPROVED`, `REJECTED`) are **unchanged**. Display-only computed fields are added on `g2p.bgtask.summary.wizard`:

| Field | Stored Source | Pending Label | Counter / Formula |
|---|---|---|---|
| Workflow `Status` | `current_approval_status` | `Approval pending` | N/A (approval decision) |
| `Resolution Status` | `eligibility_process_status` | `Processing` / `Processing (NN%)` | No incremental per-record counter in `g2p.beneficiary.list` while `pending`; if `bgtask` summary/batch rows exist, `resolved / total`; otherwise plain `Processing`. |
| `Computation Status` | `computation_status` | `Processing` / `Processing (NN%)` | `number_of_entitlements_processed / current_beneficiary_count` (when `> 0` and `< current_beneficiary_count`, else plain `Processing` if counter is 0). |
| `Envelope Status` | `envelope_status` | `Processing` | No incremental counter before envelope creation completes -> plain `Processing`. |
| `Batch Status` | `disbursement_batch_status` | `Processing` / `Processing (NN%)` | `sum(batch.number_of_disbursements) / sum(envelope.number_of_beneficiaries)` when envelopes exist; otherwise plain `Processing`. |

- **Staleness**: Added `Refresh` button (`action_refresh_snapshot`) and `As of HH:MM:SS` (`as_of_display`).

## 4. Exact Phase 3 Deployment Commands (Parts B & C)
1. Backup `pbmsdb` and the Odoo database to `~/backups`.
2. `docker compose exec -T pbms-odoo odoo -d "${PBMS_ODOO_DB:-pbms_odoo}" -u g2p_registry_type_refugee --stop-after-init`
3. `docker compose restart pbms-odoo`
4. Expected downtime: ~15–20 seconds during `pbms-odoo` restart.
