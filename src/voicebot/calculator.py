"""Deterministic cost sharing for the simplified adult, outpatient, basic-insurance case.

Rule as stated on the synthetic sample bill in data/: the insured pays costs up to the remaining
franchise, then 10 % of the rest, at most CHF 700 co-payment per calendar year (adults).
Not modelled: children, hospital contribution, special co-payment rates, non-covered services.
"""

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

COPAY_RATE = Decimal("0.10")
COPAY_CAP_ADULT = Decimal("700")
COPAY_CAP_CHILD = Decimal("350")  # BAG: children and adolescents under 18
CENT = Decimal("0.01")


@dataclass(frozen=True)
class CostSplit:
    franchise: Decimal
    copay: Decimal
    insured: Decimal
    insurer: Decimal


def split_bill(amount, franchise, franchise_used=0, copay_paid=0, cap=COPAY_CAP_ADULT) -> CostSplit:
    """Split one recognised bill. `franchise_used` and `copay_paid` refer to the same calendar year."""
    amount, franchise, used, paid = (
        Decimal(str(v)) for v in (amount, franchise, franchise_used, copay_paid)
    )
    if not all(v.is_finite() and v >= 0 for v in (amount, franchise, used, paid)):
        raise ValueError("amounts must be finite and non-negative")
    cap = Decimal(str(cap))
    if used > franchise or paid > cap:
        raise ValueError("amount already counted exceeds the franchise or the co-payment cap")
    franchise_part = min(amount, franchise - used)
    copay = min(
        ((amount - franchise_part) * COPAY_RATE).quantize(CENT, ROUND_HALF_UP),
        cap - paid,
    )
    insured = franchise_part + copay
    return CostSplit(franchise_part, copay, insured, amount - insured)
