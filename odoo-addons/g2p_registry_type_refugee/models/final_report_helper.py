"""Form-style Final Report data builder, filename helper, and HTML renderer.

Reuses the Monitoring tab payload (`get_monitoring_payload()`) so every count,
amount, status, and attention item in the Final Report agrees with Monitoring.
Strictly PII-free: no beneficiary names, phones, emails, addresses, IDs, or
unmasked account numbers.
"""

from __future__ import annotations

import html
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from .process_monitoring_helper import (
    _fmt_int,
    assert_no_pii_in_payload,
    format_local_time,
)

_SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9_-]+")
_UNDERSCORE_RE = re.compile(r"[A-Za-z0-9]+_[A-Za-z0-9_]+")
_FORBIDDEN_TOKENS_RE = re.compile(
    r"\b(?:MARRIED|SINGLE|DIVORCED|WIDOWED|COMMODITY|CASH_DIGITAL|CASH_PHYSICAL|PENDING|PROCESSED|NOT_APPLICABLE|FUNDS_AVAILABLE|FUNDS_BLOCK_SUCCESS|None|null|UTC)\b"
)
_LONG_UUID_RE = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")


def _short_program_slug(program_name: str) -> str:
    words = [w for w in re.split(r"[^A-Za-z0-9]+", str(program_name or "").strip()) if w]
    if not words:
        return "Programme"
    if len(words) == 1:
        return words[0][:24]
    # Use acronym if multi-word programme name (e.g., RICAP, RWCNSP)
    acronym = "".join(w[0].upper() for w in words if w.lower() not in ("of", "and", "the", "for", "&"))
    return acronym[:16] if len(acronym) >= 3 else "_".join(words)[:24]


def build_final_report_filename(
    program_name: str,
    cycle_name: str,
    generated_at: Optional[datetime] = None,
    tz_name: str = "Asia/Kolkata",
) -> str:
    """Return safe PDF filename: Final_Report_<prog>_<cycle>_<YYYY-MM-DD>.pdf."""
    prog_part = _SAFE_NAME_RE.sub("_", _short_program_slug(program_name)).strip("_") or "Programme"
    cyc_part = _SAFE_NAME_RE.sub("_", str(cycle_name or "Cycle").strip()).strip("_") or "Cycle"
    dt = generated_at or datetime.now(timezone.utc)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    try:
        from zoneinfo import ZoneInfo

        date_str = dt.astimezone(ZoneInfo(tz_name or "Asia/Kolkata")).strftime("%Y-%m-%d")
    except Exception:
        date_str = dt.strftime("%Y-%m-%d")
    return f"Final_Report_{prog_part}_{cyc_part}_{date_str}.pdf"


def _row_value(step: Dict[str, Any], bucket: str, info_prefix: str) -> str:
    for row in step.get(bucket) or []:
        if str(row.get("info") or "").lower().startswith(info_prefix.lower()):
            val = str(row.get("value") or "").strip()
            if val:
                return val
    return ""


def _human_approval_status(raw: str) -> str:
    up = str(raw or "").strip().upper()
    return {
        "APPROVED": "Approved",
        "PENDING": "Pending approval",
        "REJECTED": "Rejected",
    }.get(up, "In progress")


def build_final_report_payload(
    *,
    monitoring_payload: Dict[str, Any],
    cycle_meta: Dict[str, Any],
    generated_by: str,
    user_tz: str = "Asia/Kolkata",
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Build form-style Final Report payload from the Monitoring tab payload."""
    tz_name = (user_tz or "").strip() or "Asia/Kolkata"
    now_utc = now or datetime.now(timezone.utc)
    if now_utc.tzinfo is None:
        now_utc = now_utc.replace(tzinfo=timezone.utc)

    steps = monitoring_payload.get("steps") or []
    step_by_key = {s.get("key"): s for s in steps}
    is_inkind = bool(monitoring_payload.get("is_inkind"))
    unit = str(monitoring_payload.get("unit") or ("kits" if is_inkind else "UGX"))
    end_rep = monitoring_payload.get("end_report") or {}
    unavail_reason = monitoring_payload.get("bridge_unavailable_reason")

    s1 = step_by_key.get("pbms_cycle") or {}
    s2 = step_by_key.get("envelope_batch") or {}

    # Overall completion status
    if is_inkind:
        core_keys = ("pbms_cycle", "envelope_batch", "geo_resolution", "warehouse_allocation", "agency_allocation")
        all_core_done = all((step_by_key.get(k) or {}).get("status") == "Done" for k in core_keys)
        s7 = step_by_key.get("delivery_pod") or {}
        s7_status = s7.get("status")
        if all_core_done and s7_status == "Done":
            status_line = "Complete"
        elif all_core_done:
            pod_val = _row_value(s7, "sent_rows", "Deliveries confirmed") or "0 of 0"
            status_line = f"Awaiting delivery confirmation ({pod_val})"
        else:
            status_line = "In progress: figures may still change"
    else:
        core_keys = ("pbms_cycle", "envelope_batch", "spar_lookup", "bank_reserve", "bank_send")
        all_core_done = all((step_by_key.get(k) or {}).get("status") == "Done" for k in core_keys)
        s6_status = (step_by_key.get("reconciliation") or {}).get("status")
        status_line = "Complete" if (all_core_done and s6_status in ("Done", "Nothing to reconcile")) else "In progress: figures may still change"

    gen_time_str = format_local_time(now_utc.isoformat(), tz_name, now=now_utc)
    staff_name = str(generated_by or "Staff").strip() or "Staff"

    prog_name = str(cycle_meta.get("program_name") or "Not available").strip()
    cycle_name = str(cycle_meta.get("cycle_name") or "Not available").strip()
    benefit_label = (
        f"Maternal kit ({unit})" if is_inkind else f"Digital cash ({unit})"
    )
    created_on = (
        format_local_time(str(cycle_meta.get("created_on")), tz_name, now=now_utc)
        if cycle_meta.get("created_on")
        else "Not available"
    )
    created_by = str(cycle_meta.get("created_by") or "Not available").strip()
    approved_on = (
        format_local_time(str(cycle_meta.get("approved_on")), tz_name, now=now_utc)
        if cycle_meta.get("approved_on")
        else "Not available"
    )
    approval_label = _human_approval_status(str(cycle_meta.get("approval_status") or ""))

    env_ref = _row_value(s2, "received_rows", "Envelope reference") or "Not available"
    if len(env_ref) > 8 and "-" in env_ref:
        env_ref = env_ref[:8]

    people_list = _row_value(s1, "received_rows", "People on the list") or f"{_fmt_int(cycle_meta.get('beneficiary_count') or 0)} people"
    people_entitled = _row_value(s1, "received_rows", "People entitled") or f"{_fmt_int(end_rep.get('people_entitled') or 0)} people"
    people_not_entitled = _row_value(s1, "received_rows", "People not entitled") or "0 people"

    total_declared = (
        _row_value(s2, "received_rows", "Quantity declared")
        or str(end_rep.get("quantity_display") or "Not available")
    )
    qty_dist = (
        _row_value(s1, "received_rows", "Quantity distribution")
        or "Not available"
    )

    sections: List[Dict[str, Any]] = [
        {
            "heading": "Cycle details",
            "rows": [
                {"label": "Programme", "value": prog_name},
                {"label": "Benefit", "value": benefit_label},
                {"label": "Cycle", "value": cycle_name},
                {"label": "Created on", "value": created_on},
                {"label": "Created by", "value": created_by},
                {"label": "Approved on", "value": approved_on},
                {"label": "Status", "value": approval_label},
                {"label": "Envelope reference", "value": env_ref},
            ],
        },
        {
            "heading": "People",
            "rows": [
                {"label": "People on the list", "value": people_list},
                {"label": "People entitled", "value": people_entitled},
                {"label": "People not entitled", "value": people_not_entitled},
            ],
        },
        {
            "heading": "Amounts",
            "rows": [
                {"label": "Total declared", "value": total_declared},
                {"label": "Amount or quantity per person", "value": qty_dist},
            ],
        },
    ]

    if not is_inkind:
        s3 = step_by_key.get("spar_lookup") or {}
        s5 = step_by_key.get("bank_send") or {}
        s6 = step_by_key.get("reconciliation") or {}

        if unavail_reason or s3.get("status") == "Not available right now":
            acct_val = "Not available right now"
            sent_val = "Not available right now"
            matched_val = "Not available right now"
            rev_val = "Not available right now"
            not_paid_val = "Not available right now"
        else:
            ent_cnt = int(end_rep.get("people_entitled") or 0)
            s3_sum = str(s3.get("summary") or "")
            # Extract "X of Y" from Step 3 summary if present
            m_acct = re.search(r"(\d[\d,]*)\s+of\s+(\d[\d,]*)\s+entitled", s3_sum)
            if m_acct:
                resolved_n = int(m_acct.group(1).replace(",", ""))
                ent_tot_n = int(m_acct.group(2).replace(",", ""))
                acct_val = f"{_fmt_int(resolved_n)} of {_fmt_int(ent_tot_n)}"
                unres_n = max(0, ent_tot_n - resolved_n)
            elif ent_cnt == 0:
                acct_val = "0 of 0"
                unres_n = 0
            else:
                acct_val = _row_value(s3, "sent_rows", "Bank account") or "Not available"
                unres_n = 0

            sent_cnt_raw = _row_value(s5, "sent_rows", "Payments sent") or "0 payments"
            m_sent = re.search(r"(\d[\d,]*)\s+payments", sent_cnt_raw)
            sent_n = int(m_sent.group(1).replace(",", "")) if m_sent else 0
            matched_raw = _row_value(s6, "sent_rows", "Payments matched") or _row_value(s6, "sent_rows", "Bank statement matched") or "0 payments"
            m_amt = re.search(r"\(([^)]+)\)", matched_raw)
            if sent_n > 0 and m_amt:
                sent_val = f"{_fmt_int(sent_n)} payments ({m_amt.group(1)})"
            else:
                sent_val = f"{_fmt_int(sent_n)} payments"
            matched_val = matched_raw if s6.get("status") == "Done" else ("Not started" if s6.get("status") == "Not started" else "Waiting for bank statement")
            rev_val = _row_value(s6, "sent_rows", "Reversed payments") or "0 payments"

            if ent_cnt == 0:
                not_paid_val = "0 people (no one on the list is entitled)"
            elif unres_n > 0:
                not_paid_val = f"{_fmt_int(unres_n)} people (no registered bank account)"
            elif s5.get("status") in ("Not started", "Waiting for confirmation"):
                not_paid_val = f"{_fmt_int(ent_cnt)} people (waiting for bank dispatch)"
            else:
                not_paid_val = "0 people"

        sections.append(
            {
                "heading": "Cash payments",
                "rows": [
                    {"label": "Entitled people with a registered bank account", "value": acct_val},
                    {"label": "Payments sent", "value": sent_val},
                    {"label": "Payments matched on the bank statement", "value": matched_val},
                    {"label": "Payments reversed", "value": rev_val},
                    {"label": "Entitled people not paid", "value": not_paid_val},
                ],
            }
        )
    else:
        s3 = step_by_key.get("geo_resolution") or {}
        s4 = step_by_key.get("warehouse_allocation") or {}
        s5 = step_by_key.get("agency_allocation") or {}
        s6 = step_by_key.get("notifications") or {}
        s7 = step_by_key.get("delivery_pod") or {}

        if unavail_reason or s3.get("status") == "Not available right now":
            loc_val = wh_val = ag_val = pod_val = "Not available right now"
            msg_val = "Switched off in this demo (0 messages sent)"
        else:
            loc_val = _row_value(s3, "sent_rows", "Locations identified") or "Not available"
            wh_cnt = _row_value(s4, "sent_rows", "Warehouses assigned") or "0 warehouses"
            wh_alloc = re.sub(r"_+", " ", _row_value(s4, "sent_rows", "Allocation by warehouse") or "").strip()
            wh_val = f"{wh_cnt} ({wh_alloc})" if wh_alloc and wh_alloc != "Pending" else wh_cnt
            ag_cnt = _row_value(s5, "sent_rows", "Agencies assigned") or "0 agencies"
            ag_alloc = re.sub(r"_+", " ", _row_value(s5, "sent_rows", "Allocation by agency") or "").strip()
            ag_val = f"{ag_cnt} ({ag_alloc})" if ag_alloc and ag_alloc != "Pending" else ag_cnt
            pod_val = _row_value(s7, "sent_rows", "Deliveries confirmed") or "0 of 0"
            msg_val = _row_value(s6, "sent_rows", "Messages to partners") or "Switched off in this demo (0 messages sent)"

        sections.append(
            {
                "heading": "In-kind distribution",
                "rows": [
                    {"label": "Locations identified", "value": loc_val},
                    {"label": "Warehouses assigned", "value": wh_val},
                    {"label": "Agencies assigned", "value": ag_val},
                    {"label": "Deliveries confirmed", "value": pod_val},
                    {"label": "Partner messages", "value": msg_val},
                ],
            }
        )

    # Attention items
    attention_items: List[str] = []
    failed_cats = end_rep.get("failed_by_category") or {}
    for cat, cnt in failed_cats.items():
        attention_items.append(f"{cat}: {_fmt_int(cnt)}")
    for st in steps:
        if st.get("status") == "Needs attention" and st.get("summary"):
            msg = str(st["summary"]).strip()
            if msg not in attention_items:
                attention_items.append(msg)
    if unavail_reason:
        attention_items.append(str(unavail_reason))
    if not attention_items:
        attention_items = ["Nothing needs attention"]

    sections.append(
        {
            "heading": "Attention items",
            "rows": [{"label": f"Item {i + 1}" if len(attention_items) > 1 else "Status", "value": item} for i, item in enumerate(attention_items)],
        }
    )

    cyc_id = monitoring_payload.get("cycle_id") or cycle_meta.get("cycle_id") or "0"
    env_tag = env_ref if env_ref != "Not available" else "none"
    report_ref = f"FR-{env_tag}-{cyc_id}"

    payload = {
        "title": "Final Report",
        "status_line": status_line,
        "generated_line": f"Report generated on {gen_time_str} by {staff_name}",
        "sections": sections,
        "report_ref": report_ref,
        "privacy_footer": "This report contains no personal data",
        "filename": build_final_report_filename(prog_name, cycle_name, now_utc, tz_name),
        "wizard_id": int(monitoring_payload.get("wizard_id") or 0),
    }
    assert_no_pii_in_payload(payload)
    return payload


def render_final_report_html(payload: Dict[str, Any], *, include_toolbar: bool = True) -> str:
    """Render clean A4 portrait form-style HTML for Final Report."""
    esc = html.escape
    wid = int(payload.get("wizard_id") or 0)
    toolbar = ""
    if include_toolbar:
        toolbar = (
            "<div class='fr-toolbar no-print'>"
            "  <button type='button' onclick='window.print()' class='fr-btn'>Print</button>"
            f"  <a href='/pbms/final-report/{wid}/pdf' class='fr-btn fr-btn-primary'>Download PDF</a>"
            "</div>"
        )

    sec_html: List[str] = []
    for sec in payload.get("sections") or []:
        rows_html = "".join(
            "<tr>"
            f"<td class='fr-lbl'>{esc(str(r['label']))}</td>"
            f"<td class='fr-val'>{esc(str(r['value']))}</td>"
            "</tr>"
            for r in (sec.get("rows") or [])
        )
        sec_html.append(
            "<div class='fr-section'>"
            f"  <h2>{esc(str(sec['heading']))}</h2>"
            f"  <table class='fr-tbl'><tbody>{rows_html}</tbody></table>"
            "</div>"
        )

    status_cls = "fr-status-done" if payload.get("status_line") == "Complete" else "fr-status-prog"

    return (
        "<!doctype html><html><head><meta charset='utf-8'>"
        f"<title>{esc(str(payload.get('title') or 'Final Report'))}</title>"
        "<style>"
        "@page { size: A4 portrait; margin: 16mm 14mm 16mm 14mm; }"
        "body{font-family:Arial,Helvetica,sans-serif;color:#0f172a;background:#f8fafc;margin:0;padding:16px;font-size:12px;line-height:1.45;}"
        ".fr-page{max-width:760px;margin:0 auto;background:#fff;border:1px solid #cbd5e1;border-radius:6px;padding:24px 28px;}"
        ".fr-toolbar{max-width:760px;margin:0 auto 12px auto;display:flex;justify-content:flex-end;gap:8px;}"
        ".fr-btn{padding:6px 14px;border:1px solid #cbd5e1;border-radius:5px;background:#fff;color:#0f172a;text-decoration:none;font-size:13px;cursor:pointer;}"
        ".fr-btn-primary{background:#1d4ed8;border-color:#1d4ed8;color:#fff;}"
        ".fr-header{border-bottom:2px solid #0f172a;padding-bottom:10px;margin-bottom:16px;}"
        ".fr-title-row{display:flex;justify-content:space-between;align-items:center;gap:12px;}"
        ".fr-title-row h1{margin:0;font-size:20px;color:#0f172a;}"
        ".fr-status{padding:3px 10px;border-radius:12px;font-size:12px;font-weight:600;}"
        ".fr-status-done{background:#dcfce7;color:#166534;}"
        ".fr-status-prog{background:#fef3c7;color:#92400e;}"
        ".fr-meta{margin-top:6px;font-size:12px;color:#475569;}"
        ".fr-section{margin-bottom:14px;page-break-inside:avoid;}"
        ".fr-section h2{font-size:13px;text-transform:uppercase;letter-spacing:.03em;color:#334155;border-bottom:1px solid #e2e8f0;padding-bottom:4px;margin:0 0 6px 0;}"
        ".fr-tbl{width:100%;border-collapse:collapse;}"
        ".fr-tbl td{padding:5px 8px;border-bottom:1px solid #f1f5f9;vertical-align:top;}"
        ".fr-lbl{width:42%;font-weight:600;color:#334155;}"
        ".fr-val{width:58%;color:#0f172a;word-break:break-word;}"
        ".fr-footer{margin-top:18px;padding-top:10px;border-top:1px solid #cbd5e1;display:flex;justify-content:space-between;font-size:11px;color:#64748b;}"
        "@media print{body{background:#fff;padding:0;}.fr-page{border:none;border-radius:0;padding:0;max-width:none;}.no-print{display:none!important;}}"
        "</style></head><body>"
        f"{toolbar}"
        "<div class='fr-page'>"
        "  <div class='fr-header'>"
        "    <div class='fr-title-row'>"
        f"      <h1>{esc(str(payload.get('title') or 'Final Report'))}</h1>"
        f"      <span class='fr-status {status_cls}'>{esc(str(payload.get('status_line') or ''))}</span>"
        "    </div>"
        f"    <div class='fr-meta'>{esc(str(payload.get('generated_line') or ''))}</div>"
        "  </div>"
        f"  {''.join(sec_html)}"
        "  <div class='fr-footer'>"
        f"    <span>Reference: {esc(str(payload.get('report_ref') or ''))}</span>"
        f"    <span>{esc(str(payload.get('privacy_footer') or ''))}</span>"
        "  </div>"
        "</div>"
        "</body></html>"
    )


def assert_final_report_clean(payload: Dict[str, Any], html_str: str) -> None:
    """Verify zero PII, no underscores, no raw codes, and no long UUIDs in visible text."""
    assert_no_pii_in_payload(payload)
    cleaned = re.sub(r"<style.*?</style>", "", html_str, flags=re.S)
    cleaned = re.sub(r"<[^>]+>", " ", cleaned)
    vis = re.sub(r"\s+", " ", cleaned).strip()
    assert not _UNDERSCORE_RE.findall(vis), f"Underscores in report: {_UNDERSCORE_RE.findall(vis)}"
    assert not _FORBIDDEN_TOKENS_RE.findall(vis), f"Raw codes in report: {_FORBIDDEN_TOKENS_RE.findall(vis)}"
    assert not _LONG_UUID_RE.findall(vis), f"Long UUID in report: {_LONG_UUID_RE.findall(vis)}"
