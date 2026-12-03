import ast
import csv
import io
from typing import Any, Dict, Iterable, List, Optional, Tuple


def _coerce_value(val: Any) -> Any:
    if isinstance(val, str):
        return val
    return val


def _compare_clause(record: Dict[str, Any], field_name: str, op: str, expected: Any) -> bool:
    actual = record.get(field_name)
    op_l = (op or "=").strip().lower()

    if op_l in ("=", "=="):
        if expected is False and actual in (None, False, ""):
            return True
        if isinstance(actual, str) and isinstance(expected, str):
            return actual.strip() == expected.strip()
        return actual == expected
    if op_l in ("!=", "<>"):
        return not _compare_clause(record, field_name, "=", expected)
    if op_l == "ilike":
        if actual in (None, False):
            return False
        return str(expected or "").lower() in str(actual).lower()
    if op_l == "not ilike":
        if actual in (None, False):
            return True
        return str(expected or "").lower() not in str(actual).lower()
    if op_l == "like":
        if actual in (None, False):
            return False
        return str(expected or "") in str(actual)
    if op_l == "not like":
        if actual in (None, False):
            return True
        return str(expected or "") not in str(actual)
    if op_l == "in":
        seq = expected if isinstance(expected, (list, tuple, set)) else [expected]
        return actual in seq
    if op_l == "not in":
        seq = expected if isinstance(expected, (list, tuple, set)) else [expected]
        return actual not in seq

    # Ordering operators
    try:
        if actual is None or actual is False or expected is None or expected is False:
            return False
        if isinstance(actual, (int, float)) and isinstance(expected, (int, float)):
            a_cmp, e_cmp = float(actual), float(expected)
        else:
            a_cmp, e_cmp = str(actual), str(expected)
        if op_l == ">":
            return a_cmp > e_cmp
        if op_l == ">=":
            return a_cmp >= e_cmp
        if op_l == "<":
            return a_cmp < e_cmp
        if op_l == "<=":
            return a_cmp <= e_cmp
    except (TypeError, ValueError):
        return False
    return False


def parse_domain(domain_input: Any) -> List[Any]:
    """Parse an Odoo domain string or list; malformed non-empty input is rejected."""
    if domain_input is None or domain_input == "" or domain_input == [] or domain_input == ():
        return []
    if isinstance(domain_input, (list, tuple)):
        return list(domain_input)
    if isinstance(domain_input, str):
        raw = domain_input.strip()
        if not raw or raw == "[]":
            return []
        try:
            parsed = ast.literal_eval(raw)
        except (ValueError, SyntaxError, TypeError) as exc:
            raise ValueError("Invalid eligibility domain syntax") from exc
        if isinstance(parsed, (list, tuple)):
            return list(parsed)
        raise ValueError("Eligibility domain must be a list or tuple")
    raise ValueError("Eligibility domain must be a string, list or tuple")


def evaluate_domain_expression(
    record: Dict[str, Any], domain_input: Any
) -> Tuple[bool, List[str]]:
    """Evaluate a Polish-prefix Odoo domain against a record dict.

    Invalid or incomplete expressions fail closed. Returns
    (matched, failed_clause_descriptions).
    """
    try:
        tokens = parse_domain(domain_input)
    except ValueError as exc:
        return False, [str(exc)]
    if not tokens:
        return True, []

    failed_clauses: List[str] = []
    invalid_expression: List[str] = []

    def _eval_node(idx: int) -> Tuple[bool, int]:
        if idx >= len(tokens):
            invalid_expression.append("Incomplete eligibility domain expression")
            return False, idx
        tok = tokens[idx]
        if tok == "!":
            if idx + 1 >= len(tokens):
                invalid_expression.append("Incomplete NOT expression in eligibility domain")
                return False, idx + 1
            sub_ok, next_idx = _eval_node(idx + 1)
            return (not sub_ok), next_idx
        if tok in ("|", "&"):
            left_ok, mid_idx = _eval_node(idx + 1)
            right_ok, next_idx = _eval_node(mid_idx)
            return (left_ok or right_ok) if tok == "|" else (left_ok and right_ok), next_idx
        if isinstance(tok, (list, tuple)) and len(tok) == 3:
            field_name, op, expected = tok
            ok = _compare_clause(record, str(field_name), str(op), expected)
            if not ok:
                actual_disp = record.get(str(field_name))
                failed_clauses.append(
                    f"{field_name} {op} {expected!r} (got {actual_disp!r})"
                )
            return ok, idx + 1
        invalid_expression.append(f"Invalid eligibility domain token: {tok!r}")
        return False, idx + 1

    # Implicit top-level AND across remaining root expressions.
    pos = 0
    overall = True
    while pos < len(tokens):
        sub_ok, pos = _eval_node(pos)
        if not sub_ok:
            overall = False
    if invalid_expression:
        return False, failed_clauses + invalid_expression
    if overall:
        return True, []
    return False, failed_clauses


def evaluate_beneficiary_eligibility(
    record: Dict[str, Any],
    eligibility_rules: Iterable[Dict[str, Any]],
    zero_entitlement: bool = False,
    error_reason: Optional[str] = None,
) -> Dict[str, Any]:
    """Evaluate programme eligibility rules and baseline registry checks on a beneficiary."""
    reasons: List[str] = []

    rec_status = str(record.get("record_status") or "").strip().lower()
    if rec_status and rec_status in ("inactive", "deleted", "archived", "disabled"):
        reasons.append(f"Record status is '{record.get('record_status')}'")

    lifecycle = str(record.get("lifecycle_status") or "").strip().lower()
    if lifecycle and lifecycle in ("deceased", "exited", "closed"):
        reasons.append(f"Lifecycle status is '{record.get('lifecycle_status')}'")

    if not record.get("foundational_id") and not record.get("functional_record_id"):
        reasons.append("Missing both Foundational ID and Functional ID")

    for rule in eligibility_rules or []:
        rule_name = rule.get("name") or "Eligibility Rule"
        matched, clauses = evaluate_domain_expression(record, rule.get("pbms_domain"))
        if not matched:
            detail = "; ".join(clauses[:3]) if clauses else "Unmet domain criteria"
            reasons.append(f"Failed rule '{rule_name}': {detail}")

    if zero_entitlement:
        reasons.append("Zero entitlement / excluded from disbursement allocation")
    if error_reason:
        reasons.append(str(error_reason))

    eligible = len(reasons) == 0
    return {
        "eligible": eligible,
        "status": "ELIGIBLE" if eligible else "INELIGIBLE",
        "reasons": reasons,
    }


def detect_duplicate_beneficiaries(records: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """Detect possible duplicate beneficiaries across Foundational ID, Functional ID, and Name+DOB+Gender."""
    by_foundational: Dict[str, List[int]] = {}
    by_functional: Dict[str, List[int]] = {}
    by_demographics: Dict[Tuple[str, str, str], List[int]] = {}

    for idx, rec in enumerate(records):
        rec_key = str(rec.get("internal_record_id") or rec.get("functional_record_id") or idx)
        fid = str(rec.get("foundational_id") or "").strip().lower()
        func_id = str(rec.get("functional_record_id") or "").strip().lower()
        name = " ".join(str(rec.get("record_name") or "").strip().lower().split())
        dob = str(rec.get("birth_date") or "").strip()
        gender = str(rec.get("gender") or "").strip().lower()

        if fid:
            by_foundational.setdefault(fid, []).append(idx)
        if func_id:
            by_functional.setdefault(func_id, []).append(idx)
        if name and dob:
            by_demographics.setdefault((name, dob, gender), []).append(idx)

    dup_map: Dict[str, Dict[str, Any]] = {}
    for idx, rec in enumerate(records):
        rec_key = str(rec.get("internal_record_id") or rec.get("functional_record_id") or idx)
        dup_reasons: List[str] = []
        fid = str(rec.get("foundational_id") or "").strip().lower()
        func_id = str(rec.get("functional_record_id") or "").strip().lower()
        name = " ".join(str(rec.get("record_name") or "").strip().lower().split())
        dob = str(rec.get("birth_date") or "").strip()
        gender = str(rec.get("gender") or "").strip().lower()

        if fid and len(by_foundational.get(fid, [])) > 1:
            dup_reasons.append(f"Duplicate Foundational ID ({rec.get('foundational_id')})")
        if func_id and len(by_functional.get(func_id, [])) > 1:
            dup_reasons.append(f"Duplicate Functional ID ({rec.get('functional_record_id')})")
        if name and dob and len(by_demographics.get((name, dob, gender), [])) > 1:
            dup_reasons.append("Duplicate Name + Birth Date + Gender")

        dup_map[rec_key] = {
            "is_duplicate": len(dup_reasons) > 0,
            "duplicate_reason": "; ".join(dup_reasons),
        }
    return dup_map


def _safe_csv_cell(val: Any) -> str:
    text = "" if val is None or val is False else str(val)
    if text and text[0] in ("=", "+", "-", "@"):
        return "'" + text
    return text


def export_beneficiaries_to_csv(records: Iterable[Dict[str, Any]]) -> str:
    """Serialize beneficiary rows cleanly to CSV text."""
    out = io.StringIO()
    writer = csv.writer(out)
    headers = [
        "Internal Record ID",
        "Functional ID",
        "Foundational ID",
        "Full Name",
        "Gender",
        "Birth Date",
        "Nationality",
        "Legal Status",
        "Eligibility Status",
        "Ineligibility / Rejection Reasons",
        "Potential Duplicate",
        "Duplicate Details",
    ]
    writer.writerow(headers)
    for rec in records:
        writer.writerow([
            _safe_csv_cell(rec.get("internal_record_id")),
            _safe_csv_cell(rec.get("functional_record_id")),
            _safe_csv_cell(rec.get("foundational_id")),
            _safe_csv_cell(rec.get("record_name")),
            _safe_csv_cell(rec.get("gender")),
            _safe_csv_cell(rec.get("birth_date")),
            _safe_csv_cell(rec.get("nationality")),
            _safe_csv_cell(rec.get("legal_status")),
            _safe_csv_cell(rec.get("eligibility_status") or "ELIGIBLE"),
            _safe_csv_cell("; ".join(rec.get("ineligibility_reasons") or [])),
            "Yes" if rec.get("is_duplicate") else "No",
            _safe_csv_cell(rec.get("duplicate_reason")),
        ])
    return out.getvalue()
