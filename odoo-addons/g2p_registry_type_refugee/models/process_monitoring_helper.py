import html
import re
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional, Tuple, Union

from .cycle_tabs_and_status_helper import _fmt_qty, parse_batch_items

_CONN_ERR_TOKENS = (
    "connection",
    "timeout",
    "timed out",
    "refused",
    "unreachable",
    "name or service not known",
    "temporary failure",
    "operationalerror",
    "http",
    "url",
)

PII_FORBIDDEN_KEYS = frozenset(
    {
        "beneficiary_name",
        "record_name",
        "first_name",
        "last_name",
        "middle_name",
        "given_name",
        "phone",
        "phone_number",
        "phone_numbers",
        "household_phone",
        "mobile",
        "admin_mobile",
        "email",
        "emails",
        "admin_email",
        "account_number",
        "bank_account",
        "iban",
        "functional_record_id",
        "internal_record_id",
        "beneficiary_id",
    }
)


def classify_monitoring_failure(raw_error: Optional[str], stage_key: str = "") -> Optional[str]:
    """Classify a technical error into a plain-language category without leaking raw details."""
    if not raw_error:
        return None
    low = str(raw_error).lower()
    if any(tok in low for tok in _CONN_ERR_TOKENS):
        return "Temporary system connection problem"
    if "insufficient" in low or "funds" in low:
        return "Insufficient funds"
    if "eligib" in low or stage_key == "pbms_cycle":
        return "Eligibility check could not be completed"
    if "envelope" in low:
        return "Payment envelope could not be created"
    if "mapper" in low or "financial address" in low or "fa_" in low:
        return "Beneficiary financial address unresolved"
    if "geo" in low or "warehouse" in low or "agency" in low:
        return "Geo/warehouse/agency allocation incomplete"
    if "bank" in low or "reconcil" in low or "mt940" in low:
        return "Bank dispatch or reconciliation issue"
    return "Other issue (technical)"


def mask_account_number(account: Optional[str]) -> str:
    """Mask an account number to last 4 digits only."""
    if not account:
        return "Not configured"
    s = re.sub(r"\s+", "", str(account))
    if len(s) <= 4:
        return "****"
    return f"****{s[-4:]}"


def _format_age(ts_str: Optional[str], now: Optional[datetime] = None) -> str:
    if not ts_str:
        return "-"
    try:
        s = str(ts_str).strip().replace("Z", "+00:00")
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        ref = now or datetime.now(timezone.utc)
        if ref.tzinfo is None:
            ref = ref.replace(tzinfo=timezone.utc)
        secs = max(0, int((ref - dt).total_seconds()))
        if secs < 60:
            return f"{secs}s"
        if secs < 3600:
            return f"{secs // 60}m"
        if secs < 86400:
            return f"{secs // 3600}h {(secs % 3600) // 60}m"
        return f"{secs // 86400}d {(secs % 86400) // 3600}h"
    except Exception:
        return "-"


def assert_no_pii_in_payload(obj: Any, path: str = "") -> None:
    """Raise AssertionError if any forbidden PII key appears in a monitoring payload."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            kl = str(k).lower()
            if kl in PII_FORBIDDEN_KEYS:
                raise AssertionError(f"Forbidden PII key '{k}' at {path or 'root'}")
            assert_no_pii_in_payload(v, f"{path}.{k}" if path else str(k))
    elif isinstance(obj, (list, tuple)):
        for idx, item in enumerate(obj):
            assert_no_pii_in_payload(item, f"{path}[{idx}]")


def _status_badge(status: str) -> str:
    return {
        "Done": "success",
        "Processing": "info",
        "Waiting": "warning",
        "Needs attention": "danger",
        "Unavailable": "muted",
        "Not started": "muted",
    }.get(status, "muted")


def _map_pbms_stage_status(
    approval_status: str,
    elig_status: str,
    ent_status: str,
) -> str:
    if (approval_status or "").upper() == "REJECTED":
        return "Needs attention"
    if "failed" in (elig_status, ent_status):
        return "Needs attention"
    if elig_status == "complete" and ent_status == "complete":
        return "Done"
    if "processing" in (elig_status, ent_status):
        return "Processing"
    if (approval_status or "").upper() == "APPROVED" and (elig_status == "pending" or ent_status == "pending"):
        return "Waiting"
    return "Not started"


def _map_env_batch_status(env_status: str, batch_status: str, env_count: int) -> str:
    if "failed" in (env_status, batch_status):
        return "Needs attention"
    if env_status == "complete" and batch_status == "complete" and env_count > 0:
        return "Done"
    if "processing" in (env_status, batch_status):
        return "Processing"
    if env_status == "pending" or batch_status == "pending":
        return "Waiting"
    return "Not started"


def build_monitoring_payload(
    *,
    benefit_type: Optional[str],
    measurement_unit: Optional[str],
    cycle_meta: Dict[str, Any],
    envelopes: List[Dict[str, Any]],
    batch_payloads: Iterable[Union[str, list, None]],
    bridge_statuses: List[Dict[str, Any]],
    bridge_unavailable_reason: Optional[str] = None,
    sponsor_bank_info: Optional[Dict[str, Any]] = None,
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Build PII-free Monitoring tab payload for both CASH and COMMODITY cycles."""
    is_inkind = str(benefit_type or "").strip().upper() == "COMMODITY"
    unit = str(measurement_unit or "").strip()
    if is_inkind:
        if not unit or unit.isdigit():
            unit = "units"
    elif not unit or unit.isdigit():
        unit = "UGX"

    approval_status = str(cycle_meta.get("approval_status") or "").upper()
    elig_status = str(cycle_meta.get("eligibility_status") or "not_applicable").lower()
    ent_status = str(cycle_meta.get("entitlement_status") or "not_applicable").lower()
    env_status = str(cycle_meta.get("envelope_status") or "not_applicable").lower()
    batch_status = str(cycle_meta.get("batch_status") or "not_applicable").lower()

    registrants_count = int(cycle_meta.get("beneficiary_count") or 0)
    items, saw_payload = parse_batch_items(batch_payloads)
    entitled_count = 0
    entitled_qty = 0.0
    for it in items:
        q = it.get("entitlement")
        if q is None:
            q = it.get("disbursement_quantity")
        try:
            qf = float(q or 0)
        except (ValueError, TypeError):
            qf = 0.0
        if qf > 0:
            entitled_count += 1
            entitled_qty += qf

    declared_ben = sum(int(e.get("number_of_beneficiaries") or 0) for e in envelopes) or registrants_count
    declared_qty = sum(float(e.get("total_disbursement_quantity") or 0) for e in envelopes)
    if not declared_qty and saw_payload:
        declared_qty = entitled_qty

    failed_by_category: Dict[str, int] = {}
    for raw_err, skey in (
        (cycle_meta.get("eligibility_error"), "pbms_cycle"),
        (cycle_meta.get("entitlement_error"), "pbms_cycle"),
        (cycle_meta.get("envelope_error"), "envelope_batch"),
        (cycle_meta.get("batch_error"), "envelope_batch"),
    ):
        cat = classify_monitoring_failure(raw_err, skey)
        if cat:
            failed_by_category[cat] = failed_by_category.get(cat, 0) + 1

    last_pbms_ts = str(cycle_meta.get("last_update") or "-")

    # Stage 1: PBMS Cycle & Entitlements
    s1_status = _map_pbms_stage_status(approval_status, elig_status, ent_status)
    stage_pbms = {
        "key": "pbms_cycle",
        "title": "PBMS Cycle & Entitlements",
        "status": s1_status,
        "badge_tone": _status_badge(s1_status),
        "count_in": registrants_count,
        "count_out": entitled_count if saw_payload else int(cycle_meta.get("entitlement_count") or 0),
        "last_activity": last_pbms_ts,
        "oldest_pending_age": _format_age(last_pbms_ts, now) if s1_status in ("Waiting", "Processing") else "-",
        "next_step": "Create disbursement envelope" if s1_status == "Done" else "Complete eligibility & entitlement rules",
        "sent_fields": [
            {"name": "program_id (int)", "meaning": "Target programme identifier"},
            {"name": "disbursement_cycle_id (int)", "meaning": "Disbursement cycle identifier"},
            {"name": "entitlement_rule_id (int)", "meaning": "Rule defining quantity/amount"},
        ],
        "received_fields": [
            {"name": "eligibility_process_status (str)", "meaning": "Eligibility evaluation state"},
            {"name": "entitlement_process_status (str)", "meaning": "Entitlement calculation state"},
            {"name": "number_of_entitlements_processed (int)", "meaning": "Records evaluated"},
        ],
        "timeline": [
            f"Approval: {approval_status or 'PENDING'}",
            f"Eligibility: {elig_status} ({registrants_count} registrants)",
            f"Entitlements: {ent_status} ({entitled_count} entitled)",
        ],
    }

    # Stage 2: Envelope & Batch Dispatch (PBMS -> Bridge)
    s2_status = _map_env_batch_status(env_status, batch_status, len(envelopes))
    stage_env = {
        "key": "envelope_batch",
        "title": "Envelope & Batch Dispatch",
        "status": s2_status,
        "badge_tone": _status_badge(s2_status),
        "count_in": len(envelopes),
        "count_out": declared_ben if s2_status == "Done" else 0,
        "last_activity": last_pbms_ts,
        "oldest_pending_age": _format_age(last_pbms_ts, now) if s2_status in ("Waiting", "Processing") else "-",
        "next_step": (
            "Bridge geo resolution" if is_inkind else "Bridge SPAR mapping & bank checks"
        ) if s2_status == "Done" else "Publish envelope & disbursements to Bridge",
        "sent_fields": [
            {"name": "disbursement_envelope_id (str)", "meaning": "UUID envelope key"},
            {"name": "benefit_program_id (int)", "meaning": "Programme ID"},
            {"name": "benefit_code_id (int)", "meaning": "Benefit code ID"},
            {"name": "benefit_type (str)", "meaning": "CASH_DIGITAL or COMMODITY"},
            {"name": "number_of_beneficiaries (int)", "meaning": "Declared list size"},
            {"name": "total_disbursement_quantity (float)", "meaning": "Declared total quantity"},
            {"name": "disbursements[].beneficiary_id (str)", "meaning": "Registry internal UUID"},
        ],
        "received_fields": [
            {"name": "response_status (str)", "meaning": "Bridge API acknowledgement"},
            {"name": "number_of_beneficiaries_received (int)", "meaning": "Envelope rows stored by Bridge"},
            {"name": "number_of_disbursements_received (int)", "meaning": "Batch rows stored by Bridge"},
        ],
        "timeline": [
            f"Envelopes created: {len(envelopes)} ({_fmt_qty(declared_qty, unit)})",
            f"Batch dispatch status: {batch_status}",
        ],
    }

    cards: List[Dict[str, Any]] = [stage_pbms, stage_env]
    bridge_ok = bool(bridge_statuses) and not bridge_unavailable_reason

    if not is_inkind:
        # Cash Stage 3: Bridge & SPAR Mapping
        if bridge_unavailable_reason:
            s3_status = "Unavailable"
            s4_status = "Unavailable"
            s5_status = "Unavailable"
        else:
            avail_vals = [str(s.get("funds_available_with_bank") or "") for s in bridge_statuses]
            blocked_vals = [str(s.get("funds_blocked_with_bank") or "") for s in bridge_statuses]
            shipped = sum(int(s.get("number_of_disbursements_shipped") or 0) for s in bridge_statuses)
            reconciled = sum(int(s.get("number_of_disbursements_reconciled") or 0) for s in bridge_statuses)
            reversed_cnt = sum(int(s.get("number_of_disbursements_reversed") or 0) for s in bridge_statuses)

            for s in bridge_statuses:
                for err_k, sk in (
                    ("funds_available_latest_error_code", "bank"),
                    ("funds_blocked_latest_error_code", "bank"),
                ):
                    cat = classify_monitoring_failure(s.get(err_k), sk)
                    if cat:
                        failed_by_category[cat] = failed_by_category.get(cat, 0) + 1

            # SPAR mapping status inferred from Bridge progress (aggregate SPAR endpoint proposed)
            if any("ERROR" in v for v in avail_vals + blocked_vals):
                s3_status = "Needs attention"
            elif any(v == "FUNDS_AVAILABLE" for v in avail_vals) or shipped > 0:
                s3_status = "Done"
            elif s2_status == "Done":
                s3_status = "Waiting"
            else:
                s3_status = "Not started"

            # Bank Checks & Payment
            if any("ERROR" in v or "FAILED" in v for v in avail_vals + blocked_vals):
                s4_status = "Needs attention"
            elif shipped > 0 or any(v == "FUNDS_BLOCK_SUCCESS" for v in blocked_vals):
                s4_status = "Done" if shipped > 0 else "Processing"
            elif any(v == "PENDING_CHECK" for v in avail_vals + blocked_vals):
                s4_status = "Waiting"
            else:
                s4_status = "Not started"

            # Reconciliation & End Report
            if reversed_cnt > 0:
                s5_status = "Needs attention"
            elif reconciled > 0:
                s5_status = "Done"
            elif shipped > 0:
                s5_status = "Waiting"
            else:
                s5_status = "Not started"

        avail_ts = next((s.get("funds_available_latest_timestamp") for s in bridge_statuses if s.get("funds_available_latest_timestamp")), None)
        blocked_ts = next((s.get("funds_blocked_latest_timestamp") for s in bridge_statuses if s.get("funds_blocked_latest_timestamp")), None)

        cards.append(
            {
                "key": "bridge_spar",
                "title": "Bridge & SPAR Mapping",
                "status": s3_status,
                "badge_tone": _status_badge(s3_status),
                "count_in": declared_ben,
                "count_out": entitled_count if s3_status == "Done" else 0,
                "last_activity": str(avail_ts or "-"),
                "oldest_pending_age": _format_age(avail_ts, now) if s3_status == "Waiting" else "-",
                "next_step": "Bank funds check & block" if s3_status == "Done" else "SPAR mapper resolution",
                "unavailable_reason": bridge_unavailable_reason or "Per-beneficiary SPAR counts require Bridge aggregate endpoint (not yet enabled)",
                "sent_fields": [
                    {"name": "resolve_request.id (str)", "meaning": "Beneficiary ID sent to SPAR /mapper/resolve"},
                    {"name": "fa_resolution_status (str)", "meaning": "Bridge mapper resolution state"},
                ],
                "received_fields": [
                    {"name": "fa (str)", "meaning": "Resolved financial address token"},
                    {"name": "fa_resolution_timestamp (datetime)", "meaning": "Completion timestamp"},
                ],
                "timeline": [
                    "Bridge calls SPAR /mapper/resolve for batch beneficiaries",
                    f"Unavailable detail: {bridge_unavailable_reason}" if bridge_unavailable_reason else "Aggregate SPAR counts inferred from Bridge progression",
                ],
            }
        )

        sb = sponsor_bank_info or {}
        bank_box = {
            "applicable": True,
            "bank_name": sb.get("bank_name") or "Configured Sponsor Bank",
            "masked_account": mask_account_number(sb.get("account_number")),
            "currency": unit,
        }
        shipped_total = sum(int(s.get("number_of_disbursements_shipped") or 0) for s in bridge_statuses) if bridge_ok else 0
        reconciled_total = sum(int(s.get("number_of_disbursements_reconciled") or 0) for s in bridge_statuses) if bridge_ok else 0
        reversed_total = sum(int(s.get("number_of_disbursements_reversed") or 0) for s in bridge_statuses) if bridge_ok else 0

        cards.append(
            {
                "key": "bank_payment",
                "title": "Bank Checks & Payment",
                "status": s4_status,
                "badge_tone": _status_badge(s4_status),
                "count_in": entitled_count,
                "count_out": shipped_total,
                "last_activity": str(blocked_ts or avail_ts or "-"),
                "oldest_pending_age": _format_age(blocked_ts or avail_ts, now) if s4_status in ("Waiting", "Processing") else "-",
                "next_step": "MT940 bank statement reconciliation" if s4_status == "Done" else "Check/block/initiate payment at bank",
                "unavailable_reason": bridge_unavailable_reason,
                "bank_summary": bank_box,
                "sent_fields": [
                    {"name": "program_account_number (str)", "meaning": "Sponsor bank treasury account"},
                    {"name": "total_funds_needed (float)", "meaning": "Envelope funds to check/block"},
                    {"name": "payment_payloads[] (list)", "meaning": "Payment instructions to /initiate_payment"},
                ],
                "received_fields": [
                    {"name": "funds_available_with_bank (str)", "meaning": "FUNDS_AVAILABLE / PENDING_CHECK"},
                    {"name": "funds_blocked_with_bank (str)", "meaning": "FUNDS_BLOCK_SUCCESS / reference"},
                    {"name": "number_of_disbursements_shipped (int)", "meaning": "Dispatched to sponsor bank"},
                ],
                "timeline": [
                    f"Funds available: {', '.join(dict.fromkeys(str(s.get('funds_available_with_bank') or '-') for s in bridge_statuses)) if bridge_ok else 'Unavailable'}",
                    f"Funds blocked: {', '.join(dict.fromkeys(str(s.get('funds_blocked_with_bank') or '-') for s in bridge_statuses)) if bridge_ok else 'Unavailable'}",
                    f"Shipped to bank: {shipped_total}",
                ],
            }
        )

        cards.append(
            {
                "key": "reconciliation",
                "title": "Reconciliation & End Report",
                "status": s5_status,
                "badge_tone": _status_badge(s5_status),
                "count_in": shipped_total,
                "count_out": reconciled_total,
                "last_activity": str(blocked_ts or "-"),
                "oldest_pending_age": "-",
                "next_step": "Cycle complete" if s5_status == "Done" else "Await MT940 statement from bank",
                "unavailable_reason": bridge_unavailable_reason,
                "sent_fields": [
                    {"name": "statement_lob (MT940)", "meaning": "Bank statement uploaded to /account_statement"},
                ],
                "received_fields": [
                    {"name": "number_of_disbursements_reconciled (int)", "meaning": "Matched settled transactions"},
                    {"name": "number_of_disbursements_reversed (int)", "meaning": "Reversed/failed transactions"},
                ],
                "timeline": [
                    f"Reconciled: {reconciled_total}",
                    f"Reversed: {reversed_total}",
                ],
            }
        )

        end_report = {
            "is_inkind": False,
            "people_entitled": entitled_count,
            "declared_count": declared_ben,
            "shipped_or_allocated_count": shipped_total,
            "paid_or_reconciled_count": reconciled_total,
            "failed_by_category": failed_by_category,
            "quantity_display": _fmt_qty(declared_qty, unit),
        }
    else:
        # In-kind stages: Geo Resolution -> Warehouse & Agency Allocation -> Notifications -> Delivery & POD
        wh_alloc = sum(int(s.get("no_of_warehouses_allocated") or 0) for s in bridge_statuses) if bridge_ok else 0
        ag_alloc = sum(int(s.get("no_of_agencies_allocated") or 0) for s in bridge_statuses) if bridge_ok else 0
        wh_notified = sum(int(s.get("no_of_warehouses_notified") or 0) for s in bridge_statuses) if bridge_ok else 0
        ag_notified = sum(int(s.get("no_of_agencies_notified") or 0) for s in bridge_statuses) if bridge_ok else 0
        ben_notified = sum(int(s.get("no_of_beneficiaries_notified") or 0) for s in bridge_statuses) if bridge_ok else 0
        pods_received = sum(int(s.get("no_of_pods_received") or 0) for s in bridge_statuses) if bridge_ok else 0
        geo_rows_count = sum(len(s.get("disbursement_batch_control_geos") or []) for s in bridge_statuses) if bridge_ok else 0

        if bridge_unavailable_reason:
            g_status = w_status = n_status = p_status = "Unavailable"
        else:
            g_status = "Done" if geo_rows_count > 0 else ("Waiting" if s2_status == "Done" else "Not started")
            w_status = "Done" if (wh_alloc > 0 and ag_alloc > 0) else ("Processing" if wh_alloc > 0 else ("Waiting" if g_status == "Done" else "Not started"))
            n_status = "Done" if (wh_notified > 0 or ag_notified > 0 or ben_notified > 0) else ("Waiting" if w_status == "Done" else "Not started")
            p_status = "Done" if pods_received > 0 else ("Waiting" if w_status == "Done" else "Not started")

        cards.extend(
            [
                {
                    "key": "geo_resolution",
                    "title": "Geo Resolution",
                    "status": g_status,
                    "badge_tone": _status_badge(g_status),
                    "count_in": declared_ben,
                    "count_out": geo_rows_count,
                    "last_activity": last_pbms_ts,
                    "oldest_pending_age": _format_age(last_pbms_ts, now) if g_status == "Waiting" else "-",
                    "next_step": "Warehouse & agency allocation" if g_status == "Done" else "Resolve settlements to PBMS areas",
                    "unavailable_reason": bridge_unavailable_reason,
                    "sent_fields": [
                        {"name": "disbursements[].beneficiary_id (str)", "meaning": "Registry internal ID"},
                        {"name": "target_registry (str)", "meaning": "Registry key ('refugees')"},
                    ],
                    "received_fields": [
                        {"name": "administrative_zone_id_large (int)", "meaning": "PBMS region ID"},
                        {"name": "administrative_zone_id_small (int)", "meaning": "PBMS settlement/area ID"},
                        {"name": "disbursement_batch_control_geos[] (list)", "meaning": "Aggregated geo groups"},
                    ],
                    "timeline": [
                        f"Geo groups resolved: {geo_rows_count} areas",
                    ],
                },
                {
                    "key": "warehouse_agency",
                    "title": "Warehouse & Agency Allocation",
                    "status": w_status,
                    "badge_tone": _status_badge(w_status),
                    "count_in": geo_rows_count,
                    "count_out": ag_alloc,
                    "last_activity": last_pbms_ts,
                    "oldest_pending_age": _format_age(last_pbms_ts, now) if w_status == "Waiting" else "-",
                    "next_step": "Notifications & physical distribution" if w_status == "Done" else "Allocate PBMS warehouses & agencies",
                    "unavailable_reason": bridge_unavailable_reason,
                    "bank_summary": {"applicable": False, "note": "Not applicable (in-kind)"},
                    "sent_fields": [
                        {"name": "benefit_program_id (int)", "meaning": "Programme ID"},
                        {"name": "benefit_code_id (int)", "meaning": "Commodity benefit code ID"},
                        {"name": "administrative_zone_id_large/small (int)", "meaning": "Target areas"},
                    ],
                    "received_fields": [
                        {"name": "no_of_warehouses_allocated (int)", "meaning": "Distinct warehouses assigned"},
                        {"name": "no_of_agencies_allocated (int)", "meaning": "Distinct agencies assigned"},
                    ],
                    "timeline": [
                        f"Warehouses allocated: {wh_alloc}",
                        f"Agencies allocated: {ag_alloc}",
                    ],
                },
                {
                    "key": "notifications",
                    "title": "Notifications",
                    "status": n_status,
                    "badge_tone": _status_badge(n_status),
                    "count_in": wh_alloc + ag_alloc,
                    "count_out": wh_notified + ag_notified + ben_notified,
                    "last_activity": last_pbms_ts,
                    "oldest_pending_age": "-",
                    "next_step": "Physical delivery & POD" if n_status == "Done" else "Notify warehouses, agencies & beneficiaries",
                    "unavailable_reason": bridge_unavailable_reason,
                    "sent_fields": [
                        {"name": "notification_type (str)", "meaning": "WAREHOUSE / AGENCY / BENEFICIARY"},
                        {"name": "payload (dict)", "meaning": "Kit counts and area assignment"},
                    ],
                    "received_fields": [
                        {"name": "no_of_warehouses_notified (int)", "meaning": "Warehouses marked notified"},
                        {"name": "no_of_agencies_notified (int)", "meaning": "Agencies marked notified"},
                        {"name": "no_of_beneficiaries_notified (int)", "meaning": "Beneficiaries marked notified"},
                    ],
                    "timeline": [
                        f"Warehouses: {wh_notified}, Agencies: {ag_notified}, Beneficiaries: {ben_notified} (demo notifications suppressed)",
                    ],
                },
                {
                    "key": "delivery_pod",
                    "title": "Delivery & POD",
                    "status": p_status,
                    "badge_tone": _status_badge(p_status),
                    "count_in": entitled_count,
                    "count_out": pods_received,
                    "last_activity": "-",
                    "oldest_pending_age": "-",
                    "next_step": "Await proof of delivery (POD) confirmation",
                    "unavailable_reason": bridge_unavailable_reason,
                    "sent_fields": [
                        {"name": "pod_confirmation (future)", "meaning": "Agency/beneficiary delivery confirmation"},
                    ],
                    "received_fields": [
                        {"name": "no_of_pods_received (int|null)", "meaning": "Currently null in Bridge API"},
                    ],
                    "timeline": [
                        f"PODs received: {pods_received} (no POD webhook configured in demo)",
                    ],
                },
            ]
        )

        end_report = {
            "is_inkind": True,
            "people_entitled": entitled_count,
            "declared_count": declared_ben,
            "shipped_or_allocated_count": ag_alloc,
            "paid_or_reconciled_count": pods_received,
            "failed_by_category": failed_by_category,
            "quantity_display": _fmt_qty(declared_qty, unit),
        }

    payload = {
        "cycle_id": cycle_meta.get("cycle_id"),
        "is_inkind": is_inkind,
        "unit": unit,
        "last_updated": cycle_meta.get("refreshed_at") or last_pbms_ts,
        "bridge_unavailable_reason": bridge_unavailable_reason,
        "cards": cards,
        "end_report": end_report,
    }
    assert_no_pii_in_payload(payload)
    return payload


def render_monitoring_html(payload: Dict[str, Any]) -> str:
    """Render responsive Monitoring pipeline HTML fitting 1440x800 and 1848x930 without horizontal scroll."""
    esc = html.escape
    cards = payload.get("cards") or []
    end = payload.get("end_report") or {}
    tone_styles = {
        "success": "background:#dcfce7;color:#15803d;border:1px solid #86efac;",
        "info": "background:#dbeafe;color:#1d4ed8;border:1px solid #93c5fd;",
        "warning": "background:#fef3c7;color:#b45309;border:1px solid #fcd34d;",
        "danger": "background:#fee2e2;color:#b91c1c;border:1px solid #fca5a5;",
        "muted": "background:#f1f5f9;color:#475569;border:1px solid #cbd5e1;",
    }

    card_html: List[str] = []
    for idx, c in enumerate(cards):
        tstyle = tone_styles.get(c.get("badge_tone") or "muted", tone_styles["muted"])
        sent_li = "".join(
            f"<li><code>{esc(str(f['name']))}</code>: {esc(str(f['meaning']))}</li>"
            for f in (c.get("sent_fields") or [])
        )
        recv_li = "".join(
            f"<li><code>{esc(str(f['name']))}</code>: {esc(str(f['meaning']))}</li>"
            for f in (c.get("received_fields") or [])
        )
        tl_li = "".join(f"<li>{esc(str(t))}</li>" for t in (c.get("timeline") or []))
        unavail = ""
        if c.get("unavailable_reason"):
            unavail = (
                f"<div style='margin-top:6px;padding:4px 8px;background:#f8fafc;border-left:3px solid #94a3b8;"
                f"font-size:11px;color:#475569;'>Note: {esc(str(c['unavailable_reason']))}</div>"
            )
        bank_block = ""
        bs = c.get("bank_summary")
        if bs:
            if bs.get("applicable"):
                bank_block = (
                    f"<div style='margin-top:6px;padding:6px 8px;background:#f8fafc;border-radius:4px;font-size:12px;'>"
                    f"<strong>Bank:</strong> {esc(str(bs.get('bank_name')))} | "
                    f"<strong>Acct:</strong> {esc(str(bs.get('masked_account')))} | "
                    f"<strong>Currency:</strong> {esc(str(bs.get('currency')))}</div>"
                )
            else:
                bank_block = (
                    f"<div style='margin-top:6px;padding:6px 8px;background:#f8fafc;border-radius:4px;font-size:12px;color:#64748b;'>"
                    f"{esc(str(bs.get('note') or 'Not applicable (in-kind)'))}</div>"
                )

        arrow = "<div class='pm-arrow' aria-hidden='true'>&#8594;</div>" if idx < len(cards) - 1 else ""
        card_html.append(
            f"<div class='pm-card'>"
            f"  <div class='pm-card-head'>"
            f"    <span class='pm-card-title'>{esc(str(c.get('title')))}</span>"
            f"    <span class='pm-badge' style='{tstyle}'>{esc(str(c.get('status')))}</span>"
            f"  </div>"
            f"  <div class='pm-metrics'>"
            f"    <span>In: <strong>{esc(str(c.get('count_in')))}</strong></span>"
            f"    <span>Out: <strong>{esc(str(c.get('count_out')))}</strong></span>"
            f"    <span>Oldest pending: <strong>{esc(str(c.get('oldest_pending_age')))}</strong></span>"
            f"  </div>"
            f"  <div class='pm-meta'>Last activity: {esc(str(c.get('last_activity')))}</div>"
            f"  <div class='pm-meta'>Next: {esc(str(c.get('next_step')))}</div>"
            f"  {bank_block}{unavail}"
            f"  <details class='pm-details'>"
            f"    <summary>Data contract &amp; timeline</summary>"
            f"    <div class='pm-contract'>"
            f"      <div><strong>SENT</strong><ul>{sent_li}</ul></div>"
            f"      <div><strong>RECEIVED</strong><ul>{recv_li}</ul></div>"
            f"      <div><strong>TIMELINE</strong><ul>{tl_li}</ul></div>"
            f"    </div>"
            f"  </details>"
            f"</div>{arrow}"
        )

    failures = end.get("failed_by_category") or {}
    fail_str = ", ".join(f"{esc(k)}: {v}" for k, v in failures.items()) if failures else "None"
    ship_label = "Agencies Allocated" if end.get("is_inkind") else "Shipped to Bank"
    paid_label = "PODs Received" if end.get("is_inkind") else "Reconciled"

    return (
        "<div class='pm-root' data-pm-root='1'>"
        "  <style>"
        "    .pm-root{font-family:inherit;max-width:100%;box-sizing:border-box;overflow-x:hidden;}"
        "    .pm-toolbar{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:8px;margin-bottom:12px;padding:8px 12px;background:#f8fafc;border:1px solid #e2e8f0;border-radius:6px;}"
        "    .pm-pipeline{display:flex;flex-wrap:wrap;align-items:stretch;gap:8px;width:100%;box-sizing:border-box;}"
        "    .pm-card{flex:1 1 240px;min-width:220px;max-width:100%;background:#fff;border:1px solid #e2e8f0;border-radius:8px;padding:12px;box-sizing:border-box;display:flex;flex-direction:column;gap:4px;}"
        "    .pm-arrow{display:flex;align-items:center;font-size:18px;color:#64748b;padding:0 2px;}"
        "    .pm-card-head{display:flex;justify-content:space-between;align-items:flex-start;gap:6px;}"
        "    .pm-card-title{font-weight:600;font-size:13px;color:#0f172a;}"
        "    .pm-badge{font-size:11px;font-weight:600;padding:2px 8px;border-radius:999px;white-space:nowrap;}"
        "    .pm-metrics{display:flex;flex-wrap:wrap;gap:10px;font-size:12px;color:#334155;margin-top:4px;}"
        "    .pm-meta{font-size:11px;color:#64748b;word-break:break-word;}"
        "    .pm-details{margin-top:6px;font-size:11px;color:#334155;}"
        "    .pm-details summary{cursor:pointer;color:#1d4ed8;font-weight:500;}"
        "    .pm-contract{margin-top:6px;padding:6px 8px;background:#f8fafc;border-radius:4px;max-height:200px;overflow:auto;}"
        "    .pm-contract ul{margin:2px 0 6px 16px;padding:0;}"
        "    .pm-end{margin-top:14px;padding:12px;background:#f8fafc;border:1px solid #cbd5e1;border-radius:8px;}"
        "    .pm-end-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:10px;margin-top:8px;}"
        "    .pm-kpi{background:#fff;border:1px solid #e2e8f0;border-radius:6px;padding:8px 10px;}"
        "    .pm-kpi-label{font-size:11px;color:#64748b;}"
        "    .pm-kpi-val{font-size:15px;font-weight:700;color:#0f172a;}"
        "    @media(max-width:1100px){.pm-arrow{display:none;}}"
        "  </style>"
        "  <div class='pm-toolbar'>"
        f"    <div><strong>Process Monitoring</strong> &middot; Mode: <span>{'In-Kind (COMMODITY)' if payload.get('is_inkind') else 'Cash (CASH_DIGITAL)'}</span></div>"
        f"    <div style='font-size:12px;color:#475569;'>Last updated: <span class='pm-last-updated'>{esc(str(payload.get('last_updated') or '-'))}</span> &middot; Auto-refresh 10s (paused when hidden)</div>"
        "  </div>"
        f"  <div class='pm-pipeline'>{''.join(card_html)}</div>"
        "  <div class='pm-end'>"
        "    <div style='font-weight:600;font-size:13px;color:#0f172a;'>End Report</div>"
        "    <div class='pm-end-grid'>"
        f"      <div class='pm-kpi'><div class='pm-kpi-label'>People Entitled</div><div class='pm-kpi-val'>{esc(str(end.get('people_entitled', 0)))}</div></div>"
        f"      <div class='pm-kpi'><div class='pm-kpi-label'>Declared to Bridge</div><div class='pm-kpi-val'>{esc(str(end.get('declared_count', 0)))}</div></div>"
        f"      <div class='pm-kpi'><div class='pm-kpi-label'>{ship_label}</div><div class='pm-kpi-val'>{esc(str(end.get('shipped_or_allocated_count', 0)))}</div></div>"
        f"      <div class='pm-kpi'><div class='pm-kpi-label'>{paid_label}</div><div class='pm-kpi-val'>{esc(str(end.get('paid_or_reconciled_count', 0)))}</div></div>"
        f"      <div class='pm-kpi'><div class='pm-kpi-label'>Total Quantity</div><div class='pm-kpi-val'>{esc(str(end.get('quantity_display', '-')))}</div></div>"
        f"      <div class='pm-kpi'><div class='pm-kpi-label'>Failures (classified)</div><div class='pm-kpi-val' style='font-size:12px;'>{fail_str}</div></div>"
        "    </div>"
        "  </div>"
        "</div>"
    )
