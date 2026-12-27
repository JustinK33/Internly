"""What to ask for: from the posting's own range first, never under your lowest."""

import re
from typing import TYPE_CHECKING

from apply.models import ApplyRequest

if TYPE_CHECKING:
    from apply.answers import Resolution

HOURS = 2080


def hourly_range(pay: str) -> tuple[float, float] | None:
    """ "$40-$50/hr", "$8,000/month" or "$90k - $110k a year", as dollars an hour."""
    amounts = []
    for number, thousand in re.findall(r"\$\s?(\d[\d,]*(?:\.\d+)?)\s*([kK])?", pay):
        amounts.append(float(number.replace(",", "")) * (1000 if thousand else 1))
    second = re.search(r"\$[\d,.]+[kK]?\s*(?:-|–|to)\s*(\d[\d,]*(?:\.\d+)?)\s*([kK])?", pay)
    if second and len(amounts) == 1:  # "$40 - 50"
        amounts.append(float(second[1].replace(",", "")) * (1000 if second[2] else 1))
    if not amounts:
        return None
    text = pay.lower()
    if re.search(r"month|/mo\b", text):
        factor = HOURS / 12
    elif "week" in text:
        factor = 40.0
    elif re.search(r"year|/yr|annual", text) or min(amounts) >= 1000:
        factor = float(HOURS)
    else:
        factor = 1.0
    return min(amounts) / factor, max(amounts) / factor


def _number(value: str) -> float | None:
    found = re.search(r"\d[\d,]*(?:\.\d+)?", value)
    return float(found[0].replace(",", "")) if found else None


def salary(label: str, request: ApplyRequest) -> "Resolution":
    from apply.answers import Resolution

    fields, settings = request.profile.fields, request.settings
    yearly = bool(re.search(r"annual|year|salary", label)) and "hour" not in label
    unit = HOURS if yearly else 1
    target = _number(fields.get("yearlySalary" if yearly else "hourlyPay", ""))
    lowest = _number(fields.get("minYearly" if yearly else "minHourly", ""))
    posted = hourly_range(request.job.pay)
    if posted:
        low, high = posted[0] * unit, posted[1] * unit
        if lowest is not None and high < lowest:
            if settings.belowMinimum == "pause":
                return Resolution(note="The posted pay is below your lowest.")
            return Resolution(f"{lowest:.0f}", "salary")
        amount = {"low": low, "high": high, "midpoint": (low + high) / 2}[settings.salaryRange]
        return Resolution(f"{max(amount, lowest or 0):.0f}", "salary")
    if target is None or settings.salaryNoRange == "ask":
        return Resolution()
    return Resolution(f"{max(target, lowest or 0):.0f}", "salary")
