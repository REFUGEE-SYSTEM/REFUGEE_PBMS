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


_STAGE_STUCK_THRESHOLDS_SEC: Dict[str, int] = {
    "envelope_batch": 180,
    "account_lookup": 180,        # measured ~2.5s
    "funds_check": 180,           # measured ~5s
    "funds_block": 180,           # measured ~5s
    "dispatch": 300,              # measured ~10s
    "bank_response": 600,         # measured ~10s + statement callback
    "geo_resolution": 300,        # measured ~2-5s
    "warehouse_allocation": 300,  # measured ~2-5s
    "agency_allocation": 300,     # measured ~2-5s
}
_ZERO_ATTEMPT_IN_PROGRESS_SEC = 120
_IN_PROGRESS_STATUSES = {"CHECK_IN_PROGRESS", "BLOCK_IN_PROGRESS", "PROCESSING", "IN_PROGRESS"}
_NON_FINAL_STATUSES = _IN_PROGRESS_STATUSES | {"PENDING", "PENDING_CHECK", "PENDING_BLOCK"}


def _fmt_duration_words(seconds: Optional[float]) -> str:
    if seconds is None:
        return "some time"
    sec = max(0, int(round(seconds)))
    if sec < 60:
        return f"{sec} seconds"
    mins = sec // 60
    if mins < 60:
        return f"{mins} minute" if mins == 1 else f"{mins} minutes"
    hrs = mins // 60
    rem_mins = mins % 60
    if rem_mins == 0:
        return f"{hrs} hour" if hrs == 1 else f"{hrs} hours"
    return f"{hrs}h {rem_mins}m"


def _evaluate_stage_stuck(
    stage_key: str,
    stage_label: str,
    stage_data: Optional[Dict[str, Any]],
    tz_name: str,
    now: Optional[datetime] = None,
) -> Tuple[bool, str]:
    """Return (is_stuck, plain_reason) when a stage exceeds stuck thresholds."""
    if not stage_data:
        return False, ""
    status = str(stage_data.get("status") or "").upper()
    if status not in _NON_FINAL_STATUSES:
        return False, ""
    attempts = int(stage_data.get("attempts") or 0)
    age_sec = stage_data.get("age_seconds")
    if age_sec is None and stage_data.get("timestamp"):
        dt = _parse_dt(str(stage_data.get("timestamp")))
        if dt is not None:
            ref_now = now or datetime.now(timezone.utc)
            if ref_now.tzinfo is None:
                ref_now = ref_now.replace(tzinfo=timezone.utc)
            age_sec = max(0.0, (ref_now - dt).total_seconds())
    if age_sec is None:
        return False, ""
    age_val = float(age_sec)
    started_at = format_short_time(stage_data.get("timestamp"), tz_name) if stage_data.get("timestamp") else ""
    started_clause = f" started at {started_at} but" if started_at and started_at != "-" else ""

    if status in _IN_PROGRESS_STATUSES and attempts == 0 and age_val > _ZERO_ATTEMPT_IN_PROGRESS_SEC:
        dur = _fmt_duration_words(age_val)
        return (
            True,
            f"The {stage_label}{started_clause} has not completed (0 attempts after {dur}). "
            "It may have failed before reaching the partner system. Please contact IT support.",
        )

    threshold = _STAGE_STUCK_THRESHOLDS_SEC.get(stage_key, 300)
    if age_val > threshold:
        dur = _fmt_duration_words(age_val)
        return (
            True,
            f"The {stage_label}{started_clause} has been waiting for {dur} without finishing. "
            "Please contact IT support.",
        )
    return False, ""


def _status_tone(status: str) -> str:
    return {
        "Done": "success",
        "In progress": "warning",
        "Waiting for confirmation": "warning",
        "Waiting": "warning",
        "Partly confirmed": "warning",
        "Needs attention": "danger",
        "Skipped in demo": "muted",
        "Not started": "muted",
        "Nothing to reconcile": "muted",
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
    s2_stuck_msg = ""
    if "failed" in (env_status, batch_status):
        s2_status = "Needs attention"
        s2_stuck_msg = "Sending the envelope and beneficiary list to the Bridge failed. Please contact IT support."
    elif env_status == "complete" and batch_status == "complete" and len(envelopes) > 0:
        s2_status = "Done"
    elif "processing" in (env_status, batch_status):
        pbms_dt = _parse_dt(str(pbms_ts)) if pbms_ts else None
        if len(envelopes) > 0 and pbms_dt is not None:
            ref_now = now or datetime.now(timezone.utc)
            if ref_now.tzinfo is None:
                ref_now = ref_now.replace(tzinfo=timezone.utc)
            s2_age = max(0.0, (ref_now - pbms_dt).total_seconds())
            if s2_age > _STAGE_STUCK_THRESHOLDS_SEC["envelope_batch"]:
                s2_status = "Needs attention"
                s2_stuck_msg = (
                    f"PBMS has kept this envelope in processing for {_fmt_duration_words(s2_age)} "
                    f"even though {len(envelopes)} envelope(s) already reached the Bridge. "
                    "Please check PBMS background workers."
                )
            else:
                s2_status = "In progress"
        else:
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
            else (s2_stuck_msg or "Preparing the cycle envelope and beneficiary list for the Bridge.")
        ),
        "key_numbers": f"{_fmt_int(declared_ben)} people sent · {qty_display}",
        "time_display": f"Completed {pbms_time_local}" if s2_status == "Done" else f"Last checked {pbms_time_local}",
        "next_hint": "" if s2_status == "Done" else (s2_stuck_msg or "Waiting for PBMS to send the envelope and list to the Bridge."),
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
        cash_stages = bms.get("cash_stages") or {}
        spar_lookup = bms.get("spar_lookup") or {}
        acct_stage = cash_stages.get("account_lookup") or {}
        fc_stage = cash_stages.get("funds_check") or {}
        fb_stage = cash_stages.get("funds_block") or {}
        disp_stage = cash_stages.get("dispatch") or {}
        bank_resp = cash_stages.get("bank_response") or {}

        has_feed = bool(cash_stages) or bool(bridge_statuses)
        shipped_total = (
            int(bank_resp["shipped_count"])
            if "shipped_count" in bank_resp
            else (sum(int(s.get("number_of_disbursements_shipped") or 0) for s in bridge_statuses) if bridge_ok else 0)
        )
        stmt_matched_cnt = (
            int(bank_resp["reconciled_with_statement_count"])
            if "reconciled_with_statement_count" in bank_resp
            else (sum(int(s.get("number_of_disbursements_reconciled") or 0) for s in bridge_statuses) if bridge_ok else 0)
        )
        stmt_matched_amt = float(bank_resp.get("reconciled_with_statement_amount") or 0.0)
        zero_recon_cnt = int(bank_resp.get("reconciled_zero_quantity_count") or 0)
        reversed_total = (
            int(bank_resp["reversed_count"])
            if "reversed_count" in bank_resp
            else (sum(int(s.get("number_of_disbursements_reversed") or 0) for s in bridge_statuses) if bridge_ok else 0)
        )
        avail_vals = (
            [str(fc_stage.get("status") or "")]
            if fc_stage.get("status")
            else ([str(s.get("funds_available_with_bank") or "") for s in bridge_statuses] if bridge_ok else [])
        )
        blocked_vals = (
            [str(fb_stage.get("status") or "")]
            if fb_stage.get("status")
            else ([str(s.get("funds_blocked_with_bank") or "") for s in bridge_statuses] if bridge_ok else [])
        )
        avail_ts = fc_stage.get("timestamp") or next(
            (s.get("funds_available_latest_timestamp") for s in bridge_statuses if s.get("funds_available_latest_timestamp")), None
        )
        blocked_ts = fb_stage.get("timestamp") or next(
            (s.get("funds_blocked_latest_timestamp") for s in bridge_statuses if s.get("funds_blocked_latest_timestamp")), None
        )
        disp_ts = disp_stage.get("timestamp") or blocked_ts
        stmt_ts = bank_resp.get("latest_statement_timestamp") or disp_ts

        for cat, cnt in (bms.get("failure_categories") or {}).items():
            failed_by_category[cat] = failed_by_category.get(cat, 0) + int(cnt or 0)

        s3_stuck_msg = ""
        s4_stuck_msg = ""
        s5_stuck_msg = ""
        s6_stuck_msg = ""

        if bridge_unavailable_reason or (envelopes and not has_feed):
            s3_status = s4_status = s5_status = s6_status = "Not available right now"
            unavail_msg = bridge_unavailable_reason or "Bridge monitoring feed could not be reached right now."
        else:
            unavail_msg = ""
            for s in bridge_statuses:
                for ek, sk in (("funds_available_latest_error_code", "bank"), ("funds_blocked_latest_error_code", "bank")):
                    cat = classify_monitoring_failure(s.get(ek), sk)
                    if cat and cat not in failed_by_category:
                        failed_by_category[cat] = failed_by_category.get(cat, 0) + 1

            # Step 3: SPAR account lookup
            acct_st = str(acct_stage.get("status") or "").upper()
            s3_stuck, s3_stuck_msg = _evaluate_stage_stuck("account_lookup", "beneficiary account lookup", acct_stage, tz_name, now=now)
            if s3_stuck or "FAIL" in acct_st or "ERROR" in acct_st or acct_stage.get("latest_error_code"):
                s3_status = "Needs attention"
                err_code_upper = str(acct_stage.get("latest_error_code") or "").upper()
                if not s3_stuck_msg or any(tok in err_code_upper for tok in ("SPAR", "CONNECT", "TIMEOUT", "HTTP", "MAPPER", "RESOLV", "UNREACH")):
                    s3_stuck_msg = "SPAR could not be reached to check beneficiary bank accounts. Please check that SPAR is running and contact IT support."
            elif acct_st == "PROCESSED" or any(v == "FUNDS_AVAILABLE" for v in avail_vals) or shipped_total > 0:
                s3_status = "Done"
            elif s2_status == "Done":
                s3_status = "Waiting for confirmation"
            else:
                s3_status = "Not started"

            # Step 4: Funds checked and reserved
            sb_cfg = sponsor_bank_info or {}
            bank_configured = bool(sb_cfg.get("configured", True))
            fc_stuck, fc_stuck_msg = _evaluate_stage_stuck("funds_check", "bank funds check", fc_stage, tz_name, now=now)
            fb_stuck, fb_stuck_msg = _evaluate_stage_stuck("funds_block", "bank funds reservation", fb_stage, tz_name, now=now)
            if fc_stuck or fb_stuck or any("ERROR" in v or "FAILED" in v for v in avail_vals + blocked_vals) or fc_stage.get("latest_error_code") or fb_stage.get("latest_error_code"):
                s4_status = "Needs attention"
                if (fc_stuck or int(fc_stage.get("attempts") or 0) == 0) and not bank_configured:
                    s4_stuck_msg = "The sponsor bank is not set up for this programme. Ask your administrator to complete the bank setup, then create a new cycle."
                else:
                    s4_stuck_msg = fc_stuck_msg or fb_stuck_msg or "The sponsor bank check reported a problem. Please contact IT support."
            elif any(v == "FUNDS_BLOCK_SUCCESS" for v in blocked_vals):
                s4_status = "Done"
            elif any(v in ("FUNDS_AVAILABLE", "PENDING_CHECK", "CHECK_IN_PROGRESS", "PENDING_BLOCK", "BLOCK_IN_PROGRESS") for v in avail_vals + blocked_vals):
                s4_status = "Waiting for confirmation"
            else:
                s4_status = "Not started"

            # Step 5: Payment sent to bank
            disp_st = str(disp_stage.get("status") or "").upper()
            if disp_st == "PROCESSED" or shipped_total > 0:
                s5_status = "Done"
            elif s4_status == "Done":
                s5_stuck, s5_stuck_msg = _evaluate_stage_stuck("dispatch", "bank payment dispatch", disp_stage, tz_name, now=now)
                if s5_stuck or "FAIL" in disp_st or "ERROR" in disp_st or disp_stage.get("latest_error_code"):
                    s5_status = "Needs attention"
                    if not s5_stuck_msg:
                        s5_stuck_msg = "Dispatching payments to the bank reported an error. Please contact IT support."
                else:
                    s5_status = "Waiting for confirmation"
            else:
                s5_status = "Not started"

            # Step 6: Bank statement matched
            if reversed_total > 0:
                s6_status = "Needs attention"
                s6_stuck_msg = f"{_fmt_int(reversed_total)} payment(s) were reversed by the bank. Please contact IT support."
            elif s5_status == "Done" and shipped_total == 0:
                s6_status = "Nothing to reconcile"
            elif s5_status == "Done" and (stmt_matched_cnt > 0 or int(bank_resp.get("statement_count") or 0) > 0):
                s6_status = "Done"
            elif s5_status == "Done":
                if disp_stage.get("age_seconds") is not None and float(disp_stage["age_seconds"]) > _STAGE_STUCK_THRESHOLDS_SEC["bank_response"]:
                    s6_status = "Needs attention"
                    s6_stuck_msg = (
                        f"Payments were sent {_fmt_duration_words(disp_stage['age_seconds'])} ago, "
                        "but no bank statement has been matched yet. Please contact IT support."
                    )
                else:
                    s6_status = "Waiting for confirmation"
            else:
                s6_status = "Not started"

        ent_tot = int(spar_lookup.get("entitled_total") if "entitled_total" in spar_lookup else entitled_count)
        ent_res = spar_lookup.get("entitled_resolved")
        ent_unres = spar_lookup.get("entitled_unresolved")
        zero_tot = int(spar_lookup.get("zero_quantity_total") if "zero_quantity_total" in spar_lookup else not_entitled_count)
        if ent_res is not None and ent_unres is not None:
            if int(ent_res) == 0 and int(ent_tot) > 0:
                spar_sentence = f"0 of {_fmt_int(ent_tot)} entitled accounts found; none registered in SPAR yet."
            elif int(ent_unres) > 0:
                spar_sentence = (
                    f"{_fmt_int(ent_res)} of {_fmt_int(ent_tot)} entitled people have a registered bank account; "
                    f"{_fmt_int(ent_unres)} do not and will not be paid."
                )
            else:
                spar_sentence = f"{_fmt_int(ent_res)} of {_fmt_int(ent_tot)} entitled people have a registered bank account."
            fa_key_nums = f"{_fmt_int(ent_res)} of {_fmt_int(ent_tot)} entitled accounts found"
        else:
            spar_sentence = "Not available right now - needs the Bridge monitoring feed."
            fa_key_nums = "Not available right now"

        spar_ts = acct_stage.get("timestamp") or avail_ts
        acct_attempts = int(acct_stage.get("attempts") or 0)

        steps.append(
            {
                "number": 3,
                "key": "spar_lookup",
                "title": "Beneficiary accounts looked up (SPAR)",
                "help": GLOSSARY_HELP["SPAR"],
                "status": s3_status,
                "tone": _status_tone(s3_status),
                "summary": (
                    s3_stuck_msg
                    if s3_status == "Needs attention"
                    else (
                        spar_sentence
                        if s3_status == "Done"
                        else (unavail_msg or "SPAR lookup details are not available right now." if s3_status == "Not available right now" else "Waiting for SPAR to confirm beneficiary payment accounts.")
                    )
                ),
                "key_numbers": fa_key_nums if s3_status != "Not available right now" else "Not available right now",
                "time_display": (
                    f"Completed {format_local_time(spar_ts, tz_name, now=now)}"
                    if s3_status == "Done" and spar_ts
                    else ("Not available right now" if s3_status == "Not available right now" else s3_status)
                ),
                "next_hint": "" if s3_status == "Done" else (s3_stuck_msg or unavail_msg or "Waiting for SPAR account resolution."),
                "why_it_matters": (
                    f"{_fmt_int(zero_tot)} people on the list had nothing to pay (0 {unit})."
                    if zero_tot > 0 and s3_status == "Done"
                    else ""
                ),
                "received_rows": [
                    {"info": "People entitled", "meaning": "People due a payment checked in SPAR", "value": f"{_fmt_int(ent_tot)} people"},
                    {"info": "People with nothing to pay", "meaning": "People on the list with 0 entitlement", "value": f"{_fmt_int(zero_tot)} people"},
                ],
                "sent_rows": [
                    {"info": "Bank accounts found", "meaning": "Entitled people with a registered account", "value": spar_sentence},
                    {"info": "Lookup attempts", "meaning": "Number of times Bridge checked SPAR", "value": f"{_fmt_int(acct_attempts)}"},
                ],
                "timeline": [
                    f"{format_short_time(spar_ts, tz_name)} - {spar_sentence}" if s3_status == "Done" else (s3_stuck_msg or "Waiting for SPAR account lookup."),
                ],
                "technical": {
                    "endpoint": "POST /get_disbursement_monitoring_summary",
                    "table": "disbursement_batch_control.fa_resolution_status",
                    "error_code": acct_stage.get("latest_error_code") or "none",
                },
            }
        )

        sb = sponsor_bank_info or {}
        bank_name = str(sb.get("bank_name") or "Configured sponsor bank")
        bank_acct = mask_account_number(sb.get("account_number"))
        funds_avail_words = (
            "Available" if "FUNDS_AVAILABLE" in avail_vals
            else ("Needs attention" if s4_status == "Needs attention" and (fc_stuck_msg or fc_stage.get("latest_error_code"))
                  else ("Not available right now" if s4_status == "Not available right now" else "Waiting"))
        )
        funds_block_words = (
            "Reserved at bank" if "FUNDS_BLOCK_SUCCESS" in blocked_vals
            else ("Needs attention" if s4_status == "Needs attention" and (fb_stuck_msg or fb_stage.get("latest_error_code"))
                  else ("Not available right now" if s4_status == "Not available right now" else "Waiting"))
        )
        fc_attempts = int(fc_stage.get("attempts") or 0)
        fb_attempts = int(fb_stage.get("attempts") or 0)

        steps.append(
            {
                "number": 4,
                "key": "bank_reserve",
                "title": "Funds checked and reserved at the bank",
                "help": "",
                "status": s4_status,
                "tone": _status_tone(s4_status),
                "summary": (
                    s4_stuck_msg
                    if s4_status == "Needs attention"
                    else (
                        f"Sponsor bank confirmed funds are available and reserved {qty_display} for this cycle."
                        if s4_status == "Done"
                        else (unavail_msg or "Bank check details are not available right now." if s4_status == "Not available right now" else "Waiting for the sponsor bank to confirm and reserve funds.")
                    )
                ),
                "key_numbers": (
                    "Not available right now"
                    if s4_status == "Not available right now"
                    else f"{funds_block_words} · {qty_display}"
                ),
                "time_display": (
                    f"Completed {format_local_time(blocked_ts or avail_ts, tz_name, now=now)}"
                    if s4_status == "Done"
                    else ("Not available right now" if s4_status == "Not available right now" else s4_status)
                ),
                "next_hint": "" if s4_status == "Done" else (s4_stuck_msg or unavail_msg or "Waiting for sponsor bank funds reservation."),
                "why_it_matters": "",
                "bank_card": {"bank_name": bank_name, "masked_account": bank_acct, "currency": unit},
                "received_rows": [
                    {"info": "Sponsor bank", "meaning": "Bank holding the programme treasury account", "value": bank_name},
                    {"info": "Treasury account", "meaning": "Masked programme bank account", "value": f"{bank_acct} ({unit})"},
                    {"info": "Amount requested", "meaning": "Total funds needed for entitled people", "value": qty_display},
                ],
                "sent_rows": [
                    {"info": "Funds available check", "meaning": "Whether the treasury account has enough balance", "value": f"{funds_avail_words} ({_fmt_int(fc_attempts)} attempts)"},
                    {"info": "Funds reserved at the bank", "meaning": "Whether the funds are locked for this cycle", "value": f"{funds_block_words} ({_fmt_int(fb_attempts)} attempts)"},
                ],
                "timeline": [
                    f"{format_short_time(avail_ts, tz_name)} - Funds check: {funds_avail_words}.",
                    f"{format_short_time(blocked_ts, tz_name)} - Funds reservation: {funds_block_words}.",
                ],
                "technical": {
                    "endpoints": "POST /check_funds, POST /block_funds",
                    "funds_check_error": fc_stage.get("latest_error_code") or "none",
                    "funds_block_error": fb_stage.get("latest_error_code") or "none",
                },
            }
        )

        disp_attempts = int(disp_stage.get("attempts") or 0)
        no_accounts_zero_sent = (
            s5_status == "Done"
            and shipped_total == 0
            and ent_res is not None
            and int(ent_res) == 0
            and ent_tot > 0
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
                    s5_stuck_msg
                    if s5_status == "Needs attention"
                    else (
                        f"0 payments were sent because none of the {_fmt_int(ent_tot)} entitled people have a registered bank account."
                        if no_accounts_zero_sent
                        else (
                            f"{_fmt_int(shipped_total)} payments were sent to {bank_name}."
                            if s5_status == "Done"
                            else (unavail_msg or "Bank dispatch details are not available right now." if s5_status == "Not available right now" else "Waiting for payments to be dispatched to the sponsor bank.")
                        )
                    )
                ),
                "key_numbers": (
                    "Not available right now"
                    if s5_status == "Not available right now"
                    else f"{_fmt_int(shipped_total)} payments sent"
                ),
                "time_display": (
                    f"Completed {format_local_time(disp_ts, tz_name, now=now)}"
                    if s5_status == "Done" and disp_ts
                    else ("Not available right now" if s5_status == "Not available right now" else s5_status)
                ),
                "next_hint": "" if s5_status == "Done" else (s5_stuck_msg or unavail_msg or "Waiting for Bridge to dispatch payments to the bank."),
                "why_it_matters": "",
                "received_rows": [
                    {"info": "People entitled with accounts", "meaning": "People ready for bank transfer", "value": f"{_fmt_int(ent_res if ent_res is not None else entitled_count)} people"},
                    {"info": "Reserved funds", "meaning": "Amount locked for transfer", "value": qty_display},
                ],
                "sent_rows": [
                    {"info": "Payments sent", "meaning": "Transfer instructions accepted by the bank", "value": f"{_fmt_int(shipped_total)} payments ({_fmt_int(disp_attempts)} dispatch attempts)"},
                ],
                "timeline": [
                    (
                        f"{format_short_time(disp_ts, tz_name)} - 0 payments sent (none of the {_fmt_int(ent_tot)} entitled people have a registered bank account)."
                        if no_accounts_zero_sent and disp_ts
                        else (
                            f"0 payments sent (none of the {_fmt_int(ent_tot)} entitled people have a registered bank account)."
                            if no_accounts_zero_sent
                            else f"{format_short_time(disp_ts, tz_name)} - {_fmt_int(shipped_total)} payments dispatched to {bank_name}."
                        )
                    )
                    if s5_status == "Done"
                    else (s5_stuck_msg or "Waiting for bank dispatch."),
                ],
                "technical": {
                    "endpoint": "POST /initiate_payment",
                    "dispatch_error": disp_stage.get("latest_error_code") or "none",
                },
            }
        )

        stmt_amt_display = _fmt_amount(stmt_matched_amt, unit) if stmt_matched_amt else qty_display
        zero_note = (
            f" Separately, {_fmt_int(zero_tot)} people had nothing to pay"
            + (f" ({_fmt_int(zero_recon_cnt)} zero-amount records closed without a bank transfer)." if zero_recon_cnt > 0 else ".")
            if zero_tot > 0 or zero_recon_cnt > 0
            else ""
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
                    "Nothing to reconcile (0 payments sent, so no bank statement is expected)."
                    if s6_status == "Nothing to reconcile"
                    else (
                        s6_stuck_msg
                        if s6_status == "Needs attention" and reversed_total == 0
                        else (
                            f"{_fmt_int(stmt_matched_cnt)} payments matched on the bank statement ({stmt_amt_display}); {_fmt_int(reversed_total)} reversed.{zero_note}"
                            if s6_status in ("Done", "Needs attention")
                            else (unavail_msg or "Bank statement details are not available right now." if s6_status == "Not available right now" else "Waiting for the bank statement to confirm settled payments.")
                        )
                    )
                ),
                "key_numbers": (
                    "Not available right now"
                    if s6_status == "Not available right now"
                    else (
                        "0 payments sent · 0 matched"
                        if s6_status == "Nothing to reconcile"
                        else f"{_fmt_int(stmt_matched_cnt)} matched on statement · {_fmt_int(reversed_total)} reversed"
                    )
                ),
                "time_display": (
                    f"Completed {format_local_time(stmt_ts, tz_name, now=now)}"
                    if s6_status == "Done" and stmt_ts
                    else (
                        "Nothing to reconcile"
                        if s6_status == "Nothing to reconcile"
                        else ("Not available right now" if s6_status == "Not available right now" else s6_status)
                    )
                ),
                "next_hint": "" if s6_status in ("Done", "Nothing to reconcile") else (s6_stuck_msg or unavail_msg or "Waiting for MT940 bank statement from the bank."),
                "why_it_matters": (
                    f"{_fmt_int(zero_tot)} people on the list had nothing to pay and are tracked separately from bank statement transfers."
                    if zero_tot > 0
                    else ""
                ),
                "received_rows": [
                    {"info": "Payments sent", "meaning": "Transfers submitted to the bank", "value": f"{_fmt_int(shipped_total)} payments"},
                ],
                "sent_rows": [
                    {"info": "Payments matched on statement", "meaning": "Paid transfers confirmed on the bank statement", "value": f"{_fmt_int(stmt_matched_cnt)} payments ({stmt_amt_display})"},
                    {"info": "People with nothing to pay", "meaning": "Zero-amount records closed without bank transfer", "value": f"{_fmt_int(zero_tot)} people ({_fmt_int(zero_recon_cnt)} closed)"},
                    {"info": "Reversed payments", "meaning": "Transfers returned by the bank", "value": f"{_fmt_int(reversed_total)} payments"},
                ],
                "timeline": [
                    "Nothing to reconcile (0 payments sent, so no bank statement is expected)."
                    if s6_status == "Nothing to reconcile"
                    else (
                        f"{format_short_time(stmt_ts, tz_name)} - {_fmt_int(stmt_matched_cnt)} payments matched on the bank statement."
                        if s6_status == "Done"
                        else (s6_stuck_msg or "Waiting for bank statement.")
                    ),
                ],
                "technical": {"endpoint": "POST /account_statement, POST /get_disbursement_monitoring_summary"},
            }
        )

        end_sentences = [
            f"This cash cycle ({cycle_name}) covers {_fmt_int(registrants_count)} people on the list, of whom {_fmt_int(entitled_count)} are entitled to {qty_display} in total.",
            f"PBMS sent 1 envelope covering {_fmt_int(declared_ben)} people to the Bridge.",
            (
                f"{_fmt_int(ent_res)} of {_fmt_int(ent_tot)} entitled people had a registered bank account."
                if ent_res is not None
                else "Account lookup counts are not available right now."
            ),
            f"The sponsor bank ({bank_name}) confirmed funds and {_fmt_int(shipped_total)} payments were sent.",
            f"{_fmt_int(stmt_matched_cnt)} payments have been matched on the bank statement, with {_fmt_int(reversed_total)} reversed.{zero_note}",
            (
                "No failures were reported."
                if not failed_by_category
                else "Issues needing attention: " + "; ".join(f"{k} ({v})" for k, v in failed_by_category.items()) + "."
            ),
        ]
    else:
        # IN-KIND (7 steps)
        ik = bms.get("in_kind_stages") or {}
        ik_areas = ik.get("areas") or []
        geos: List[Dict[str, Any]] = []
        if ik_areas:
            for a in ik_areas:
                geos.append({
                    "administrative_zone_mnemonic_large": a.get("zone_large"),
                    "administrative_zone_mnemonic_small": a.get("zone_small"),
                    "no_of_beneficiaries": a.get("beneficiaries_count"),
                    "total_quantity": a.get("total_quantity"),
                    "warehouse_name": a.get("warehouse_name"),
                    "agency_name": a.get("agency_name"),
                })
        else:
            for s in bridge_statuses:
                geos.extend(s.get("disbursement_batch_control_geos") or [])

        wh_alloc = (
            len({a.get("warehouse_name") for a in ik_areas if a.get("warehouse_name")})
            if ik_areas
            else (sum(int(s.get("no_of_warehouses_allocated") or 0) for s in bridge_statuses) if bridge_ok else 0)
        )
        ag_alloc = (
            len({a.get("agency_name") for a in ik_areas if a.get("agency_name")})
            if ik_areas
            else (sum(int(s.get("no_of_agencies_allocated") or 0) for s in bridge_statuses) if bridge_ok else 0)
        )
        pods_raw = [s.get("no_of_pods_received") for s in bridge_statuses if s.get("no_of_pods_received") is not None] if bridge_ok else []
        if pods_raw:
            pods_received = sum(int(x) for x in pods_raw)
        elif bridge_ok:
            pods_received = int(ik.get("no_of_pods_received") or 0)
        else:
            pods_received = 0
        pod_confirmed_at = ik.get("pod_confirmed_at") if bridge_ok else None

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

        geo_stage = ik.get("geo_resolution") or {}
        wh_stage = ik.get("warehouse_allocation") or {}
        ag_stage = ik.get("agency_allocation") or {}
        geo_ts = geo_stage.get("timestamp") or pbms_ts
        wh_ts = wh_stage.get("timestamp") or pbms_ts
        ag_ts = ag_stage.get("timestamp") or pbms_ts

        for cat, cnt in (bms.get("failure_categories") or {}).items():
            failed_by_category[cat] = failed_by_category.get(cat, 0) + int(cnt or 0)

        notif_logs_int = 0
        has_ik_feed = bool(ik) or bool(bridge_statuses)
        if bridge_unavailable_reason or (envelopes and not has_ik_feed):
            s3 = s4 = s5 = s6 = s7 = "Not available right now"
        else:
            geo_stuck, _ = _evaluate_stage_stuck("geo_resolution", "location resolution", geo_stage, tz_name, now=now)
            wh_stuck, _ = _evaluate_stage_stuck("warehouse_allocation", "warehouse allocation", wh_stage, tz_name, now=now)
            ag_stuck, _ = _evaluate_stage_stuck("agency_allocation", "agency allocation", ag_stage, tz_name, now=now)
            s3 = "Needs attention" if geo_stuck else ("Done" if len(geos) > 0 or str(geo_stage.get("status") or "").upper() == "PROCESSED" else ("Waiting for confirmation" if s2_status == "Done" else "Not started"))
            s4 = "Needs attention" if wh_stuck else ("Done" if wh_alloc > 0 or str(wh_stage.get("status") or "").upper() == "PROCESSED" else ("Waiting for confirmation" if s3 == "Done" else "Not started"))
            s5 = "Needs attention" if ag_stuck else ("Done" if ag_alloc > 0 or str(ag_stage.get("status") or "").upper() == "PROCESSED" else ("Waiting for confirmation" if s4 == "Done" else "Not started"))
            notif_logs = bms.get("notification_log_count") if "notification_log_count" in bms else bms.get("notification_logs_count")
            notif_logs_int = int(notif_logs or 0)
            notif_statuses = []
            for src in (ik_areas if ik_areas else geos):
                for nk in ("warehouse_notification_status", "agency_notification_status"):
                    nv = str(src.get(nk) or "").strip().upper()
                    if nv and nv != "NOT_APPLICABLE":
                        notif_statuses.append(nv)

            if s5 != "Done":
                s6 = "Not started"
            elif notif_logs_int > 0:
                s6 = "Done"
            elif any(st == "PENDING" for st in notif_statuses):
                s6 = "Waiting"
            elif not notif_statuses or all(st == "PROCESSED" for st in notif_statuses):
                s6 = "Skipped in demo"
            else:
                s6 = "Waiting"
            if s5 != "Done":
                s7 = "Not started"
            elif pods_received <= 0:
                s7 = "Waiting for confirmation"
            elif entitled_count > 0 and pods_received >= entitled_count:
                s7 = "Done"
            else:
                s7 = "Partly confirmed"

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

        # Step 6: Partner messages
        if s6 == "Done":
            s6_summary = f"Messages to partners: {_fmt_int(notif_logs_int)} sent."
            s6_key_numbers = f"{_fmt_int(notif_logs_int)} messages sent"
            s6_time_display = f"Completed {format_local_time(ag_ts, tz_name, now=now)}"
            s6_next_hint = ""
            s6_sent_val = f"{_fmt_int(notif_logs_int)} messages sent"
            s6_timeline = [f"{format_short_time(ag_ts, tz_name)} - {_fmt_int(notif_logs_int)} partner messages sent."]
        elif s6 == "Waiting":
            s6_summary = "Partner messages are queued and waiting to be sent."
            s6_key_numbers = "0 messages sent (waiting)"
            s6_time_display = "Waiting for partner messages to be sent"
            s6_next_hint = bridge_unavailable_reason or "Waiting for partner notifications to be dispatched."
            s6_sent_val = "0 messages sent (waiting)"
            s6_timeline = [f"{format_short_time(ag_ts, tz_name)} - Partner notifications pending dispatch."]
        elif s6 == "Skipped in demo":
            s6_summary = "Messages to partners: none sent (notifications are switched off in this demo)."
            s6_key_numbers = "0 messages sent (switched off)"
            s6_time_display = "Skipped (notifications switched off)"
            s6_next_hint = ""
            s6_sent_val = "0 messages sent (notifications are switched off)"
            s6_timeline = [f"{format_short_time(ag_ts, tz_name)} - Notification step skipped (demo suppression active)."]
        else:
            s6_summary = "Messages to partners: not started."
            s6_key_numbers = "0 messages sent"
            s6_time_display = "Not started"
            s6_next_hint = bridge_unavailable_reason or "Waiting for field agency assignment first."
            s6_sent_val = "0 messages sent"
            s6_timeline = ["Waiting for field agency assignment first."]

        steps.append(
            {
                "number": 6,
                "key": "notifications",
                "title": "Partner messages",
                "help": "",
                "status": s6,
                "tone": _status_tone(s6),
                "summary": s6_summary,
                "key_numbers": s6_key_numbers,
                "time_display": s6_time_display,
                "next_hint": s6_next_hint,
                "why_it_matters": (
                    f"Even though {_fmt_int(wh_alloc)} warehouses, {_fmt_int(ag_alloc)} agencies, and {_fmt_int(registrants_count)} beneficiaries are marked ready internally, no SMS or email messages were sent because demo notifications are turned off."
                    if s6 == "Skipped in demo"
                    else ""
                ),
                "received_rows": [
                    {"info": "Assigned partners", "meaning": "Warehouses and agencies ready for notification", "value": f"{_fmt_int(wh_alloc)} warehouses, {_fmt_int(ag_alloc)} agencies"},
                    {"info": "Contact details", "meaning": "Partner and beneficiary contact channels", "value": "Suppressed in demo mode (not sent)" if s6 == "Skipped in demo" else "Partner contact channels"},
                ],
                "sent_rows": [
                    {"info": "Messages to partners", "meaning": "Actual notifications dispatched", "value": s6_sent_val},
                ],
                "timeline": s6_timeline,
                "technical": {"flag": "SUPPRESS_NOTIFICATIONS=true", "table": f"notification_logs ({_fmt_int(notif_logs_int)} rows)"},
            }
        )

        # Step 7: Delivery confirmed (POD)
        if s7 == "Not available right now":
            s7_time_display = "Not available right now"
            s7_timeline = ["Delivery confirmation is not available right now."]
        elif s7 == "Not started":
            s7_time_display = "Not started"
            s7_timeline = ["Waiting for field agency assignment first."]
        elif pods_received <= 0:
            s7_time_display = "Waiting for confirmation"
            s7_timeline = ["Waiting for proof of delivery from field agencies."]
        elif s7 == "Partly confirmed":
            s7_time_display = f"Partly confirmed ({_fmt_int(pods_received)} of {_fmt_int(entitled_count)})"
            s7_timeline = [
                f"{_fmt_int(pods_received)} of {_fmt_int(entitled_count)} deliveries confirmed so far; waiting for remaining confirmations."
            ]
        else:
            s7_time_display = (
                f"Confirmed {format_local_time(pod_confirmed_at, tz_name, now=now, include_relative=False)}"
                if pod_confirmed_at
                else "Confirmed"
            )
            s7_timeline = [
                f"{format_short_time(pod_confirmed_at, tz_name)} - All {_fmt_int(pods_received)} of {_fmt_int(entitled_count)} deliveries confirmed."
                if pod_confirmed_at
                else f"All {_fmt_int(pods_received)} of {_fmt_int(entitled_count)} deliveries confirmed."
            ]

        if pods_received <= 0:
            pod_end_sentence = (
                f"Deliveries confirmed so far: 0 of {_fmt_int(entitled_count)}; waiting for proof of delivery from field agencies."
            )
        elif entitled_count > 0 and pods_received >= entitled_count:
            pod_end_sentence = (
                f"All {_fmt_int(entitled_count)} of {_fmt_int(entitled_count)} deliveries confirmed."
            )
        else:
            pod_end_sentence = (
                f"{_fmt_int(pods_received)} of {_fmt_int(entitled_count)} deliveries confirmed so far."
            )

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
                "time_display": s7_time_display,
                "next_hint": "" if s7 == "Done" else (bridge_unavailable_reason or "Waiting for field agencies to submit proof of delivery."),
                "why_it_matters": "",
                "received_rows": [
                    {"info": "People entitled", "meaning": "People scheduled to receive kits", "value": f"{_fmt_int(entitled_count)} people ({qty_display})"},
                ],
                "sent_rows": [
                    {"info": "Deliveries confirmed", "meaning": "Signed or scanned proofs of delivery received", "value": f"{_fmt_int(pods_received)} of {_fmt_int(entitled_count)}"},
                ],
                "timeline": s7_timeline,
                "technical": {"endpoint": "POST /confirm_delivery, POST /get_disbursement_monitoring_summary (proof of delivery count)"},
            }
        )

        end_sentences = [
            f"This in-kind cycle ({cycle_name}) checked {_fmt_int(registrants_count)} people on the list; {_fmt_int(entitled_count)} are entitled to {qty_display} and {_fmt_int(not_entitled_count)} are not entitled.",
            f"PBMS sent 1 envelope covering {_fmt_int(declared_ben)} people to the Bridge.",
            f"The Bridge identified {len(geos)} settlement locations and assigned {_fmt_int(wh_alloc)} warehouses and {_fmt_int(ag_alloc)} field agencies.",
            "Partner and beneficiary messages are switched off in this demo (0 messages sent).",
            pod_end_sentence,
            (
                "No failures were reported."
                if not failed_by_category
                else "Issues needing attention: " + "; ".join(f"{k} ({v})" for k, v in failed_by_category.items()) + "."
            ),
        ]

    # Ensure only the FIRST non-Done (and non-Skipped) step shows a "Next:" hint
    saw_first_active = False
    for st in steps:
        if st["status"] in ("Done", "Skipped in demo"):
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
        f"  <div class='pm-end'>"
        "    <div style='display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:6px;'>"
        "      <div style='font-weight:700;font-size:14px;color:#0f172a;'>Final Report</div>"
        "      <div style='display:flex;gap:8px;align-items:center;'>"
        f"        <a href='/pbms/final-report/{int(payload.get('wizard_id') or 0)}' target='_blank' rel='noopener noreferrer' class='btn btn-secondary btn-sm' style='text-decoration:none;'>View report</a>"
        f"        <a href='/pbms/final-report/{int(payload.get('wizard_id') or 0)}/pdf' class='btn btn-primary btn-sm' style='text-decoration:none;'>Download PDF</a>"
        "      </div>"
        "    </div>"
        f"    {end_paragraphs}"
        "  </div>"
        "  <details class='pm-it-support' data-it-support='1'>"
        "    <summary>For IT support: technical names</summary>"
        f"    <ul style='margin:6px 0 0 18px;'>{''.join(it_items)}</ul>"
        "  </details>"
        "</div>"
    )
