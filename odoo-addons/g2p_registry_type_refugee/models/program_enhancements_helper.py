from html import escape
import re
from typing import Any, Dict, Iterable, List, Optional


STATUS_LABELS: Dict[str, str] = {
    "DRAFT": "Draft",
    "ACTIVE": "Active",
    "PAUSED": "Suspended",
    "SUSPENDED": "Suspended",
    "CLOSED": "Completed",
    "COMPLETED": "Completed",
}


def normalize_program_status_label(status: Optional[str]) -> str:
    """Return human-readable programme status label without mutating DB value."""
    key = (status or "").strip().upper()
    return STATUS_LABELS.get(key, status or "Unknown")


def build_unique_copy_mnemonic(base_mnemonic: Optional[str], existing_mnemonics: Iterable[str]) -> str:
    """Generate a unique programme mnemonic suffix for safe programme duplication."""
    base = (base_mnemonic or "PROGRAM").strip()
    base = re.sub(r"(_COPY(?:_\d+)?)$", "", base).strip() or "PROGRAM"
    existing_set = {str(m).strip().lower() for m in existing_mnemonics if m}
    candidate = f"{base}_COPY"
    if candidate.lower() not in existing_set:
        return candidate
    idx = 2
    while f"{base}_COPY_{idx}".lower() in existing_set:
        idx += 1
    return f"{base}_COPY_{idx}"


def build_program_summary_html(summary: Dict[str, Any]) -> str:
    """Render a read-only HTML configuration review & version history summary."""
    status_label = escape(normalize_program_status_label(summary.get("program_status")))
    raw_status = (summary.get("program_status") or "").upper()
    badge_cls = {
        "DRAFT": "bg-info text-dark",
        "ACTIVE": "bg-success",
        "PAUSED": "bg-warning text-dark",
        "SUSPENDED": "bg-warning text-dark",
        "CLOSED": "bg-secondary",
        "COMPLETED": "bg-secondary",
    }.get(raw_status, "bg-light text-dark")

    mnemonic = escape(str(summary.get("program_mnemonic") or "-"))
    description = escape(str(summary.get("description") or "No description provided"))
    registry = escape(str(summary.get("target_registry") or "-"))
    enrol_freq = escape(str(summary.get("enrollment_frequency") or "-"))
    disb_freq = escape(str(summary.get("disbursement_frequency") or "-"))
    draft_saved = escape(str(summary.get("last_draft_saved_at") or "Not saved as draft"))

    benefit_codes: List[str] = summary.get("benefit_codes") or []
    eligibility_rules: List[str] = summary.get("eligibility_rules") or []
    entitlement_rules: List[str] = summary.get("entitlement_rules") or []
    enrol_stages: List[str] = summary.get("enrolment_stages") or []
    disb_stages: List[str] = summary.get("disbursement_stages") or []

    def _render_list(items: List[str], empty_text: str) -> str:
        if not items:
            return f"<div class='text-muted fst-italic'>{escape(empty_text)}</div>"
        lis = "".join(f"<li>{escape(str(item))}</li>" for item in items)
        return f"<ul class='mb-0 ps-3'>{lis}</ul>"

    created_by = escape(str(summary.get("create_uid") or "-"))
    created_on = escape(str(summary.get("create_date") or "-"))
    updated_by = escape(str(summary.get("write_uid") or "-"))
    updated_on = escape(str(summary.get("write_date") or "-"))
    enrol_cycles = int(summary.get("enrollment_cycle_count") or 0)
    disb_cycles = int(summary.get("disbursement_cycle_count") or 0)

    return (
        "<div class='g2p_program_summary_review p-2'>"
        "<div class='d-flex flex-wrap justify-content-between align-items-center mb-3 pb-2 border-bottom'>"
        f"<div><h5 class='mb-1'>{mnemonic}</h5><div class='text-muted small'>{description}</div></div>"
        f"<div class='text-end'><span class='badge {badge_cls} fs-6'>{status_label}</span>"
        f"<div class='text-muted small mt-1'>Last Draft Saved: {draft_saved}</div></div>"
        "</div>"
        "<div class='row g-3 mb-3'>"
        "<div class='col-md-4'><div class='border rounded p-2 h-100'>"
        "<div class='fw-semibold small text-uppercase text-muted mb-1'>Core Settings</div>"
        f"<div class='small'><strong>Registry:</strong> {registry}</div>"
        f"<div class='small'><strong>Enrolment Freq:</strong> {enrol_freq}</div>"
        f"<div class='small'><strong>Disbursement Freq:</strong> {disb_freq}</div>"
        f"<div class='small'><strong>Cycles (Enrol / Disb):</strong> {enrol_cycles} / {disb_cycles}</div>"
        "</div></div>"
        "<div class='col-md-4'><div class='border rounded p-2 h-100'>"
        f"<div class='fw-semibold small text-uppercase text-muted mb-1'>Benefit Codes ({len(benefit_codes)})</div>"
        f"{_render_list(benefit_codes, 'None configured')}"
        "</div></div>"
        "<div class='col-md-4'><div class='border rounded p-2 h-100'>"
        "<div class='fw-semibold small text-uppercase text-muted mb-1'>Audit &amp; Version Info</div>"
        f"<div class='small'><strong>Created By:</strong> {created_by}</div>"
        f"<div class='small'><strong>Created On:</strong> {created_on}</div>"
        f"<div class='small'><strong>Last Modified By:</strong> {updated_by}</div>"
        f"<div class='small'><strong>Last Modified On:</strong> {updated_on}</div>"
        "</div></div>"
        "</div>"
        "<div class='row g-3'>"
        "<div class='col-md-6'><div class='border rounded p-2 h-100'>"
        f"<div class='fw-semibold small text-uppercase text-muted mb-1'>Eligibility Rules ({len(eligibility_rules)})</div>"
        f"{_render_list(eligibility_rules, 'No eligibility rules defined')}"
        "</div></div>"
        "<div class='col-md-6'><div class='border rounded p-2 h-100'>"
        f"<div class='fw-semibold small text-uppercase text-muted mb-1'>Entitlement Rules ({len(entitlement_rules)})</div>"
        f"{_render_list(entitlement_rules, 'No entitlement rules defined')}"
        "</div></div>"
        "<div class='col-md-6'><div class='border rounded p-2 h-100'>"
        f"<div class='fw-semibold small text-uppercase text-muted mb-1'>Enrolment Workflow Stages ({len(enrol_stages)})</div>"
        f"{_render_list(enrol_stages, 'No enrolment stages defined')}"
        "</div></div>"
        "<div class='col-md-6'><div class='border rounded p-2 h-100'>"
        f"<div class='fw-semibold small text-uppercase text-muted mb-1'>Disbursement Workflow Stages ({len(disb_stages)})</div>"
        f"{_render_list(disb_stages, 'No disbursement stages defined')}"
        "</div></div>"
        "</div>"
        "</div>"
    )
