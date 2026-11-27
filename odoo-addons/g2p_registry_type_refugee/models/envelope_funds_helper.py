import ast
import json
import re
from typing import Iterable, Optional, Union


def parse_entitled_count_from_batches(
    batch_disbursements_list: Iterable[Union[str, list, None]],
) -> Optional[int]:
    """Count disbursement rows with entitlement > 0 across batch payloads.

    Accepts JSON strings, Python-repr list strings (as stored by Odoo's
    G2PAPIDisbursementBatchLine), or parsed lists. Returns None when no
    batch payloads are available (so callers never display a misleading zero).
    """
    batches = [b for b in batch_disbursements_list if b not in (None, "", [])]
    if not batches:
        return None

    entitled = 0
    saw_any_row = False
    for raw in batches:
        items = raw
        if isinstance(raw, str):
            try:
                items = json.loads(raw)
            except (ValueError, TypeError):
                try:
                    items = ast.literal_eval(raw)
                except (ValueError, SyntaxError, TypeError):
                    continue
        if not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, dict):
                continue
            saw_any_row = True
            qty = item.get("entitlement")
            if qty is None:
                qty = item.get("disbursement_quantity")
            try:
                if float(qty or 0) > 0:
                    entitled += 1
            except (ValueError, TypeError):
                continue

    return entitled if saw_any_row else None


def parse_numeric_quantity(value: Union[str, int, float, None]) -> Optional[float]:
    """Extract numeric quantity from a number or formatted string like '500 UGX'."""
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return float(value)
    match = re.search(r"-?\d[\d,]*(?:\.\d+)?", str(value))
    if not match:
        return None
    try:
        return float(match.group(0).replace(",", ""))
    except ValueError:
        return None


def format_quantity_with_unit(
    value: float,
    measurement_unit: Optional[str],
    benefit_type: Optional[str] = None,
    benefit_code_mnemonic: Optional[str] = None,
) -> str:
    """Format a quantity with commas and optional measurement unit/currency."""
    rounded = round(float(value), 2)
    if rounded == int(rounded):
        num_str = f"{int(rounded):,}"
    else:
        num_str = f"{rounded:,.2f}"
    unit = (measurement_unit or "").strip()
    if (benefit_type or "").upper() == "COMMODITY":
        if not unit or unit.isdigit():
            unit = "units"
        base = f"{num_str} {unit}"
        mnemonic = (benefit_code_mnemonic or "").strip()
        return f"{base} ({mnemonic})" if mnemonic else base
    return f"{num_str} {unit}" if unit else num_str


def compute_envelope_entitlement_and_funds(
    *,
    benefit_type: Optional[str],
    measurement_unit: Optional[str],
    number_of_beneficiaries_declared: Optional[int],
    total_disbursement_quantity_declared: Union[str, int, float, None],
    funds_blocked_with_bank: Optional[str],
    entitled_count: Optional[int],
    benefit_code_mnemonic: Optional[str] = None,
) -> dict[str, Optional[str]]:
    """Compute display values for the 'Entitlement and Funds' report section."""
    if entitled_count is None:
        people_entitled_display = "-"
    elif number_of_beneficiaries_declared is not None:
        people_entitled_display = f"{entitled_count} (of {number_of_beneficiaries_declared} declared)"
    else:
        people_entitled_display = str(entitled_count)

    total_qty = parse_numeric_quantity(total_disbursement_quantity_declared)
    if total_qty is None:
        total_fund_display = "Not yet available"
    else:
        total_fund_display = format_quantity_with_unit(
            total_qty,
            measurement_unit,
            benefit_type=benefit_type,
            benefit_code_mnemonic=benefit_code_mnemonic,
        )

    is_inkind = (benefit_type or "").upper() == "COMMODITY"
    if is_inkind:
        blocked_fund_label = "Blocked fund"
        blocked_fund_display = "N/A (in-kind)"
        remaining_fund_display = None
    else:
        blocked_fund_label = (
            "Blocked fund (equals declared total; bank amount not available to PBMS)"
        )
        if funds_blocked_with_bank == "FUNDS_BLOCK_SUCCESS" and total_qty is not None:
            blocked_fund_display = format_quantity_with_unit(total_qty, measurement_unit)
            remaining_fund_display = format_quantity_with_unit(0.0, measurement_unit)
        else:
            blocked_fund_display = "Not yet available"
            remaining_fund_display = None

    return {
        "people_entitled_display": people_entitled_display,
        "total_fund_display": total_fund_display,
        "blocked_fund_label": blocked_fund_label,
        "blocked_fund_display": blocked_fund_display,
        "remaining_fund_display": remaining_fund_display,
    }
