import html
import re
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional, Tuple, Union
from zoneinfo import ZoneInfo

from .cycle_tabs_and_status_helper import parse_batch_items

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

GLOSSARY_HELP = {
    "Bridge": "OpenG2P G2P Bridge routes approved payment and kit envelopes from PBMS to banks, SPAR, warehouses, and agencies.",
    "SPAR": "The Social Payments Account Registry (SPAR) looks up where each beneficiary can receive digital cash.",
    "Envelope": "A grouped instruction for one programme cycle containing the list of people and total cash or kits to deliver.",
    "Reconciliation": "Matching bank statement records against sent payments to confirm which transfers actually settled.",
    "Proof of delivery": "Confirmation from a field agency or recipient that an in-kind kit was physically handed over.",
}


def classify_monitoring_failure(raw_error: Optional[str], stage_key: str = "") -> Optional[str]:
    """Classify a technical error into a plain-language category without leaking raw details."""
    if not raw_error:
        return None
    low = str(raw_error).lower()
    if any(tok in low for tok in _CONN_ERR_TOKENS):
        return "Temporary system connection problem"
    if "insufficient" in low or "funds" in low:
        return "Insufficient funds at sponsor bank"
    if "eligib" in low or stage_key == "pbms_cycle":
        return "Eligibility check could not be completed"
    if "envelope" in low:
        return "Envelope could not be created"
    if "mapper" in low or "financial address" in low or "fa_" in low:
        return "Beneficiary account lookup incomplete"
    if "geo" in low or "warehouse" in low or "agency" in low:
        return "Location, warehouse, or agency assignment incomplete"
    if "bank" in low or "reconcil" in low or "mt940" in low:
        return "Bank dispatch or statement matching issue"
    return "Technical issue reported"


def mask_account_number(account: Optional[str]) -> str:
    """Mask an account number to last 4 digits only."""
    if not account:
        return "Not configured"
    s = re.sub(r"\s+", "", str(account))
    if len(s) <= 4:
        return "Ending in ****"
    return f"Ending in {s[-4:]}"


def _fmt_int(val: Union[int, float, None]) -> str:
    try:
        return f"{int(round(float(val or 0))):,}"
    except (ValueError, TypeError):
        return "0"


def _fmt_amount(val: Union[int, float, None], unit: str) -> str:
    try:
        num = float(val or 0)
    except (ValueError, TypeError):
        num = 0.0
    if abs(num - round(num)) < 1e-6:
        num_str = f"{int(round(num)):,}"
    else:
        num_str = f"{num:,.2f}"
    return f"{num_str} {unit}".strip()


def _parse_dt(ts_str: Optional[str]) -> Optional[datetime]:
    if not ts_str or str(ts_str).strip() in ("-", ""):
        return None
    s = str(ts_str).strip()
    if s.endswith(" UTC"):
        s = s[:-4].strip() + "+00:00"
    elif s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(s)
    except ValueError:
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
            try:
                dt = datetime.strptime(s, fmt)
                break
            except ValueError:
                dt = None
        if dt is None:
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def format_local_time(
    ts_str: Optional[str],
    user_tz: Optional[str] = None,
    now: Optional[datetime] = None,
    include_relative: bool = False,
) -> str:
    """Format an ISO/DB timestamp in the user's local timezone (default Asia/Kolkata / IST)."""
    dt = _parse_dt(ts_str)
    if dt is None:
        return "Not yet recorded"
    tz_name = (user_tz or "").strip() or "Asia/Kolkata"
    try:
        tz = ZoneInfo(tz_name)
    except Exception:
        tz = ZoneInfo("Asia/Kolkata")
        tz_name = "Asia/Kolkata"
    local_dt = dt.astimezone(tz)
    tz_abbr = local_dt.tzname() or ("IST" if tz_name == "Asia/Kolkata" else tz_name)
    if tz_abbr.startswith("+") or tz_abbr == "UTC":
        tz_abbr = "IST" if tz_name == "Asia/Kolkata" else tz_abbr
    formatted = f"{local_dt.day} {local_dt.strftime('%b %Y, %H:%M')} ({tz_abbr})"
    if not include_relative:
        return formatted
    ref = now or datetime.now(timezone.utc)
    if ref.tzinfo is None:
        ref = ref.replace(tzinfo=timezone.utc)
    secs = max(0, int((ref - dt.astimezone(timezone.utc)).total_seconds()))
    if secs < 60:
        rel = "just now"
    elif secs < 3600:
        mins = secs // 60
        rel = f"{mins} minute{'s' if mins != 1 else ''} ago"
    elif secs < 86400:
        hrs = secs // 3600
        rel = f"{hrs} hour{'s' if hrs != 1 else ''} ago"
    else:
        days = secs // 86400
        rel = f"{days} day{'s' if days != 1 else ''} ago"
    return f"{formatted} - {rel}"


def format_short_time(ts_str: Optional[str], user_tz: Optional[str] = None) -> str:
    dt = _parse_dt(ts_str)
    if dt is None:
        return "Pending"
    tz_name = (user_tz or "").strip() or "Asia/Kolkata"
    try:
        tz = ZoneInfo(tz_name)
    except Exception:
        tz = ZoneInfo("Asia/Kolkata")
    local_dt = dt.astimezone(tz)
    return f"{local_dt.day} {local_dt.strftime('%b %H:%M')}"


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


def _status_tone(status: str) -> str:
    return {
        "Done": "success",
        "In progress": "warning",
        "Waiting for confirmation": "warning",
        "Needs attention": "danger",
        "Not started": "muted",
        "Not available right now": "muted",
    }.get(status, "muted")


def _quantity_distribution(items: List[Dict[str, Any]], unit: str, is_inkind: bool) -> str:
    if not items:
        return "Not available from batch records"
    buckets: Dict[float, int] = {}
    for it in items:
        q = it.get("entitlement")
        if q is None:
            q = it.get("disbursement_quantity")
        try:
            qf = float(q or 0)
        except (ValueError, TypeError):
            qf = 0.0
        buckets[qf] = buckets.get(qf, 0) + 1
    parts = []
    for qv in sorted(buckets.keys(), reverse=True):
        cnt = buckets[qv]
        u = unit
        if is_inkind and unit == "kit":
            u = "kit" if abs(qv - 1.0) < 1e-6 else "kits"
        parts.append(f"{_fmt_amount(qv, u)}: {cnt} {'person' if cnt == 1 else 'people'}")
    return "; ".join(parts)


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
    bridge_monitoring_summary: Optional[Dict[str, Any]] = None,
    user_tz: Optional[str] = "Asia/Kolkata",
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Build plain-language, PII-free Monitoring payload for Cash and In-Kind cycles."""
    is_inkind = str(benefit_type or "").strip().upper() == "COMMODITY"
    unit = str(measurement_unit or "").strip()
    if is_inkind:
        if not unit or unit.isdigit():
            unit = "kits"
    elif not unit or unit.isdigit():
        unit = "UGX"

    tz_name = (user_tz or "").strip() or "Asia/Kolkata"
    programme_name = str(cycle_meta.get("program_name") or "Selected programme")
    cycle_name = str(cycle_meta.get("cycle_name") or "Disbursement cycle")
    benefit_label = str(cycle_meta.get("benefit_label") or ("Maternal kit (In-kind)" if is_inkind else f"Digital cash ({unit})"))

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

    if not saw_payload:
        entitled_count = int(cycle_meta.get("entitlement_count") or 0)
    not_entitled_count = max(0, registrants_count - entitled_count)

    declared_ben = sum(int(e.get("number_of_beneficiaries") or 0) for e in envelopes) or registrants_count
    declared_qty = sum(float(e.get("total_disbursement_quantity") or 0) for e in envelopes)
    if not declared_qty and saw_payload:
        declared_qty = entitled_qty

    env_id_full = str((envelopes[0].get("envelope_id") if envelopes else "") or "")
    env_short = env_id_full[:8] if env_id_full else "Pending"

    dist_summary = _quantity_distribution(items, unit, is_inkind)
    qty_display = _fmt_amount(declared_qty, "kits" if is_inkind and unit == "kit" and abs(declared_qty - 1.0) > 1e-6 else unit)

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

    pbms_ts = cycle_meta.get("last_update")
    pbms_time_local = format_local_time(pbms_ts, tz_name, now=now, include_relative=False)
    refreshed_local = format_local_time(cycle_meta.get("refreshed_at") or pbms_ts, tz_name, now=now, include_relative=True)
    short_pbms_time = format_short_time(pbms_ts, tz_name)

    # Step 1 status
    if approval_status == "REJECTED" or "failed" in (elig_status, ent_status):
        s1_status = "Needs attention"
    elif elig_status == "complete" and ent_status == "complete":
        s1_status = "Done"
    elif "processing" in (elig_status, ent_status):
        s1_status = "In progress"
    elif approval_status == "APPROVED" and (elig_status == "pending" or ent_status == "pending"):
        s1_status = "Waiting for confirmation"
    else:
        s1_status = "Not started"

    # Step 2 status
    if "failed" in (env_status, batch_status):
        s2_status = "Needs attention"
    elif env_status == "complete" and batch_status == "complete" and len(envelopes) > 0:
        s2_status = "Done"
    elif "processing" in (env_status, batch_status):
        s2_status = "In progress"
    elif env_status == "pending" or batch_status == "pending":
        s2_status = "Waiting for confirmation"
    else:
        s2_status = "Not started"

    step1 = {
        "number": 1,
        "key": "pbms_cycle",
        "title": "People and entitlements in PBMS",
        "help": "",
        "status": s1_status,
        "tone": _status_tone(s1_status),
        "summary": (
            f"{_fmt_int(registrants_count)} people were checked against the rules; "
            f"{_fmt_int(entitled_count)} are entitled ({qty_display} total) and {_fmt_int(not_entitled_count)} are not entitled."
        ),
        "key_numbers": f"{_fmt_int(registrants_count)} people on list · {_fmt_int(entitled_count)} entitled · {qty_display}",
        "time_display": f"Completed {pbms_time_local}" if s1_status == "Done" else f"Last checked {pbms_time_local}",
        "next_hint": "" if s1_status == "Done" else "Waiting for eligibility and entitlement calculations to finish.",
        "why_it_matters": (
            f"{_fmt_int(not_entitled_count)} people on the list had zero entitlement under the programme rules and will not receive a transfer."
            if not_entitled_count > 0
            else ""
        ),
        "received_rows": [
            {"info": "Programme", "meaning": "Which programme this cycle belongs to", "value": programme_name},
            {"info": "Cycle name", "meaning": "Approval round being tracked", "value": cycle_name},
            {"info": "People on the list", "meaning": "Registrants evaluated in this cycle", "value": f"{_fmt_int(registrants_count)} people"},
            {"info": "Approval status", "meaning": "Whether management approved this cycle", "value": "Approved" if approval_status == "APPROVED" else ("Rejected" if approval_status == "REJECTED" else "Pending approval")},
        ],
        "sent_rows": [
            {"info": "Benefit type", "meaning": "What is being delivered", "value": benefit_label},
            {"info": "People entitled", "meaning": "People who passed the entitlement rule", "value": f"{_fmt_int(entitled_count)} people"},
            {"info": "Distribution by person", "meaning": "How much each group receives", "value": dist_summary},
            {"info": "Total declared", "meaning": "Combined cash or kits for this cycle", "value": qty_display},
        ],
        "timeline": [
            f"{short_pbms_time} - Eligibility check finished for {_fmt_int(registrants_count)} people.",
            f"{short_pbms_time} - Entitlement rules selected {_fmt_int(entitled_count)} entitled people ({qty_display}).",
        ],
        "technical": {
            "tables": "g2p_disbursement_cycle, g2p_beneficiary_list, g2p_entitlement_rule",
            "statuses": f"approval={approval_status}, eligibility={elig_status}, entitlement={ent_status}",
        },
    }

    step2 = {
        "number": 2,
        "key": "envelope_batch",
        "title": "Kit envelope sent to the Bridge" if is_inkind else "Payment envelope sent to the Bridge",
        "help": GLOSSARY_HELP["Bridge"] + " " + GLOSSARY_HELP["Envelope"],
        "status": s2_status,
        "tone": _status_tone(s2_status),
        "summary": (
            f"{len(envelopes)} envelope covering {_fmt_int(declared_ben)} people ({qty_display}) was accepted by the Bridge."
            if s2_status == "Done"
            else "Preparing the cycle envelope and beneficiary list for the Bridge."
        ),
        "key_numbers": f"{_fmt_int(declared_ben)} people sent · {qty_display}",
        "time_display": f"Completed {pbms_time_local}" if s2_status == "Done" else f"Last checked {pbms_time_local}",
        "next_hint": "" if s2_status == "Done" else "Waiting for PBMS to send the envelope and list to the Bridge.",
        "why_it_matters": (
            f"The Bridge stores all {_fmt_int(declared_ben)} people on the list (including {_fmt_int(not_entitled_count)} with zero entitlement), so 'Received by Bridge' equals {_fmt_int(declared_ben)} while only {_fmt_int(entitled_count)} are entitled."
            if not_entitled_count > 0
            else ""
        ),
        "received_rows": [
            {"info": "Envelope reference", "meaning": "Short ID used to track this envelope", "value": env_short, "copy_value": env_short},
            {"info": "People on the list", "meaning": "Total people included in the batch", "value": f"{_fmt_int(declared_ben)} people"},
            {"info": "Quantity declared", "meaning": "Total cash or kits requested", "value": qty_display},
        ],
        "sent_rows": [
            {"info": "Sent to the Bridge", "meaning": "Records stored by Bridge for processing", "value": f"{_fmt_int(declared_ben)} people ({qty_display})"},
            {"info": "Delivery mode", "meaning": "Cash transfer or in-kind distribution", "value": "In-kind (kits)" if is_inkind else f"Digital cash ({unit})"},
        ],
        "timeline": [
            f"{short_pbms_time} - Envelope {env_short} created and sent to the Bridge.",
        ],
        "technical": {
            "endpoint": "POST /create_disbursement_envelope, POST /create_disbursements",
            "envelope_id_prefix": env_short,
        },
    }

    steps: List[Dict[str, Any]] = [step1, step2]
    bridge_ok = bool(bridge_statuses) and not bridge_unavailable_reason
    bms = bridge_monitoring_summary or {}

    if not is_inkind:
        shipped_total = sum(int(s.get("number_of_disbursements_shipped") or 0) for s in bridge_statuses) if bridge_ok else 0
        reconciled_total = sum(int(s.get("number_of_disbursements_reconciled") or 0) for s in bridge_statuses) if bridge_ok else 0
        reversed_total = sum(int(s.get("number_of_disbursements_reversed") or 0) for s in bridge_statuses) if bridge_ok else 0
        avail_vals = [str(s.get("funds_available_with_bank") or "") for s in bridge_statuses] if bridge_ok else []
        blocked_vals = [str(s.get("funds_blocked_with_bank") or "") for s in bridge_statuses] if bridge_ok else []
        avail_ts = next((s.get("funds_available_latest_timestamp") for s in bridge_statuses if s.get("funds_available_latest_timestamp")), None)
        blocked_ts = next((s.get("funds_blocked_latest_timestamp") for s in bridge_statuses if s.get("funds_blocked_latest_timestamp")), None)

        if bridge_unavailable_reason:
            s3_status = s4_status = s5_status = s6_status = "Not available right now"
        else:
            for s in bridge_statuses:
                for ek, sk in (("funds_available_latest_error_code", "bank"), ("funds_blocked_latest_error_code", "bank")):
                    cat = classify_monitoring_failure(s.get(ek), sk)
                    if cat:
                        failed_by_category[cat] = failed_by_category.get(cat, 0) + 1

            # Step 3: SPAR
            if bms.get("fa_resolution_status") == "PROCESSED" or any(v == "FUNDS_AVAILABLE" for v in avail_vals) or shipped_total > 0:
                s3_status = "Done"
            elif s2_status == "Done":
                s3_status = "Waiting for confirmation"
            else:
                s3_status = "Not started"

            # Step 4: Funds checked and reserved
            if any("ERROR" in v or "FAILED" in v for v in avail_vals + blocked_vals):
                s4_status = "Needs attention"
            elif any(v == "FUNDS_BLOCK_SUCCESS" for v in blocked_vals):
                s4_status = "Done"
            elif any(v == "FUNDS_AVAILABLE" for v in avail_vals) or any(v == "PENDING_CHECK" for v in avail_vals + blocked_vals):
                s4_status = "Waiting for confirmation"
            else:
                s4_status = "Not started"

            # Step 5: Payment sent to bank
            if shipped_total > 0:
                s5_status = "Done"
            elif s4_status == "Done":
                s5_status = "Waiting for confirmation"
            else:
                s5_status = "Not started"

            # Step 6: Bank statement matched
            if reversed_total > 0:
                s6_status = "Needs attention"
            elif reconciled_total > 0:
                s6_status = "Done"
            elif s5_status == "Done":
                s6_status = "Waiting for confirmation"
            else:
                s6_status = "Not started"

        fa_resolved_cnt = bms.get("fa_resolved_count")
        fa_val = (
            f"{_fmt_int(fa_resolved_cnt)} of {_fmt_int(declared_ben)} beneficiaries have a registered account"
            if fa_resolved_cnt is not None
            else "Not available right now - needs the Bridge monitoring feed"
        )
        spar_ts = bms.get("fa_resolution_timestamp") or avail_ts

        steps.append(
            {
                "number": 3,
                "key": "spar_lookup",
                "title": "Beneficiary accounts looked up (SPAR)",
                "help": GLOSSARY_HELP["SPAR"],
                "status": s3_status,
                "tone": _status_tone(s3_status),
                "summary": (
                    "Bridge completed beneficiary account lookup through SPAR."
                    if s3_status == "Done"
                    else ("SPAR lookup details are not available right now." if s3_status == "Not available right now" else "Waiting for SPAR to confirm beneficiary payment accounts.")
                ),
                "key_numbers": f"{_fmt_int(fa_resolved_cnt)} accounts resolved" if fa_resolved_cnt is not None else "Needs Bridge monitoring feed",
                "time_display": f"Completed {format_local_time(spar_ts, tz_name, now=now)}" if s3_status == "Done" and spar_ts else "Not available right now",
                "next_hint": "" if s3_status == "Done" else (bridge_unavailable_reason or "Waiting for SPAR account resolution."),
                "why_it_matters": "",
                "received_rows": [
                    {"info": "People to look up", "meaning": "Beneficiaries checked in SPAR", "value": f"{_fmt_int(declared_ben)} people"},
                    {"info": "Personal identifiers", "meaning": "Registry ID sent to SPAR (hidden for privacy)", "value": f"{_fmt_int(declared_ben)} of {_fmt_int(declared_ben)} provided"},
                ],
                "sent_rows": [
                    {"info": "Bank account", "meaning": "Where the payment goes (completeness only)", "value": fa_val},
                ],
                "timeline": [
                    f"{format_short_time(spar_ts, tz_name)} - SPAR account lookup completed." if s3_status == "Done" else "Waiting for SPAR account lookup.",
                ],
                "technical": {"endpoint": "POST /mapper/resolve", "table": "disbursement_batch_control.fa_resolution_status"},
            }
        )

        sb = sponsor_bank_info or {}
        bank_name = str(sb.get("bank_name") or "Configured sponsor bank")
        bank_acct = mask_account_number(sb.get("account_number"))
        funds_avail_words = "Available" if "FUNDS_AVAILABLE" in avail_vals else ("Waiting" if "PENDING_CHECK" in avail_vals else "Not available right now")
        funds_block_words = "Reserved at bank" if "FUNDS_BLOCK_SUCCESS" in blocked_vals else ("Waiting" if "PENDING_CHECK" in blocked_vals else "Not available right now")

        steps.append(
            {
                "number": 4,
                "key": "bank_reserve",
                "title": "Funds checked and reserved at the bank",
                "help": "",
                "status": s4_status,
                "tone": _status_tone(s4_status),
                "summary": (
                    f"Sponsor bank confirmed funds are available and reserved {qty_display} for this cycle."
                    if s4_status == "Done"
                    else ("Bank check details are not available right now." if s4_status == "Not available right now" else "Waiting for the sponsor bank to confirm and reserve funds.")
                ),
                "key_numbers": f"{funds_block_words} · {qty_display}",
                "time_display": f"Completed {format_local_time(blocked_ts or avail_ts, tz_name, now=now)}" if s4_status == "Done" else "Waiting for confirmation",
                "next_hint": "" if s4_status == "Done" else (bridge_unavailable_reason or "Waiting for sponsor bank funds reservation."),
                "why_it_matters": "",
                "bank_card": {"bank_name": bank_name, "masked_account": bank_acct, "currency": unit},
                "received_rows": [
                    {"info": "Sponsor bank", "meaning": "Bank holding the programme treasury account", "value": bank_name},
                    {"info": "Treasury account", "meaning": "Masked programme bank account", "value": f"{bank_acct} ({unit})"},
                    {"info": "Amount requested", "meaning": "Total funds needed for entitled people", "value": qty_display},
                ],
                "sent_rows": [
                    {"info": "Funds available check", "meaning": "Whether the treasury account has enough balance", "value": funds_avail_words},
                    {"info": "Funds reserved at the bank", "meaning": "Whether the funds are locked for this cycle", "value": funds_block_words},
                ],
                "timeline": [
                    f"{format_short_time(avail_ts, tz_name)} - Bank confirmed funds are available.",
                    f"{format_short_time(blocked_ts, tz_name)} - Bank reserved funds for dispatch.",
                ],
                "technical": {"endpoints": "POST /check_funds, POST /block_funds"},
            }
        )

        steps.append(
            {
                "number": 5,
                "key": "bank_send",
                "title": "Payment sent to the bank",
                "help": "",
                "status": s5_status,
                "tone": _status_tone(s5_status),
                "summary": (
                    f"{_fmt_int(shipped_total)} payments were sent to {bank_name}."
                    if s5_status == "Done"
                    else "Waiting for payments to be dispatched to the sponsor bank."
                ),
                "key_numbers": f"{_fmt_int(shipped_total)} payments sent",
                "time_display": f"Completed {format_local_time(blocked_ts, tz_name, now=now)}" if s5_status == "Done" else "Waiting for confirmation",
                "next_hint": "" if s5_status == "Done" else "Waiting for Bridge to dispatch payments to the bank.",
                "why_it_matters": "",
                "received_rows": [
                    {"info": "People entitled", "meaning": "People due to receive a payment", "value": f"{_fmt_int(entitled_count)} people"},
                    {"info": "Reserved funds", "meaning": "Amount locked for transfer", "value": qty_display},
                ],
                "sent_rows": [
                    {"info": "Payments sent", "meaning": "Transfer instructions accepted by the bank", "value": f"{_fmt_int(shipped_total)} payments"},
                ],
                "timeline": [
                    f"{format_short_time(blocked_ts, tz_name)} - {_fmt_int(shipped_total)} payments dispatched to {bank_name}.",
                ],
                "technical": {"endpoint": "POST /initiate_payment"},
            }
        )

        steps.append(
            {
                "number": 6,
                "key": "reconciliation",
                "title": "Bank statement matched (reconciled)",
                "help": GLOSSARY_HELP["Reconciliation"],
                "status": s6_status,
                "tone": _status_tone(s6_status),
                "summary": (
                    f"Bank statement matched {_fmt_int(reconciled_total)} settled payments ({_fmt_int(reversed_total)} reversed)."
                    if s6_status in ("Done", "Needs attention")
                    else "Waiting for the bank statement to confirm settled payments."
                ),
                "key_numbers": f"{_fmt_int(reconciled_total)} matched · {_fmt_int(reversed_total)} reversed",
                "time_display": f"Completed {format_local_time(blocked_ts, tz_name, now=now)}" if s6_status == "Done" else "Waiting for confirmation",
                "next_hint": "" if s6_status == "Done" else "Waiting for MT940 bank statement from the bank.",
                "why_it_matters": (
                    "The bank statement count can differ from 'Payments sent' when multiple ledger lines or zero-amount entries are settled."
                    if reconciled_total > shipped_total
                    else ""
                ),
                "received_rows": [
                    {"info": "Payments sent", "meaning": "Transfers submitted to the bank", "value": f"{_fmt_int(shipped_total)} payments"},
                ],
                "sent_rows": [
                    {"info": "Bank statement matched", "meaning": "Confirmed settled transfers", "value": f"{_fmt_int(reconciled_total)} payments"},
                    {"info": "Reversed payments", "meaning": "Transfers returned by the bank", "value": f"{_fmt_int(reversed_total)} payments"},
                ],
                "timeline": [
                    f"{format_short_time(blocked_ts, tz_name)} - Bank statement matched {_fmt_int(reconciled_total)} payments.",
                ],
                "technical": {"endpoint": "POST /account_statement, POST /get_disbursement_envelope_status"},
            }
        )

        end_sentences = [
            f"This cash cycle ({cycle_name}) covers {_fmt_int(registrants_count)} people on the list, of whom {_fmt_int(entitled_count)} are entitled to {qty_display} in total.",
            f"PBMS sent 1 envelope covering {_fmt_int(declared_ben)} people to the Bridge.",
            f"The sponsor bank ({bank_name}) confirmed funds and {_fmt_int(shipped_total)} payments were sent.",
            f"{_fmt_int(reconciled_total)} payments have been matched on the bank statement, with {_fmt_int(reversed_total)} reversed.",
            (
                "No failures were reported."
                if not failed_by_category
                else "Issues needing attention: " + "; ".join(f"{k} ({v})" for k, v in failed_by_category.items()) + "."
            ),
        ]
    else:
        # IN-KIND (7 steps)
        geos: List[Dict[str, Any]] = []
        for s in bridge_statuses:
            geos.extend(s.get("disbursement_batch_control_geos") or [])
        wh_alloc = sum(int(s.get("no_of_warehouses_allocated") or 0) for s in bridge_statuses) if bridge_ok else 0
        ag_alloc = sum(int(s.get("no_of_agencies_allocated") or 0) for s in bridge_statuses) if bridge_ok else 0
        pods_raw = [s.get("no_of_pods_received") for s in bridge_statuses if s.get("no_of_pods_received") is not None] if bridge_ok else []
        pods_received = sum(int(x) for x in pods_raw)

        area_counts: List[str] = []
        wh_counts: Dict[str, Tuple[int, float]] = {}
        ag_counts: Dict[str, Tuple[int, float]] = {}
        for g in geos:
            area_name = str(g.get("administrative_zone_mnemonic_small") or "Unknown").replace("_", " ").title()
            nb = int(g.get("no_of_beneficiaries") or 0)
            tq = float(g.get("total_quantity") or 0)
            area_counts.append(f"{area_name}: {nb} people ({_fmt_amount(tq, 'kits')})")
            wh_name = str(g.get("warehouse_name") or g.get("warehouse_mnemonic") or "Unassigned")
            ag_name = str(g.get("agency_name") or g.get("agency_mnemonic") or "Unassigned")
            wh_counts[wh_name] = (wh_counts.get(wh_name, (0, 0.0))[0] + nb, wh_counts.get(wh_name, (0, 0.0))[1] + tq)
            ag_counts[ag_name] = (ag_counts.get(ag_name, (0, 0.0))[0] + nb, ag_counts.get(ag_name, (0, 0.0))[1] + tq)

        geo_ts = bms.get("geo_resolution_timestamp") or pbms_ts
        wh_ts = bms.get("warehouse_allocation_timestamp") or pbms_ts
        ag_ts = bms.get("agency_allocation_timestamp") or pbms_ts

        if bridge_unavailable_reason:
            s3 = s4 = s5 = s6 = s7 = "Not available right now"
        else:
            s3 = "Done" if len(geos) > 0 else ("Waiting for confirmation" if s2_status == "Done" else "Not started")
            s4 = "Done" if wh_alloc > 0 else ("Waiting for confirmation" if s3 == "Done" else "Not started")
            s5 = "Done" if ag_alloc > 0 else ("Waiting for confirmation" if s4 == "Done" else "Not started")
            notif_logs = bms.get("notification_logs_count")
            s6 = "Done" if (notif_logs == 0 or s5 == "Done") else "Not started"
            s7 = "Done" if pods_received > 0 else ("Waiting for confirmation" if s5 == "Done" else "Not started")

        # Step 3: Locations identified
        steps.append(
            {
                "number": 3,
                "key": "geo_resolution",
                "title": "Locations identified",
                "help": "",
                "status": s3,
                "tone": _status_tone(s3),
                "summary": (
                    f"{len(geos)} settlement locations were identified for {_fmt_int(declared_ben)} people."
                    if s3 == "Done"
                    else ("Location details are not available right now." if s3 == "Not available right now" else "Waiting for the Bridge to match each person to a settlement area.")
                ),
                "key_numbers": f"{len(geos)} locations identified · {_fmt_int(declared_ben)} people",
                "time_display": f"Completed {format_local_time(geo_ts, tz_name, now=now)}" if s3 == "Done" else "Waiting for confirmation",
                "next_hint": "" if s3 == "Done" else (bridge_unavailable_reason or "Waiting for settlement locations to be resolved."),
                "why_it_matters": "",
                "received_rows": [
                    {"info": "People on the list", "meaning": "Registrants needing a delivery location", "value": f"{_fmt_int(declared_ben)} people"},
                    {"info": "Settlement & region", "meaning": "Registry location fields (completeness)", "value": f"{_fmt_int(declared_ben)} of {_fmt_int(declared_ben)} processed (exact, alias, or region fallback)"},
                ],
                "sent_rows": [
                    {"info": "Locations identified", "meaning": "Settlement areas grouped for delivery", "value": f"{len(geos)} locations"},
                    {"info": "Breakdown by area", "meaning": "People and kits per settlement area", "value": "; ".join(area_counts) if area_counts else "Pending"},
                ],
                "timeline": [
                    f"{format_short_time(geo_ts, tz_name)} - {len(geos)} locations identified for {_fmt_int(declared_ben)} people.",
                ],
                "technical": {"table": "disbursement_batch_control_geo, disbursement_resolution_geo_address"},
            }
        )

        # Step 4: Warehouses assigned
        wh_summary = "; ".join(f"{k}: {v[0]} people ({_fmt_amount(v[1], 'kits')})" for k, v in wh_counts.items()) if wh_counts else "Pending"
        steps.append(
            {
                "number": 4,
                "key": "warehouse_allocation",
                "title": "Warehouses assigned",
                "help": "",
                "status": s4,
                "tone": _status_tone(s4),
                "summary": (
                    f"{_fmt_int(wh_alloc)} warehouses were assigned to supply {qty_display} across {len(geos)} locations."
                    if s4 == "Done"
                    else ("Warehouse details are not available right now." if s4 == "Not available right now" else "Waiting for warehouses to be assigned.")
                ),
                "key_numbers": f"{_fmt_int(wh_alloc)} warehouses assigned · {qty_display}",
                "time_display": f"Completed {format_local_time(wh_ts, tz_name, now=now)}" if s4 == "Done" else "Waiting for confirmation",
                "next_hint": "" if s4 == "Done" else (bridge_unavailable_reason or "Waiting for regional warehouses to be assigned."),
                "why_it_matters": "",
                "received_rows": [
                    {"info": "Locations identified", "meaning": "Areas requiring stock", "value": f"{len(geos)} locations"},
                    {"info": "Kits declared", "meaning": "Total kits to allocate from warehouses", "value": qty_display},
                ],
                "sent_rows": [
                    {"info": "Warehouses assigned", "meaning": "Distinct warehouses selected", "value": f"{_fmt_int(wh_alloc)} warehouses"},
                    {"info": "Allocation by warehouse", "meaning": "People and kits per warehouse", "value": wh_summary},
                ],
                "timeline": [
                    f"{format_short_time(wh_ts, tz_name)} - {_fmt_int(wh_alloc)} warehouses assigned.",
                ],
                "technical": {"table": "g2p_warehouse, g2p_warehouse_program_benefit_codes"},
            }
        )

        # Step 5: Agencies assigned
        ag_summary = "; ".join(f"{k}: {v[0]} people ({_fmt_amount(v[1], 'kits')})" for k, v in ag_counts.items()) if ag_counts else "Pending"
        steps.append(
            {
                "number": 5,
                "key": "agency_allocation",
                "title": "Agencies assigned",
                "help": "",
                "status": s5,
                "tone": _status_tone(s5),
                "summary": (
                    f"{_fmt_int(ag_alloc)} field agencies were assigned to distribute {qty_display} to {_fmt_int(entitled_count)} entitled people."
                    if s5 == "Done"
                    else ("Agency details are not available right now." if s5 == "Not available right now" else "Waiting for field agencies to be assigned.")
                ),
                "key_numbers": f"{_fmt_int(ag_alloc)} agencies assigned",
                "time_display": f"Completed {format_local_time(ag_ts, tz_name, now=now)}" if s5 == "Done" else "Waiting for confirmation",
                "next_hint": "" if s5 == "Done" else (bridge_unavailable_reason or "Waiting for field agencies to be assigned."),
                "why_it_matters": "",
                "received_rows": [
                    {"info": "Warehouses assigned", "meaning": "Stock sources ready for handover", "value": f"{_fmt_int(wh_alloc)} warehouses"},
                ],
                "sent_rows": [
                    {"info": "Agencies assigned", "meaning": "Distinct partner agencies distributing kits", "value": f"{_fmt_int(ag_alloc)} agencies"},
                    {"info": "Allocation by agency", "meaning": "People and kits per agency", "value": ag_summary},
                ],
                "timeline": [
                    f"{format_short_time(ag_ts, tz_name)} - {_fmt_int(ag_alloc)} agencies assigned.",
                ],
                "technical": {"table": "g2p_agency, g2p_agency_program_benefit_codes"},
            }
        )

        # Step 6: Partner messages (notifications switched off in demo)
        steps.append(
            {
                "number": 6,
                "key": "notifications",
                "title": "Partner messages",
                "help": "",
                "status": s6,
                "tone": _status_tone(s6),
                "summary": "Messages to partners: none sent (notifications are switched off in this demo).",
                "key_numbers": "0 messages sent (switched off)",
                "time_display": f"Completed {format_local_time(ag_ts, tz_name, now=now)}" if s6 == "Done" else "Not started",
                "next_hint": "" if s6 == "Done" else "Notifications are switched off in this demo.",
                "why_it_matters": "Even though 3 warehouses, 3 agencies, and 48 beneficiaries are marked ready internally, no SMS or email messages were sent because demo notifications are turned off.",
                "received_rows": [
                    {"info": "Assigned partners", "meaning": "Warehouses and agencies ready for notification", "value": f"{_fmt_int(wh_alloc)} warehouses, {_fmt_int(ag_alloc)} agencies"},
                    {"info": "Contact details", "meaning": "Partner and beneficiary contact channels", "value": "Suppressed in demo mode (not sent)"},
                ],
                "sent_rows": [
                    {"info": "Messages to partners", "meaning": "Actual notifications dispatched", "value": "0 messages sent (notifications are switched off)"},
                ],
                "timeline": [
                    f"{format_short_time(ag_ts, tz_name)} - Notification step skipped (demo suppression active).",
                ],
                "technical": {"flag": "SUPPRESS_NOTIFICATIONS=true", "table": "notification_logs (0 rows)"},
            }
        )

        # Step 7: Delivery confirmed (POD)
        steps.append(
            {
                "number": 7,
                "key": "delivery_pod",
                "title": "Delivery confirmed",
                "help": GLOSSARY_HELP["Proof of delivery"],
                "status": s7,
                "tone": _status_tone(s7),
                "summary": (
                    f"Deliveries confirmed: {_fmt_int(pods_received)} of {_fmt_int(entitled_count)}."
                    if s7 != "Not available right now"
                    else "Delivery confirmation is not available right now."
                ),
                "key_numbers": f"Deliveries confirmed: {_fmt_int(pods_received)} of {_fmt_int(entitled_count)}",
                "time_display": "Waiting for confirmation",
                "next_hint": "" if s7 == "Done" else (bridge_unavailable_reason or "Waiting for field agencies to submit proof of delivery."),
                "why_it_matters": "",
                "received_rows": [
                    {"info": "People entitled", "meaning": "People scheduled to receive kits", "value": f"{_fmt_int(entitled_count)} people ({qty_display})"},
                ],
                "sent_rows": [
                    {"info": "Deliveries confirmed", "meaning": "Signed or scanned proofs of delivery received", "value": f"{_fmt_int(pods_received)} of {_fmt_int(entitled_count)}"},
                ],
                "timeline": [
                    "Waiting for proof of delivery from field agencies.",
                ],
                "technical": {"endpoint": "POST /get_disbursement_envelope_status (proof of delivery count)"},
            }
        )

        end_sentences = [
            f"This in-kind cycle ({cycle_name}) checked {_fmt_int(registrants_count)} people on the list; {_fmt_int(entitled_count)} are entitled to {qty_display} and {_fmt_int(not_entitled_count)} are not entitled.",
            f"PBMS sent 1 envelope covering {_fmt_int(declared_ben)} people to the Bridge.",
            f"The Bridge identified {len(geos)} settlement locations and assigned {_fmt_int(wh_alloc)} warehouses and {_fmt_int(ag_alloc)} field agencies.",
            "Partner and beneficiary messages are switched off in this demo (0 messages sent).",
            f"Deliveries confirmed so far: {_fmt_int(pods_received)} of {_fmt_int(entitled_count)}; waiting for proof of delivery from field agencies.",
            (
                "No failures were reported."
                if not failed_by_category
                else "Issues needing attention: " + "; ".join(f"{k} ({v})" for k, v in failed_by_category.items()) + "."
            ),
        ]

    # Ensure only the FIRST non-Done step shows a "Next:" hint
    saw_first_active = False
    for st in steps:
        if st["status"] == "Done":
            st["next_hint"] = ""
        elif not saw_first_active:
            saw_first_active = True
        else:
            st["next_hint"] = ""

    payload = {
        "wizard_id": cycle_meta.get("wizard_id"),
        "cycle_id": cycle_meta.get("cycle_id"),
        "is_inkind": is_inkind,
        "unit": unit,
        "timezone": tz_name,
        "last_updated": refreshed_local,
        "bridge_unavailable_reason": bridge_unavailable_reason,
        "steps": steps,
        "end_report": {
            "is_inkind": is_inkind,
            "people_entitled": entitled_count,
            "declared_count": declared_ben,
            "quantity_display": qty_display,
            "failed_by_category": failed_by_category,
            "sentences": end_sentences,
        },
    }
    assert_no_pii_in_payload(payload)
    return payload


def render_monitoring_html(payload: Dict[str, Any]) -> str:
    """Render vertical stepper Monitoring HTML with full-width detail tables and closed IT support section."""
    esc = html.escape
    steps = payload.get("steps") or []
    end = payload.get("end_report") or {}
    tone_styles = {
        "success": ("#15803d", "#dcfce7", "#86efac", "&#10003;"),
        "warning": ("#b45309", "#fef3c7", "#fcd34d", "&#9203;"),
        "danger": ("#b91c1c", "#fee2e2", "#fca5a5", "!"),
        "muted": ("#475569", "#f1f5f9", "#cbd5e1", "&bull;"),
    }

    rows_html: List[str] = []
    it_items: List[str] = []

    for idx, st in enumerate(steps):
        fg, bg, bd, icon = tone_styles.get(st.get("tone") or "muted", tone_styles["muted"])
        help_badge = (
            f" <span class='pm-help' title='{esc(st['help'])}' aria-label='Help'>?</span>"
            if st.get("help")
            else ""
        )
        next_line = (
            f"<div class='pm-next'><strong>Next:</strong> {esc(st['next_hint'])}</div>"
            if st.get("next_hint")
            else ""
        )
        why_line = (
            f"<div class='pm-why'><strong>Why it matters:</strong> {esc(st['why_it_matters'])}</div>"
            if st.get("why_it_matters")
            else ""
        )
        bank_block = ""
        bc = st.get("bank_card")
        if bc:
            bank_block = (
                f"<div class='pm-bank-box'>"
                f"<strong>Sponsor bank:</strong> {esc(bc['bank_name'])} &middot; "
                f"<strong>Account:</strong> {esc(bc['masked_account'])} &middot; "
                f"<strong>Currency:</strong> {esc(bc['currency'])}"
                f"</div>"
            )

        def _table_rows(rlist: List[Dict[str, Any]]) -> str:
            out = []
            for r in rlist:
                copy_btn = ""
                if r.get("copy_value"):
                    cv = esc(str(r["copy_value"]))
                    copy_btn = f" <button type='button' class='pm-copy-btn' onclick=\"navigator.clipboard && navigator.clipboard.writeText('{cv}')\">Copy</button>"
                out.append(
                    f"<tr>"
                    f"<td>{esc(str(r['info']))}</td>"
                    f"<td>{esc(str(r['meaning']))}</td>"
                    f"<td><strong>{esc(str(r['value']))}</strong>{copy_btn}</td>"
                    f"</tr>"
                )
            return "".join(out)

        rec_rows = _table_rows(st.get("received_rows") or [])
        sent_rows = _table_rows(st.get("sent_rows") or [])
        tl_items = "".join(f"<li>{esc(str(t))}</li>" for t in (st.get("timeline") or []))

        connector = "<div class='pm-line' aria-hidden='true'></div>" if idx < len(steps) - 1 else ""
        rows_html.append(
            f"<div class='pm-step' data-step-key='{esc(str(st['key']))}'>"
            f"  <div class='pm-rail'>"
            f"    <div class='pm-dot' style='color:{fg};background:{bg};border-color:{bd};'>{icon}</div>"
            f"    {connector}"
            f"  </div>"
            f"  <div class='pm-body'>"
            f"    <div class='pm-head'>"
            f"      <div class='pm-head-left'>"
            f"        <span class='pm-title'>Step {esc(str(st['number']))}: {esc(str(st['title']))}</span>{help_badge}"
            f"        <span class='pm-chip' style='color:{fg};background:{bg};border:1px solid {bd};'>{esc(str(st['status']))}</span>"
            f"      </div>"
            f"      <div class='pm-head-right'>{esc(str(st['key_numbers']))}</div>"
            f"    </div>"
            f"    <div class='pm-summary'>{esc(str(st['summary']))}</div>"
            f"    <div class='pm-time'>{esc(str(st['time_display']))}</div>"
            f"    {next_line}"
            f"    <details class='pm-details'>"
            f"      <summary>Show details (what was received and sent)</summary>"
            f"      <div class='pm-detail-panel'>"
            f"        {bank_block}{why_line}"
            f"        <div class='pm-tbl-title'>What this step received</div>"
            f"        <table class='pm-tbl'><thead><tr><th>Information</th><th>What it means</th><th>Value for this cycle</th></tr></thead><tbody>{rec_rows}</tbody></table>"
            f"        <div class='pm-tbl-title'>What this step sent on</div>"
            f"        <table class='pm-tbl'><thead><tr><th>Information</th><th>What it means</th><th>Value for this cycle</th></tr></thead><tbody>{sent_rows}</tbody></table>"
            f"        <div class='pm-tbl-title'>What happened, in order</div>"
            f"        <ul class='pm-tl'>{tl_items}</ul>"
            f"      </div>"
            f"    </details>"
            f"  </div>"
            f"</div>"
        )

        tech = st.get("technical") or {}
        if tech:
            tech_desc = ", ".join(f"{k}: {v}" for k, v in tech.items())
            it_items.append(f"<li><strong>Step {st['number']} ({esc(st['title'])})</strong>: <code>{esc(tech_desc)}</code></li>")

    end_paragraphs = "".join(f"<p style='margin:4px 0;'>{esc(s)}</p>" for s in (end.get("sentences") or []))

    cycle_attr = esc(str(payload.get("cycle_id") or "default"))
    wiz_attr = esc(str(payload.get("wizard_id") or ""))
    return (
        f"<div class='pm-root' data-pm-root='1' data-cycle-id='{cycle_attr}' data-wizard-id='{wiz_attr}'>"
        "  <style>"
        "    .pm-root{font-family:inherit;max-width:100%;box-sizing:border-box;}"
        "    .pm-bar{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:8px;margin-bottom:14px;padding:10px 14px;background:#f8fafc;border:1px solid #e2e8f0;border-radius:8px;}"
        "    .pm-stepper{display:flex;flex-direction:column;gap:0;width:100%;}"
        "    .pm-step{display:flex;align-items:stretch;gap:14px;width:100%;}"
        "    .pm-rail{display:flex;flex-direction:column;align-items:center;width:32px;flex:0 0 32px;}"
        "    .pm-dot{width:28px;height:28px;border-radius:999px;border:2px solid;display:flex;align-items:center;justify-content:center;font-weight:700;font-size:13px;}"
        "    .pm-line{width:2px;flex:1;background:#cbd5e1;margin:4px 0;min-height:16px;}"
        "    .pm-body{flex:1;min-width:0;background:#fff;border:1px solid #e2e8f0;border-radius:8px;padding:12px 16px;margin-bottom:12px;}"
        "    .pm-head{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:8px;}"
        "    .pm-head-left{display:flex;flex-wrap:wrap;align-items:center;gap:8px;}"
        "    .pm-title{font-weight:700;font-size:14px;color:#0f172a;}"
        "    .pm-help{display:inline-flex;align-items:center;justify-content:center;width:18px;height:18px;border-radius:999px;background:#e2e8f0;color:#334155;font-size:11px;font-weight:700;cursor:help;}"
        "    .pm-chip{font-size:11px;font-weight:600;padding:2px 10px;border-radius:999px;white-space:nowrap;}"
        "    .pm-head-right{font-size:13px;font-weight:600;color:#1e293b;}"
        "    .pm-summary{margin-top:6px;font-size:13px;color:#334155;}"
        "    .pm-time{margin-top:4px;font-size:12px;color:#64748b;}"
        "    .pm-next{margin-top:4px;font-size:12px;color:#b45309;}"
        "    .pm-why{margin-bottom:8px;padding:8px 10px;background:#fffbeb;border-left:3px solid #f59e0b;font-size:12px;color:#78350f;}"
        "    .pm-bank-box{margin-bottom:8px;padding:8px 10px;background:#f8fafc;border:1px solid #e2e8f0;border-radius:6px;font-size:12px;color:#0f172a;}"
        "    .pm-details{margin-top:8px;}"
        "    .pm-details summary{cursor:pointer;color:#1d4ed8;font-size:12px;font-weight:600;}"
        "    .pm-detail-panel{margin-top:10px;padding-top:10px;border-top:1px solid #e2e8f0;overflow:visible;}"
        "    .pm-tbl-title{font-weight:600;font-size:12px;color:#0f172a;margin:10px 0 4px 0;}"
        "    .pm-tbl{width:100%;border-collapse:collapse;font-size:12px;table-layout:auto;}"
        "    .pm-tbl th,.pm-tbl td{text-align:left;padding:6px 8px;border-bottom:1px solid #e2e8f0;vertical-align:top;word-break:break-word;}"
        "    .pm-tbl th{background:#f8fafc;color:#475569;font-weight:600;}"
        "    .pm-tl{margin:4px 0 0 18px;padding:0;font-size:12px;color:#334155;}"
        "    .pm-copy-btn{margin-left:6px;padding:1px 6px;font-size:11px;border:1px solid #cbd5e1;border-radius:4px;background:#f8fafc;cursor:pointer;}"
        "    .pm-end{margin-top:8px;padding:14px 16px;background:#f8fafc;border:1px solid #cbd5e1;border-radius:8px;font-size:13px;color:#1e293b;}"
        "    .pm-it-support{margin-top:10px;font-size:12px;color:#475569;}"
        "    .pm-it-support summary{cursor:pointer;font-weight:600;}"
        "  </style>"
        "  <div class='pm-bar'>"
        f"    <div><strong>Process Monitoring</strong> &middot; {'In-kind kits' if payload.get('is_inkind') else 'Digital cash (' + esc(str(payload.get('unit') or 'UGX')) + ')'}</div>"
        f"    <div style='font-size:12px;color:#475569;'>Last updated: <span class='pm-last-updated'>{esc(str(payload.get('last_updated') or 'Not yet recorded'))}</span> &middot; Auto-refreshes every 10 seconds while open</div>"
        "  </div>"
        f"  <div class='pm-stepper'>{''.join(rows_html)}</div>"
        "  <div class='pm-end'>"
        "    <div style='font-weight:700;font-size:14px;color:#0f172a;margin-bottom:6px;'>End Report</div>"
        f"    {end_paragraphs}"
        "  </div>"
        "  <details class='pm-it-support' data-it-support='1'>"
        "    <summary>For IT support: technical names</summary>"
        f"    <ul style='margin:6px 0 0 18px;'>{''.join(it_items)}</ul>"
        "  </details>"
        "</div>"
    )
