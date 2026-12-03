# Refugee-PBMS

Standalone OpenG2P Program & Benefit Management System (PBMS on Odoo 17) built as a sibling project to Refugee-Registry.

## Quick Start

```bash
./scripts/init-env.sh
./scripts/up.sh
./scripts/smoke-test.sh
```

## Connecting to Refugee-Registry (Read-Only)

Refugee-PBMS reads g2p_register_refugees from refugee_registry_db via host.docker.internal:5535 using the least-privilege PostgreSQL role pbms_reader.

Grant access once against the running refugee-registry stack:

```bash
./scripts/grant-registry-readonly.sh
```

To revoke access:

```bash
./scripts/revoke-registry-readonly.sh
```

## Seeding programmes

Seed the base demo programme:

```bash
./scripts/seed-demo.sh
```

Seed the additional RWCNSP and RICAP programmes:

```bash
./scripts/seed-programs.sh
```

The seed script is idempotent and creates programme definitions, benefit codes, eligibility rules and entitlement rules. The CI suite checks the persisted configuration and catches duplicate records.

## Endpoints & Ports

| Service | Host Port | URL |
|---|---:|---|
| PBMS Odoo | 8369 | http://localhost:8369/web/login |
| PBMS Staff Portal API | 8350 | http://localhost:8350/docs |
| PBMS Postgres (pbmsdb, bgtaskdb) | 5635 | localhost:5635 |
| PBMS Redis | 6581 | localhost:6581 |

## Operations

- ./scripts/status.sh — container status and endpoints
- ./scripts/logs.sh [service] — tail logs
- ./scripts/down.sh — stop containers (preserves volumes)
- ./scripts/reset.sh [--yes] — stop containers and delete refugee_pbms_* volumes only

## Disbursement Envelope Summary Extension

odoo-addons/g2p_registry_type_refugee extends g2p_pbms.print_disbursement_envelope_summary with an Entitlement and Funds section (People entitled, Total fund, Blocked fund, and Remaining / unblocked difference when applicable). See docs/CHANGE_envelope-funds.md.

## Cycle Summary Tabs & Status Labels

Added Bank Details and Disbursement List tabs after Disbursement Batches on g2p.bgtask.summary.wizard, display-only status labels and a Refresh button with an As of timestamp.

## RBAC and identity integration

PBMS role synchronization maps administrator, staff, enrolment approver and disbursement approver roles to Odoo security groups. OIDC claim processing is optional and only runs when a compatible OIDC provider extension is installed and configured; the default standalone Compose stack uses native Odoo authentication. See docs/KNOWN_LIMITATIONS.md.

## Automated testing

The GitHub Actions workflow at .github/workflows/ci.yml runs static checks, helper unit tests, a disposable Keycloak realm, a disposable Refugee Registry PostgreSQL instance, Odoo installation, RBAC/approval/audit tests, API contracts, programme configuration checks and Celery/eligibility/entitlement integration tests. See docs/TEST_STRATEGY.md.

The PBMS CI workflow deliberately does not claim to test a real G2P Bridge/SPAR payout or bank reconciliation; those end-to-end flows are tested in the separate Refugee-G2P-Bridge repository.
