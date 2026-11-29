import ast
import json
from typing import Any, Dict, Iterable, List, Optional, Tuple, Union


def parse_batch_items(
    batch_disbursements_list: Iterable[Union[str, list, None]],
) -> Tuple[List[Dict[str, Any]], bool]:
    """Parse batch disbursement payloads into a flat list of item dicts.

    Returns (items, saw_any_payload).
    """
    batches = [b for b in batch_disbursements_list if b not in (None, "", [])]
    if not batches:
        return [], False

    items_out: List[Dict[str, Any]] = []
    saw_payload = False
    for raw in batches:
        parsed = raw
        if isinstance(raw, str):
            try:
                parsed = json.loads(raw)
            except (ValueError, TypeError):
                try:
                    parsed = ast.literal_eval(raw)
                except (ValueError, SyntaxError, TypeError):
                    continue
        if not isinstance(parsed, list):
            continue
        saw_payload = True
        for item in parsed:
            if isinstance(item, dict):
                items_out.append(item)
    return items_out, saw_payload


def compute_percentage(
    numerator: Optional[Union[int, float]],
    denominator: Optional[Union[int, float]],
) -> Optional[int]:
    """Compute whole-number percentage capped 0..100, or None when no valid counter."""
    if numerator is None or denominator is None:
        return None
    try:
        num = float(numerator)
        den = float(denominator)
    except (ValueError, TypeError):
        return None
    if den <= 0 or num < 0:
        return None
    pct = round((num * 100.0) / den)
    return max(0, min(100, int(pct)))


def format_workflow_status_label(status: Optional[str]) -> str:
    """Display-only mapping for workflow approval status."""
    if status == "PENDING":
        return "Approval pending"
    if status == "APPROVED":
        return "Approved"
    if status == "REJECTED":
        return "Rejected"
    return str(status or "")


def format_process_status_label(
    status: Optional[str],
    numerator: Optional[Union[int, float]] = None,
    denominator: Optional[Union[int, float]] = None,
) -> str:
    """Display-only mapping for background task process statuses."""
    norm = (status or "").strip().lower()
    if norm in ("pending", "processing"):
        pct = compute_percentage(numerator, denominator)
        if pct is not None and (numerator or 0) > 0:
            return f"Processing ({pct}%)"
        return "Processing"
    return str(status or "")


def _fmt_qty(val: float, unit: str) -> str:
    if abs(val - round(val)) < 1e-9:
        num_s = f"{int(round(val)):,}"
    else:
        num_s = f"{val:,.2f}"
    return f"{num_s} {unit}".strip() if unit else num_s


def compute_bank_details_summary(
    *,
    benefit_type: Optional[str],
    measurement_unit: Optional[str],
    envelopes: List[Dict[str, Any]],
    batch_payloads: Iterable[Union[str, list, None]],
    bridge_statuses: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Compute Bank Details tab values strictly from PBMS/bgtask + existing Bridge API data."""
    is_inkind = str(benefit_type or "").strip().upper() == "COMMODITY"
    if is_inkind:
        return {
            "is_inkind": True,
            "allocated_amount": "Not applicable (in-kind programme)",
            "selected_summary": "Not applicable (in-kind programme)",
            "unselected_summary": "Not applicable (in-kind programme)",
            "sent_summary": "Not applicable (in-kind programme)",
            "not_sent_summary": "Not applicable (in-kind programme)",
            "funds_available_status": "Not applicable (in-kind programme)",
            "funds_blocked_display": "N/A (in-kind)",
            "reconciled_summary": "Not applicable (in-kind programme)",
            "reversed_summary": "Not applicable (in-kind programme)",
            "notes": "In-kind (COMMODITY) programmes do not disburse bank funds.",
        }

    unit = str(measurement_unit or "").strip()
    if not unit or unit.isdigit():
        unit = "UGX"

    total_env_beneficiaries = sum(int(e.get("number_of_beneficiaries") or 0) for e in envelopes)
    total_env_qty = sum(float(e.get("total_disbursement_quantity") or 0) for e in envelopes)

    items, saw_payload = parse_batch_items(batch_payloads)
    selected_count = 0
    selected_amount = 0.0
    zero_entitlement_count = 0
    for it in items:
        qty = it.get("entitlement")
        if qty is None:
            qty = it.get("disbursement_quantity")
        try:
            q = float(qty or 0)
        except (ValueError, TypeError):
            q = 0.0
        if q > 0:
            selected_count += 1
            selected_amount += q
        else:
            zero_entitlement_count += 1

    if not saw_payload:
        selected_summary = "No batch data yet"
        unselected_summary = "No batch data yet"
    else:
        selected_summary = f"{selected_count} beneficiaries ({_fmt_qty(selected_amount, unit)})"
        other_unselected = max(0, total_env_beneficiaries - selected_count - zero_entitlement_count)
        total_unselected = zero_entitlement_count + other_unselected
        reasons = []
        if zero_entitlement_count:
            reasons.append(f"{zero_entitlement_count} zero entitlement")
        if other_unselected:
            reasons.append(f"{other_unselected} not in batch / other")
        reason_str = f" ({', '.join(reasons)})" if reasons else ""
        unselected_summary = f"{total_unselected} beneficiaries{reason_str}"

    if bridge_statuses:
        shipped = sum(int(s.get("number_of_disbursements_shipped") or 0) for s in bridge_statuses)
        reconciled = sum(int(s.get("number_of_disbursements_reconciled") or 0) for s in bridge_statuses)
        reversed_cnt = sum(int(s.get("number_of_disbursements_reversed") or 0) for s in bridge_statuses)
        avail_vals = [s.get("funds_available_with_bank") for s in bridge_statuses if s.get("funds_available_with_bank")]
        blocked_vals = [s.get("funds_blocked_with_bank") for s in bridge_statuses if s.get("funds_blocked_with_bank")]
        funds_avail = ", ".join(dict.fromkeys(avail_vals)) or "Not yet available"
        if all(b == "FUNDS_BLOCK_SUCCESS" for b in blocked_vals) and blocked_vals:
            blocked_disp = f"{_fmt_qty(total_env_qty, unit)} (equals declared total; bank amount not available to PBMS)"
        elif blocked_vals:
            blocked_disp = f"Not yet available ({', '.join(dict.fromkeys(blocked_vals))})"
        else:
            blocked_disp = "Not yet available"

        not_sent = max(0, selected_count - shipped) if saw_payload else 0
        if saw_payload and shipped == selected_count and selected_count > 0:
            sent_summary = f"{shipped} disbursements ({_fmt_qty(selected_amount, unit)})"
            not_sent_summary = "0 disbursements (0)"
        else:
            sent_summary = f"{shipped} disbursements (per-disbursement amount unavailable from Bridge API)"
            not_sent_summary = f"{not_sent} disbursements (per-disbursement amount/reason unavailable from Bridge API)"
        reconciled_summary = f"{reconciled} disbursements (per-disbursement amount unavailable from Bridge API)"
        reversed_summary = f"{reversed_cnt} disbursements (per-disbursement amount unavailable from Bridge API)"
    else:
        funds_avail = "Unavailable (Bridge status not fetched)"
        blocked_disp = "Unavailable (Bridge status not fetched)"
        sent_summary = "Unavailable (Bridge status not fetched)"
        not_sent_summary = "Unavailable (Bridge status not fetched)"
        reconciled_summary = "Unavailable (Bridge status not fetched)"
        reversed_summary = "Unavailable (Bridge status not fetched)"

    return {
        "is_inkind": False,
        "allocated_amount": _fmt_qty(total_env_qty, unit) if envelopes else "0",
        "selected_summary": selected_summary,
        "unselected_summary": unselected_summary,
        "sent_summary": sent_summary,
        "not_sent_summary": not_sent_summary,
        "funds_available_status": funds_avail,
        "funds_blocked_display": blocked_disp,
        "reconciled_summary": reconciled_summary,
        "reversed_summary": reversed_summary,
        "notes": (
            "Allocated amount reflects envelope total for this cycle (no programme budget field exists). "
            "Bridge get_disbursement_envelope_status returns aggregate counts only."
        ),
    }


def build_disbursement_list_rows(
    *,
    registrants: List[Dict[str, Any]],
    batch_payloads: Iterable[Union[str, list, None]],
    measurement_unit: Optional[str],
    benefit_type: Optional[str],
    benefit_code_mnemonic: Optional[str] = None,
    overall_dispatch_status: str = "queued",
    last_update: str = "",
    status_filter: str = "all",
    search_query: str = "",
) -> Tuple[List[Dict[str, Any]], Dict[str, int]]:
    """Build per-beneficiary Disbursement List rows without exposing bank account numbers."""
    is_inkind = str(benefit_type or "").strip().upper() == "COMMODITY"
    unit = str(measurement_unit or "").strip()
    if is_inkind:
        if not unit or unit.isdigit():
            unit = f"units ({benefit_code_mnemonic})" if benefit_code_mnemonic else "units"
    elif not unit or unit.isdigit():
        unit = "UGX"

    reg_by_id: Dict[str, Dict[str, Any]] = {}
    for r in registrants:
        rid = str(r.get("internal_record_id") or r.get("registrant_id") or r.get("functional_record_id") or "")
        if rid:
            reg_by_id[rid] = r

    items, _ = parse_batch_items(batch_payloads)
    ent_by_id: Dict[str, float] = {}
    for it in items:
        bid = str(it.get("beneficiary_id") or "")
        if not bid:
            continue
        qty = it.get("entitlement")
        if qty is None:
            qty = it.get("disbursement_quantity")
        try:
            ent_by_id[bid] = ent_by_id.get(bid, 0.0) + float(qty or 0)
        except (ValueError, TypeError):
            ent_by_id.setdefault(bid, 0.0)

    all_ids = list(dict.fromkeys(list(reg_by_id.keys()) + list(ent_by_id.keys())))
    rows: List[Dict[str, Any]] = []
    counts: Dict[str, int] = {}

    for bid in all_ids:
        reg = reg_by_id.get(bid, {})
        func_id = str(reg.get("functional_record_id") or bid)
        name = str(
            reg.get("record_name")
            or f"{reg.get('given_name', '')} {reg.get('last_name', '')}".strip()
            or "-"
        )
        ent = ent_by_id.get(bid, 0.0)
        if ent <= 0:
            status_code = "not_entitled"
            status_label = "Not entitled"
            reason = "Zero entitlement"
        elif overall_dispatch_status == "reconciled":
            status_code = "reconciled"
            status_label = "Reconciled (Overall only)"
            reason = "All envelope disbursements reconciled"
        elif overall_dispatch_status == "sent":
            status_code = "sent"
            status_label = "Sent to bank (Overall only)"
            reason = "Envelope shipped to bank (per-person status unavailable)"
        elif overall_dispatch_status == "failed":
            status_code = "failed"
            status_label = "Failed (Overall only)"
            reason = "Envelope/batch dispatch failed"
        else:
            status_code = "queued"
            status_label = "Queued (Overall only)"
            reason = "Pending bank dispatch (per-person status unavailable)"

        counts[status_label] = counts.get(status_label, 0) + 1
        rows.append(
            {
                "functional_id": func_id,
                "beneficiary_name": name,
                "entitlement_display": _fmt_qty(ent, unit),
                "status_code": status_code,
                "status_display": status_label,
                "reason_note": reason,
                "last_update_display": last_update or "-",
            }
        )

    q = (search_query or "").strip().lower()
    sf = (status_filter or "all").strip().lower()
    filtered = [
        row
        for row in rows
        if (sf in ("", "all") or row["status_code"] == sf)
        and (
            not q
            or q in row["functional_id"].lower()
            or q in row["beneficiary_name"].lower()
        )
    ]
    return filtered, counts
