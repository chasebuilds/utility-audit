"""Audit rules UA001 to UA012: bills to check with the utility.

Every rule attaches to one bill. A finding is an item to check, not proof of an overcharge:
the utility may have a reason (a rider, a correction, a meter change) that the bills alone
do not show.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Rule:
    id: str
    group: str
    title: str
    definition: str
    effect: str
    keeps: bool


_ALL = (
    Rule("UA001", "billing", "Charges differ from the tariff",
         "Energy, demand and fixed charges (plus tax on a taxable account) differ from a "
         "re-rating of the bill against its rate schedule by more than the tolerance.",
         "kept, overcharge is a refund candidate", True),
    Rule("UA002", "billing", "Total is not the sum of the line items",
         "The bill total differs from energy + demand + fixed + tax + fees + late fee - "
         "credits.", "kept, excess is a refund candidate", True),
    Rule("UA003", "period", "Billing period gap or unusual length",
         "More than gap_days days between the previous bill's end and this bill's start, or "
         "a period shorter than min_days or longer than max_days.", "kept, check the reads",
         True),
    Rule("UA004", "period", "Billing period overlap",
         "The period starts on or before the previous bill's last day, so some days are "
         "billed twice.", "kept, overlap days may be billed twice", True),
    Rule("UA005", "billing", "Duplicate bill",
         "Same account and same period as an earlier bill.",
         "left out, whole bill is a refund candidate if paid", False),
    Rule("UA006", "usage", "Estimated reads in a row",
         "estimated_streak or more estimated reads in a row; the finding sits on the true-up "
         "bill after them (or the last estimated bill if no actual read follows yet).",
         "kept, ask for actual reads", True),
    Rule("UA007", "billing", "Late fee", "A late payment fee above zero.",
         "kept, fee is avoidable", True),
    Rule("UA008", "billing", "Tax on an exempt account",
         "Tax charged on an account marked tax exempt.",
         "kept, tax is a refund candidate", True),
    Rule("UA009", "usage", "Usage spike",
         "Usage more than usage_pct percent above the expectation: the baseline weather "
         "model when its fit is trusted, else the same month a year earlier.",
         "kept, investigate the site", True),
    Rule("UA010", "usage", "Demand spike",
         "Metered demand more than demand_pct percent above the highest metered demand of "
         "the previous 12 months (needs at least 10 earlier bills in that window).",
         "kept, a ratchet may carry it forward", True),
    Rule("UA011", "billing", "Units or meter multiplier mismatch",
         "The bill's units are not the commodity's unit (kWh, therms, kgal) or its meter "
         "multiplier is not the one on file for the account.",
         "kept for cost, left out of usage analysis", True),
    Rule("UA012", "billing", "Bill for a closed account",
         "A billing period that starts after the account's closed_on date.",
         "left out, whole bill is a refund candidate if paid", False),
)
RULES: dict[str, Rule] = {r.id: r for r in _ALL}
# One finding per bill: the first of these that applies.
PRECEDENCE = ("UA012", "UA005", "UA011", "UA004", "UA003", "UA002", "UA001", "UA008",
              "UA007", "UA006", "UA010", "UA009")
LEFT_OUT = ("UA012", "UA005")
