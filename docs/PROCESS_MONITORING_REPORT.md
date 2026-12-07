# Process Monitoring & Disbursement Data Flow Report

> Evidence tags used throughout this document:
> - **[observed]**: directly measured from the live `pbmsdb`, `bgtaskdb`, `g2pbridgedb`, or container logs on 2026-12-06.
> - **[from code]**: read directly from source files in `Refugee-PBMS` and `Refugee-G2P-Bridge`.
> - **[inferred]**: deduced from combining observed state and code paths where no direct log or API field exposes the intermediate step.

## 1. Purpose

This document describes the end-to-end disbursement data flow for **Cash (`CASH_DIGITAL`)** and **In-Kind (`COMMODITY`)** cycles across PBMS (Odoo + Celery + `bgtaskdb`), G2P Bridge (Partner API + Celery + `g2pbridgedb`), SPAR Mapper, and the Example Sponsor Bank, and documents the **Monitoring** tab (Step 7 of 8 on the PBMS Disbursement Cycle form, `g2p.bgtask.summary.wizard`) that replaces the previous `Bank Details` tab.

No personal data, secrets, hostnames, or credentials appear in this report or in the Monitoring tab.

---

## 2. End-to-End Flow Diagrams

### 2.1 Cash Cycle (`CASH_DIGITAL`)

```mermaid
flowchart LR
    A["PBMS Cycle & Entitlements<br/>(pbmsdb / bgtaskdb)"] --> B["Envelope & Batch Dispatch<br/>(POST /create_disbursement_envelope<br/>POST /create_disbursements)"]
    B --> C["Bridge & SPAR Mapping<br/>(mapper_resolution_worker -> SPAR /mapper/resolve)"]
    C --> D["Bank Checks & Payment<br/>(check_funds -> block_funds -> initiate_payment)"]
    D --> E["Reconciliation & End Report<br/>(MT940 /account_statement -> get_disbursement_envelope_status)"]
```

### 2.2 In-Kind Cycle (`COMMODITY`)

```mermaid
flowchart LR
    A["PBMS Cycle & Entitlements<br/>(pbmsdb / bgtaskdb)"] --> B["Envelope & Batch Dispatch<br/>(POST /create_disbursement_envelope<br/>POST /create_disbursements)"]
    B --> C["Geo Resolution<br/>(geo_resolution_worker -> refugee_registry_db)"]
    C --> D["Warehouse & Agency Allocation<br/>(warehouse_allocation -> agency_allocation via pbmsdb)"]
    D --> E["Notifications<br/>(SUPPRESS_NOTIFICATIONS=true in demo)"]
    E --> F["Delivery & POD<br/>(no_of_pods_received currently null)"]
```

---

## 3. Plain-Language Guide: What Each Step Sends and Receives

This section explains every step in plain words for programme officers. No personal data appears here; personal fields are shown as completeness counts only.

### 3.1 Cash Cycle Steps

| Step | What it sends / receives | Information | Meaning | Who provides it | Example (non-personal) |
|---|---|---|---|---|---|
| 1. People and entitlements in PBMS | Received & Sent **[observed]** | Programme, cycle name, people on the list, people entitled, total amount | Who is covered and how much each group is entitled to | PBMS | `73 people on list`, `22 people entitled`, `22,000 UGX` |
| 2. Payment envelope sent to the Bridge | Sent & Received **[observed]** | Envelope reference, people on the list, quantity declared, received count | Grouped payment instruction acknowledged by the Bridge | PBMS -> Bridge | `Envelope c8366080`, `73 people`, `22,000 UGX` |
| 3. Beneficiary accounts looked up (SPAR) | Sent & Received **[from code]** | Personal identifiers (completeness), registered bank accounts (completeness) | How many people have a valid payment destination in SPAR | Bridge <-> SPAR | `73 of 73 provided`, account lookup completeness (needs Bridge monitoring feed) |
| 4. Funds checked and reserved at the bank | Sent & Received **[observed]** | Sponsor bank, masked treasury account, funds available, funds reserved | Confirms balance and locks funds before transfer | Bridge <-> Sponsor Bank | `Stanbic Bank Uganda (Demo)`, `Ending in 0001`, `Reserved at bank` |
| 5. Payment sent to the bank | Sent & Received **[observed]** | People entitled, reserved funds, payments sent | Payment instructions accepted by the sponsor bank | Bridge -> Sponsor Bank | `11 payments sent` |
| 6. Bank statement matched (reconciled) | Received **[observed]** | Bank statement matched, reversed payments | Confirmed settled vs returned payments from the bank statement | Sponsor Bank -> Bridge -> PBMS | `20 matched`, `0 reversed` |

### 3.2 In-Kind Cycle Steps

| Step | What it sends / receives | Information | Meaning | Who provides it | Example (non-personal) |
|---|---|---|---|---|---|
| 1. People and entitlements in PBMS | Received & Sent **[observed]** | Programme, cycle name, people on the list, people entitled, per-person distribution | Who passed the rule and how many kits are needed | PBMS | `48 people on list`, `13 entitled`, `1 kit: 13 people; 0 kits: 35 people` |
| 2. Kit envelope sent to the Bridge | Sent & Received **[observed]** | Envelope reference, people on the list, kits declared | Grouped kit instruction acknowledged by the Bridge | PBMS -> Bridge | `Envelope 11355cec`, `48 people`, `13 kits` |
| 3. Locations identified | Received & Sent **[observed]** | Settlement & region (completeness), locations identified, breakdown by area | Maps each person to a PBMS settlement area | Bridge <-> Registry | `6 locations identified` (`Nakivale: 11`, `Bidi Bidi: 9`, `Adjumani: 8`, `Kampala: 8`, `Kiryandongo: 7`, `Rhino Camp: 5`) |
| 4. Warehouses assigned | Sent & Received **[observed]** | Locations, kits declared, warehouses assigned by name | Picks a regional warehouse for each area | Bridge <-> PBMS | `3 warehouses assigned` (`Nakivale`, `Bidibidi`, `Kampala Central`) |
| 5. Agencies assigned | Sent & Received **[observed]** | Warehouses assigned, agencies assigned by name | Picks a field distribution partner per settlement | Bridge <-> PBMS | `3 agencies assigned` (`OPM`, `UNHCR`, `Uganda Red Cross`) |
| 6. Partner messages | Sent **[observed]** | Assigned partners, messages to partners | Whether SMS/email alerts were sent | Bridge | `0 messages sent (notifications are switched off)` |
| 7. Delivery confirmed | Received **[observed]** | People entitled, deliveries confirmed | Proof of delivery received from field agencies | Field Agencies -> Bridge | `Deliveries confirmed: 0 of 13` |

---

## Appendix: Technical Data Contract Tables

### 3.1 Cash Cycle Hops

| Hop | Sender | Receiver | Transport | Trigger | Fields SENT (names & types) | Fields RECEIVED (names & types) | Statuses Set & Storage | Typical Latency | Failure Modes |
|---|---|---|---|---|---|---|---|---|---|
| 1. Cycle & Entitlements | PBMS Odoo | PBMS Celery + `bgtaskdb` | Odoo ORM + Celery (`g2p_pbms`) **[from code]** | Cycle approval (`APPROVED`) **[observed]** | `program_id (int)`, `disbursement_cycle_id (int)`, `entitlement_rule_id (int)` **[from code]** | `eligibility_process_status (str)`, `entitlement_process_status (str)`, `number_of_entitlements_processed (int)` **[observed]** | `g2p_beneficiary_list`: `pending` -> `complete` / `failed` **[observed]** | `< 5s` **[inferred]** | `cycle_id=12` stuck at `entitlement=pending` **[observed]** |
| 2. Envelope & Batch Dispatch | PBMS Celery | Bridge Partner API | HTTP `POST /create_disbursement_envelope`, `POST /create_disbursements` **[from code]** | Entitlements `complete` **[from code]** | `disbursement_envelope_id (str)`, `benefit_program_id (int)`, `benefit_code_id (int)`, `benefit_type (str)`, `number_of_beneficiaries (int)`, `total_disbursement_quantity (float)`, `disbursements[].beneficiary_id (str)` **[from code]** | `response_status (str)`, `envelope_control.number_of_disbursements_received (int)` **[from code]** | `pbmsdb.g2p_beneficiary_list.envelope_creation_status`, `disbursement_batch_creation_status`; `g2pbridgedb.disbursement_envelopes` **[observed]** | `< 5s` **[inferred]** | Connection/HTTP errors classified as `Temporary system connection problem` **[from code]** |
| 3. SPAR Mapping | Bridge `mapper_resolution_worker` | SPAR Mapper API | HTTP `POST /mapper/resolve` **[from code]** | Bridge beat every `5s` (`MAPPER_RESOLVE_FREQUENCY=5`) **[observed]** | `resolve_request.id (str)` (registry internal UUID) **[from code]** | `fa (str)` (financial address token) **[from code]** | `g2pbridgedb.disbursement_batch_control.fa_resolution_status` (`PENDING` -> `PROCESSED`) **[observed]** | `0.7s - 4.1s` (median `2.5s`) **[observed]** | Unresolved FA leaves `fa_resolution_status` pending/error **[from code]** |
| 4. Bank Checks & Payment | Bridge `check_funds`, `block_funds`, `disburse_funds` workers | Example Bank API | HTTP `POST /check_funds`, `/block_funds`, `/initiate_payment` **[from code]** | Bridge beat every `5s` **[observed]** | `program_account_number (str)`, `total_funds_needed (float)`, `payment_payloads[] (list)` **[from code]** | `funds_available_with_bank (str)`, `funds_blocked_with_bank (str)`, `funds_blocked_reference_number (str)` **[observed]** | `g2pbridgedb.envelope_batch_status_for_cash`, `disbursement_batch_control.sponsor_bank_dispatch_status` **[observed]** | `funds_avail -> blocked`: `4.8s - 5.2s` (median `5.0s`); `fa -> bank_dispatch`: `9.8s - 10.1s` (median `10.0s`) **[observed]** | `smoke-env-599e18c9` stuck at `PENDING_CHECK` **[observed]** |
| 5. Reconciliation & PBMS Pull | Example Bank -> Bridge -> PBMS | Bridge `mt940_processor_worker` / PBMS Odoo | MT940 via `/account_statement`; PBMS pulls `POST /get_disbursement_envelope_status` **[from code]** | Bank MT940 upload + Bridge beat (`5s`); PBMS UI/Monitoring refresh **[from code]** | `statement_lob (MT940)`; PBMS sends `disbursement_envelope_id (str)` **[from code]** | `number_of_disbursements_shipped (int)`, `number_of_disbursements_reconciled (int)`, `number_of_disbursements_reversed (int)` **[observed]** | `g2pbridgedb.envelope_batch_status_for_cash` **[observed]** | ~`10s - 60s` (`avg_sec_to_reconcile=59.82` in Bridge KPIs) **[observed]** | `reconciled` (`20`) can exceed `shipped` (`11`) in cycle 11 **[observed]** |

### 3.2 In-Kind Cycle Hops (`COMMODITY`)

| Hop | Sender | Receiver | Transport | Trigger | Fields SENT (names & types) | Fields RECEIVED (names & types) | Statuses Set & Storage | Typical Latency | Failure Modes |
|---|---|---|---|---|---|---|---|---|---|
| 1 & 2. Cycle, Envelope & Batch | PBMS | Bridge | Same as Cash Hop 1 & 2 (`benefit_type="COMMODITY"`) **[observed]** | Cycle approval (`APPROVED`) **[observed]** | Same as Cash (`measurement_unit="kit"`) **[observed]** | Same as Cash **[observed]** | `g2pbridgedb.disbursement_batch_control.geo_resolution_status = PENDING` **[observed]** | `< 5s` **[inferred]** | None in cycles 13-15 **[observed]** |
| 3. Geo Resolution | Bridge `geo_resolution_worker` | `refugee_registry_db` (`bridge_ro`) + `pbmsdb` (`bridge_ro`) | SQLAlchemy over `host.docker.internal:5535` & `5635` **[observed]** | Bridge beat every `5s` (`GEO_RESOLUTION_FREQUENCY=5`) **[observed]** | `beneficiary_ids[] (str)` -> `SELECT internal_record_id, current_region, current_settlement` **[from code]** | `administrative_zone_id_large (int)`, `administrative_zone_id_small (int)` **[from code]** | `g2pbridgedb.disbursement_batch_control_geo`, `disbursement_resolution_geo_address`, `geo_resolution_status=PROCESSED` **[observed]** | `< 1s` (`0.06s - 0.14s` in worker logs) **[observed]** | Missing/unmapped settlement handled by aliases (`exact=41, alias=1, region_fallback=5, default_hub=1`) **[observed]** |
| 4. Warehouse & Agency Allocation | Bridge `warehouse_allocation_worker` & `agency_allocation_worker` | `pbmsdb` (`bridge_ro`) | SQLAlchemy over `host.docker.internal:5635` **[observed]** | Bridge beat every `5s` **[observed]** | `program_id (int)`, `benefit_code_id (int)`, `administrative_zone_id_large/small (int)` **[from code]** | `warehouse_id (int)`, `warehouse_mnemonic (str)`, `agency_id (int)`, `agency_mnemonic (str)` **[observed]** | `disbursement_batch_control.warehouse_allocation_status=PROCESSED`, `agency_allocation_status=PROCESSED` **[observed]** | `geo -> wh`: `4.9s`; `wh -> ag`: `5.0s` **[observed]** | Missing area-warehouse/agency link raises `Exception` (resolved via additive seed links) **[observed]** |
| 5. Notifications | Bridge notification workers | Suppressed (`SUPPRESS_NOTIFICATIONS=true`) | In-process skip (Novu `localhost:3000` disabled) **[from code]** | Allocation complete **[from code]** | `notification_type (str)`, `payload (dict)` **[from code]** | `no_of_warehouses_notified`, `no_of_agencies_notified`, `no_of_beneficiaries_notified` **[observed]** | Statuses marked `PROCESSED`, `notification_logs = 0` rows **[observed]** | Instant **[observed]** | None **[observed]** |
| 6. Delivery & POD | External / Future | Bridge Partner API | Not configured in demo **[from code]** | N/A **[observed]** | N/A | `no_of_pods_received` hardcoded `None` in `disbursement_envelope_status.py` **[from code]** | N/A | N/A | Always `0` / `None` in demo **[observed]** |

---

## 4. Live System Measurements & Quirks (2026-12-06)

- **Bridge Envelopes (`g2pbridgedb`) [observed]**:
  - `CASH_DIGITAL`: `11` envelopes (`1` `UG_REF_CBI` settled + `1` `smoke-env-599e18c9` stuck at `PENDING_CHECK`, `8` `Refugee Cash Program` settled, `1` `Refugee Individual Cash Assistance Program` cycle `11` settled). Total `77` shipped, `125` reconciled, `0` reversed.
  - `COMMODITY` (`RWCNSP`, `program_id=7`, `benefit_code_id=5`, `MATERNAL_KIT`): `3` envelopes (cycles `13`, `14`, `15`), all `48` beneficiaries (`13` entitled, `13 kit`), all `3` now `geo=PROCESSED`, `warehouse=PROCESSED`, `agency=PROCESSED`, `6` geo rows each, `3` unique warehouses, `3` unique agencies, `0` `notification_logs`.
- **Quirks Found [observed]**:
  1. **Received vs Entitled**: `number_of_beneficiaries_received` (`48`) and `number_of_disbursements_received` (`48`) reflect rows received by Bridge, not the `13` entitled (`quantity > 0`) or delivered.
  2. **Reconciled > Shipped in Cycle 11**: `c8366080` shows `ship=11` and `rec=20` (`ben=73`).
  3. **Suppressed Notifications Show `PROCESSED`**: With `SUPPRESS_NOTIFICATIONS=true`, Bridge marks notification statuses `PROCESSED` while `notification_logs` remains `0`.
  4. **`no_of_pods_received` is `None`**: `disbursement_envelope_status.py` returns `None` unconditionally for PODs.
  5. **Stuck Cycle 12**: `RWCNSP Disbursement Cycle 1` (`list_id=31`) in `pbmsdb` is `APPROVED` with `eligibility=complete`, `entitlement=pending`, `envelope=not_applicable`.

---

## 5. Monitoring Tab & Proposed Bridge Aggregate Endpoint

- **Monitoring Tab (`g2p.bgtask.summary.wizard` Step 7 of 8)**:
  - Replaces `Bank Details` in `rule_views.xml`, backed by `process_monitoring_helper.py`, `pbms_extensions.py` (5s server-side cache, 3s per-hop timeout), `controllers/monitoring_controller.py` (`/pbms/monitoring/<wizard_id>`), and `process_monitoring_refresh.js` (10s auto-refresh while visible and focused).
  - Uses PBMS `pbmsdb` + Bridge `POST /get_disbursement_envelope_status` only (Odoo never connects directly to `g2pbridgedb`, `registrydb`, or `examplebankdb`).
- **Known Gaps & Proposed Optional Bridge Endpoint (Not Implemented Yet)**:
  - Per-envelope SPAR resolution counts (`fa_resolution_status`, `fa_resolution_timestamp`), bank accounting log counts, and per-stage Bridge timestamps (`geo_resolution_timestamp`, `warehouse_allocation_timestamp`, `agency_allocation_timestamp`) are not returned by `get_disbursement_envelope_status`.
  - **Proposed read-only endpoint**: `POST /get_disbursement_monitoring_summary` (same JWT `Signature` header auth as `get_disbursement_envelope_status`), returning aggregate counts and timestamps only (`fa_resolution_status`, `fa_resolved_count`, `fa_pending_count`, `fa_resolution_timestamp`, `geo_resolution_status`, `geo_resolution_timestamp`, `warehouse_allocation_status`, `warehouse_allocation_timestamp`, `agency_allocation_status`, `agency_allocation_timestamp`, `notification_logs_count`).
