# Fresh Machine Setup Guide

This guide sets up all six Refugee-Project repositories (`Refugee-Registry`, `Refugee-SPAR`, `Refugee-G2P-Bridge`, `Refugee-PBMS`, `Refugee-Dashboard`, `Staff-Portal-Hub`) on a fresh machine.

> **Important:** Always invoke scripts with `bash scripts/...` so file-mode differences never block setup. Never commit or print `.env` values.

## 1. One-Command Bootstrap

From `Refugee-PBMS/`:

```bash
bash scripts/bootstrap.sh
```

`bootstrap.sh` is idempotent (safe to run twice) and runs in order:
1. `bash scripts/init-env.sh` in each repo (including generating `BRIDGE_AGENCY_DEMO_TOKEN` in `Refugee-G2P-Bridge/.env` without printing it).
2. `bash scripts/up.sh` for Registry, SPAR, Bridge, PBMS, and Dashboard.
3. `bash scripts/seed-demo.sh` in Bridge (treasury account `1000000001` in UGX) and `bash scripts/seed-demo.sh` in SPAR (demo bank accounts).
4. `bash scripts/seed-programs.sh` in PBMS (creates programmes, Uganda master data, and cash sponsor bank `additional_info` links).
5. Dashboard read-only grant scripts in `Refugee-Dashboard`.
6. Final `bash scripts/diagnose-environment.sh` check.

## 2. Updating an Existing Machine

From `Refugee-PBMS/`:

```bash
bash scripts/update-all.sh
```

`update-all.sh` pulls `Refugee-G2P-Bridge` first, then `Refugee-PBMS`, then the remaining repos, rebuilds only what changed, applies missing setup, and runs `diagnose-environment.sh`. It refuses to run if any repo has uncommitted changes or is on a feature branch.

## 3. Checking Environment Health

Run at any time (read-only, prints no secrets):

```bash
bash scripts/diagnose-environment.sh
```

## 4. Remote Access to Dashboards

Dashboard ports (`8480`–`8483`) are bound to `127.0.0.1` by design. To view them from another machine, use an SSH tunnel:

```bash
ssh -L 8480:127.0.0.1:8480 -L 8481:127.0.0.1:8481 -L 8482:127.0.0.1:8482 -L 8483:127.0.0.1:8483 <user>@<host>
```

## 5. Script Guide (All Stacks)

### `Refugee-Registry` (`scripts/`)
- `init-env.sh`: Creates `.env` with random passwords and renders `login_providers.json` for Keycloak.
- `up.sh` / `down.sh` / `status.sh` / `logs.sh` / `reset.sh`: Start, stop, check status, view logs, or wipe and re-seed the Registry stack.
- `smoke-test.sh`: Checks Registry containers, HTTP endpoints, and API health.
- `check-region-consistency.sh`: Verifies that regions, districts, and settlements in the Registry database match the Uganda location list.
- `grant-location-readonly.sh`: Grants read-only access on Registry location tables for downstream services.
- `convert_uganda_codelists.py`, `uganda_locations.py`, `sync_pbms_programs.py`: Python helpers that load Uganda codelists/locations and sync PBMS programmes into the Registry.
- `upgrade-current-settlement.sh`, `upgrade-form-updates.sh`, `upgrade-household-section.sh`, `upgrade-refugee-age.sh`: One-off schema/data upgrade scripts for existing Registry databases when new fields or sections are added.

### `Refugee-SPAR` (`scripts/`)
- `init-env.sh`: Creates `.env` with random database passwords.
- `up.sh` / `down.sh` / `status.sh` / `logs.sh` / `reset.sh`: Start, stop, check status, view logs, or wipe and re-seed the SPAR mapper stack.
- `seed-demo.sh`: Seeds demo bank-account mappings (`id_fa_mappings`) from Registry's real `RECOGNISED_REFUGEE` + `ACTIVE` people when available, falling back to `fixtures/demo-ids.csv` when the Registry has no people.
- `smoke-test.sh`: Checks SPAR containers, `/ping`, and account resolution.

### `Refugee-G2P-Bridge` (`scripts/`)
- `init-env.sh`: Creates `.env` with random `BRIDGE_DB_PASSWORD`, `BRIDGE_RO_PASSWORD`, and `BRIDGE_AGENCY_DEMO_TOKEN` (without printing them).
- `up.sh` / `down.sh` / `status.sh` / `logs.sh` / `reset.sh`: Start, stop, check status, view logs, or reset the Bridge + Example Bank stack.
- `seed-demo.sh`: Ensures the fictional UGX treasury account (`1000000001`) exists with balance in `examplebankdb`.
- `smoke-test.sh`: Checks Bridge & Example Bank containers, Celery workers, and runs a 3-person end-to-end cash test (failing fast after 15s if bank config is missing).
- `grant-bridge-readonly.sh` / `revoke-bridge-readonly.sh`: Grants or revokes `bridge_ro` read-only access on PBMS and Registry databases for geo/warehouse/agency allocation.
- `create-delivery-confirmations-table.sh`: Idempotently creates `delivery_confirmations` in `g2pbridgedb` (also auto-created on Bridge startup).
- `create-delivery-confirmations-summary-view.sh`: Creates the aggregate-only `delivery_confirmations_summary` view (no personal data) for dashboards.
- `demo-confirm-deliveries.sh`: Simulates a field agency confirming in-kind deliveries over HTTP (`--dry-run` by default, `--apply` to record).

### `Refugee-PBMS` (`scripts/`)
- `init-env.sh`: Creates `.env` with random Odoo/Postgres/Keycloak secrets.
- `up.sh` / `down.sh` / `status.sh` / `logs.sh` / `reset.sh`: Start, stop, check status, view logs, or wipe and re-initialize PBMS.
- `setup-keycloak.py`: Creates the Keycloak realm, roles, and OIDC client for PBMS login.
- `seed-uganda-master-data.sh`: Seeds Uganda regions, settlements, warehouses, field agencies, sponsor banks, and cash sponsor-bank links.
- `seed-programs.sh`: Seeds the two demo programmes (RWCNSP in-kind and Individual Cash), eligibility/entitlement rules, workflow stages, and triggers Uganda master data + bank links.
- `fix-cash-bank-config.sh`: Repairs missing sponsor bank `additional_info` on cash programmes (looks up by programme/benefit name).
- `grant-registry-readonly.sh` / `revoke-registry-readonly.sh`: Grants or revokes `pbms_reader` read-only `SELECT` on `refugee_registry_db` for eligibility queries.
- `bootstrap.sh`: One-command idempotent setup across all 6 repos on a brand-new machine.
- `update-all.sh`: Safely pulls updates (Bridge, PBMS, then others), rebuilds only changed repos, re-runs missing setup, and runs diagnostics (stops if any repo has local edits or is on a feature branch).
- `diagnose-environment.sh`: Read-only health check across all 6 repos, `.env` variable names, HTTP ports, and database seeds/configs, printing `PASS`/`FAIL` and exact fixes.

### `Refugee-Dashboard` (`scripts/`)
- `init-env.sh`: Creates `.env` with a random `dashboard_ro` password.
- `up.sh` / `down.sh` / `status.sh` / `logs.sh` / `reset.sh`: Start, stop, check status, view logs, or reset the Dashboard API and UIs.
- `smoke-test.sh`: Checks Dashboard containers, `/ping`, and all 3 dashboard UIs.
- `grant-dashboard-readonly.sh` / `revoke-dashboard-readonly.sh`: Grants or revokes base `dashboard_ro` read-only access across Registry, PBMS, SPAR, and Bridge DBs.
- `grant-beneficiaries-readonly.sh`: Grants `dashboard_ro` read-only access on `ref_settlement_location` in Registry.
- `grant-bridge-readonly.sh`: Grants `dashboard_ro` read-only access on Bridge cash tables.
- `grant-dashboard-inkind.sh` / `revoke-dashboard-inkind.sh`: Grants or revokes `dashboard_ro` read-only access on Bridge in-kind columns (excluding personal columns).
- `grant-dashboard-deliveries.sh` / `revoke-dashboard-deliveries.sh`: Grants or revokes `dashboard_ro` read-only access on the aggregate `delivery_confirmations_summary` view.
- `cdp_v5_fixes_check.py`: Headless Chrome check helper used for dashboard visual verification.

### `Staff-Portal-Hub`
- Has no `scripts/` directory (single Vite/React portal app).
