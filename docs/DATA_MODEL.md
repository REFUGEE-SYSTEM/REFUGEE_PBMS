# PBMS Refugee Addon Data Model Notes

- `g2p.bgtask.summary.wizard` (`g2p_registry_type_refugee` extension):
  - Display-only computed fields (non-stored): `workflow_status_display`, `resolution_status_display`, `computation_status_display`, `envelope_status_display`, `batch_status_display`, `as_of_display`.
  - Bank Details computed fields (non-stored): `is_inkind_program`, `bank_allocated_amount`, `bank_selected_summary`, `bank_unselected_summary`, `bank_sent_summary`, `bank_not_sent_summary`, `bank_funds_available_status`, `bank_funds_blocked_display`, `bank_reconciled_summary`, `bank_reversed_summary`, `bank_notes`.
  - Disbursement List transient model `g2p.refugee.disbursement.list.line`: `functional_id`, `beneficiary_name`, `entitlement_display`, `status_code`, `status_display`, `reason_note`, `last_update_display` (no bank account numbers).
