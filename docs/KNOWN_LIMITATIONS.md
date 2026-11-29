# Known Limitations

1. **No Keycloak OIDC**: PBMS Odoo uses native Odoo authentication (`admin` / Odoo users) and `pbms-staff-api` runs with `STAFF_PORTAL_API_AUTH_ENABLED=false` for local/demo isolation.
2. **No G2P Bridge / SPAR**: Entitlements are computed and stored inside PBMS (`pbmsdb` / `bgtaskdb`), but disbursement envelopes and payouts via G2P Bridge / SPAR are not included in this standalone stack.
3. **Read-Only Registry Access**: `pbms_reader` must be granted explicitly via `./scripts/grant-registry-readonly.sh` before running an enrollment cycle against `refugee_registry_db`.
4. **Callable Selection Override**: `g2p.bgtask.summary.wizard.target_registry` uses a callable `selection=lambda self: ...` in `g2p_pbms`, so `g2p_registry_type_refugee` overrides its `selection` lambda directly (Odoo 17 does not allow `selection_add` on callable selections).
5. **Envelope Blocked/Released Amounts in Bridge API**: Bridge's `get_disbursement_envelope_status` and `get_disbursement_batch_control` APIs return only `funds_blocked_with_bank` status and `funds_blocked_reference_number` (no `blocked_amount` or `amount_released` field). Accordingly, the **Disbursement Envelope Summary** report derives blocked cash funds from `total_disbursement_quantity_declared` when `funds_blocked_with_bank == 'FUNDS_BLOCK_SUCCESS'` (labeled *"Blocked fund (equals declared total; bank amount not available to PBMS)"*), and omits *"Released so far"*.

## Bank Details & Disbursement List Tabs (Sent / Not Sent & Per-Person Status)
- **No programme budget field**: `g2p.program.definition`, `g2p.benefit.codes`, and `g2p.entitlement.rule.definition` have no budget/allocation column; `Bank Details` displays `"Allocated for this cycle (envelope total)"` using the envelope total.
- **Per-disbursement status & amounts**: Bridge `get_disbursement_envelope_status` and `get_disbursement_batch_control` return aggregate counts only (not per-beneficiary status or sent/not-sent amounts). `Disbursement List` therefore labels non-zero-entitlement rows as `(Overall only)` and `Bank Details` notes where per-disbursement amounts are unavailable.
- **Process percentages**: Where `g2p.beneficiary.list` or `bgtaskdb` has no incremental counter while `pending`/`processing`, the UI displays plain `Processing` rather than inventing a percentage.
