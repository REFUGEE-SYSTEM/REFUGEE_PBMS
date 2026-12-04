# Refugee-PBMS

Standalone OpenG2P Program & Benefit Management System (PBMS on Odoo 17) built as a sibling project to `Refugee-Registry`.

## Quick Start

```bash
./scripts/up.sh
./scripts/smoke-test.sh
```

`./scripts/up.sh` automatically creates `.env` (via `./scripts/init-env.sh` if missing), provisions the `refugee-pbms-odoo` OIDC client, realm roles, and demo users into a running Keycloak instance (`./scripts/setup-keycloak.py`), installs the required Odoo & OIDC modules, configures PBMS SSO, and reconciles PBMS RBAC accounts.

## Connecting to Refugee-Registry (Read-Only)

Refugee-PBMS reads `g2p_register_refugees` from `refugee_registry_db` via `host.docker.internal:5535` using the least-privilege PostgreSQL role `pbms_reader`.

Grant access once against the running `refugee-registry` stack:

```bash
./scripts/grant-registry-readonly.sh
```

To revoke access:

```bash
./scripts/revoke-registry-readonly.sh
```

## Seeding Programs

```bash
./scripts/seed-programs.sh
```

This idempotently creates the `RWCNSP` (`MATERNAL_KIT`) and `Refugee Individual Cash Assistance Program` (`INDIVIDUAL_CASH`) programs, eligibility rules, and entitlement rules in PBMS Odoo.

## Endpoints & Ports

| Service | Host Port | URL |
|---|---|---|
| PBMS Odoo | `8369` | `http://localhost:8369/web/login` |
| PBMS Staff Portal API | `8350` | `http://localhost:8350/docs` |
| PBMS Postgres (`pbmsdb`, `bgtaskdb`) | `5635` | `localhost:5635` |
| PBMS Redis | `6581` | `localhost:6581` |

## Operations

- `./scripts/status.sh` — container status and endpoints
- `./scripts/logs.sh [service]` — tail logs
- `./scripts/down.sh` — stop containers (preserves volumes)
- `./scripts/reset.sh [--yes]` — stop containers and delete `refugee_pbms_*` volumes only

## Disbursement Envelope Summary Extension

`odoo-addons/g2p_registry_type_refugee` extends `g2p_pbms.print_disbursement_envelope_summary` with an **Entitlement and Funds** section (`People entitled`, `Total fund`, `Blocked fund`, and `Remaining / unblocked difference` when applicable). See [docs/CHANGE_envelope-funds.md](docs/CHANGE_envelope-funds.md).

- **Cycle Summary Tabs & Status Labels**: Added `Bank Details` and `Disbursement List` tabs after `Disbursement Batches` on `g2p.bgtask.summary.wizard`, display-only status labels (`Approval pending`, `Processing (NN%)`), and a `Refresh` button with `As of HH:MM:SS` in `odoo-addons/g2p_registry_type_refugee`.
