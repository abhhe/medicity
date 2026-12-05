from dataclasses import dataclass
from datetime import date
from typing import List


@dataclass
class BatchExpiryStatus:
    batch_id: int
    batch_number: str
    quantity: int
    expiry_date: date
    days_remaining: int
    expiry_category: str
    expected_consumed_before_expiry: int
    quantity_at_risk: int


def classify_expiry_category(expiry_date: date, ref_date: date) -> str:
    days_remaining = (expiry_date - ref_date).days
    if days_remaining <= 0:
        return "Expired"
    if days_remaining <= 15:
        return "Critical"
    if days_remaining <= 45:
        return "Approaching Expiry"
    return "Safe"


def analyze_fefo_batches(
    batches: List[dict],
    daily_demand: float,
    ref_date: date,
) -> List[BatchExpiryStatus]:
    """
    Analyze batches using First Expiry, First Out (FEFO).
    Each batch dict must have: id, batch_number, quantity, expiry_date.
    Expired batches (days_remaining <= 0) have 0 expected consumption and full quantity_at_risk.
    """
    sorted_batches = sorted(batches, key=lambda b: b["expiry_date"])
    results: List[BatchExpiryStatus] = []
    cumulative_consumed = 0.0

    for b in sorted_batches:
        qty = int(b["quantity"])
        exp_date: date = b["expiry_date"]
        days_rem = (exp_date - ref_date).days
        category = classify_expiry_category(exp_date, ref_date)

        if days_rem <= 0 or qty <= 0:
            expected_consumed = 0
            at_risk = qty if days_rem <= 0 else 0
        else:
            total_possible_demand = max(0.0, daily_demand) * days_rem
            remaining_demand_for_batch = max(0.0, total_possible_demand - cumulative_consumed)
            expected_consumed = min(qty, int(round(remaining_demand_for_batch)))
            cumulative_consumed += expected_consumed
            at_risk = max(0, qty - expected_consumed)

        results.append(
            BatchExpiryStatus(
                batch_id=b["id"],
                batch_number=b["batch_number"],
                quantity=qty,
                expiry_date=exp_date,
                days_remaining=days_rem,
                expiry_category=category,
                expected_consumed_before_expiry=expected_consumed,
                quantity_at_risk=at_risk,
            )
        )

    return results
