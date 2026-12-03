# Refugee PBMS automated test strategy

## CI coverage layers

1. **Static and packaging validation**
   - Python compilation, shell syntax, JavaScript syntax, XML parsing, CSV structure and Docker Compose rendering.
   - Addon manifest dependencies and all pure helper unit tests.
2. **Registry security integration**
   - Disposable PostgreSQL instance with representative refugee records.
   - Execute the production read-only grant script.
   - Prove SELECT succeeds and INSERT/UPDATE fail for the PBMS registry account.
3. **Odoo and RBAC integration**
   - Fresh Odoo database and addon installation.
   - Seed deterministic administrator and approver users.
   - Keycloak test realm for role-claim assertions; this does not represent a full Odoo OIDC callback in the default stack.
   - Programme, cycle, approval, separation-of-duties, direct-write denial and audit immutability checks.
4. **Programme configuration regression**
   - RWCNSP and RICAP programme, benefit-code, eligibility and entitlement configuration.
   - Exactly-one-record checks to catch non-idempotent seeding.
5. **Staff API contracts**
   - Health, OpenAPI route registration, required request-body validation and documentation endpoint.
6. **Celery contracts and live processing**
   - Worker task registration and beat schedule registration.
   - Live beneficiary eligibility, approval and entitlement processing against the disposable Refugee Registry database.
7. **Diagnostics**
   - Preserve Compose status and service logs on failed CI runs; always remove disposable containers and volumes.

## Business flows covered

- Refugee registry type selection and adapter factory dispatch.
- Refugee record SQL mapping, search pagination and beneficiary summaries.
- Programme configuration, benefit-code limits, eligibility and entitlement rules.
- Eligibility-domain parser rejects malformed, incomplete and unsupported expressions (fail-closed).
- Enrolment cycle/list processing and asynchronous worker status transitions.
- Staff-facing enrolment RPCs: eligibility filtering, pagination, selected-record validation and CSV export.
- Approval queue visibility, role/stage authorization, rejection reason validation, XML-RPC-safe action responses and approval audit.
- Separation of duties: list creator, cycle creator and previous-stage reviewer cannot approve.
- Direct approval-history/list-status modification denial and immutable audit log.
- Disbursement-cycle wizard and direct model/API creation both reject cycle creation before final enrolment approval.
- Disbursement cycle/list processing is restricted to the previously approved enrolment IDs, even when a new registry record becomes eligible after approval.
- Entitlement calculation, summary helper generation and worker retry/error handling.
- Cash and in-kind reporting, zero-entitlement rows, missing bank data and status labels.
- Live disbursement-summary wizard field contracts for workflow/status scorecards, Bank Details, Disbursement List, refresh, and the safe beneficiary-line model (no bank-account fields).
- API endpoint presence and request validation.
- Registry read-only database boundary.

## Deliberate integration boundary

The standalone PBMS stack documents G2P Bridge/SPAR payout integration as out of scope. PBMS CI therefore tests programme, eligibility, approval, entitlement, summary and disbursement API contracts, but must not claim to verify a real bank payout or MT940 reconciliation. Those flows belong in the separate Refugee-G2P-Bridge end-to-end suite.

## Explicitly unverified integration areas

- **Odoo browser UI automation**: CI validates XML/JavaScript syntax and the live summary-wizard RPC/field contracts behind staff workflows, but it does not yet automate a real browser session through Odoo menus, forms, tab clicks, search widgets and report downloads. The Bank Details and Disbursement List checks are currently server-side contract checks, not proof of rendered browser behavior.
- **Full OIDC redirect/callback**: CI provisions a Keycloak realm and checks token claims and Odoo role mapping; the standalone PBMS stack still uses native Odoo login, so the complete browser OIDC callback is not claimed as covered.
- **Bridge/SPAR payout and MT940 reconciliation**: intentionally outside this standalone PBMS stack; verify these through the separate Bridge/SPAR integration suite.
- **Upgrade/migration path**: CI installs the addon into a fresh disposable database. Upgrade from a populated production-like database and rollback/recovery are not yet exercised.
- **Load and resilience**: worker retry helpers are covered, but concurrent large lists, duplicate task delivery, broker/database outage recovery and sustained-load behavior need a dedicated stress suite.

## Business-rule clarification required

The current RICAP seed description mentions beneficiaries aged 18 or older and vulnerability criteria, but its actual eligibility domain currently checks only legal_status = RECOGNISED_REFUGEE; its entitlement rule checks marital_status = SINGLE. RWCNSP's eligibility rule currently checks only gender = FEMALE, while its entitlement rule checks lifecycle_status = ACTIVE. CI preserves and verifies these configured rules until the programme owner confirms the intended age, vulnerability, pregnancy/lactation and other qualification criteria. Do not silently broaden or narrow eligibility in test code.
