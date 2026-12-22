"""Fixed monthly contracts: revenue EEE-Taxi is paid every month whatever the trips, added to the MIS dashboard.

Tata Play ETS (the user, 3 Dec 2026): Basic 10,00,000 a month from January 2026, billed with 18% GST (1,80,000) and
toll and parking (24,000), 12,04,000 in all; Tata Play deducts TDS of 20,480 and pays 11,83,520. Revenue is the
Basic: GST is collected for the government, toll and parking is money spent and got back, and TDS is tax paid on our
behalf. It is separate from the Tata Play trips in the MIS and is no driver's earning, so the salary sheet and the
Driver Revenue report do not read it. For now it is added by itself; the user means to enter it in the MIS later.
"""
from __future__ import annotations

from calendar import monthrange
from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class Contract:
    name: str
    first_month: date
    basic: int
    gst: int
    toll_parking: int
    tds: int

    @property
    def billed(self) -> int:
        return self.basic + self.gst + self.toll_parking


CONTRACTS = (Contract("Tata Play ETS", date(2026, 1, 1), basic=1_000_000, gst=180_000, toll_parking=24_000, tds=20_480),)


def months_counted(first: date, today: date, year: int | None, month: int | None) -> float:
    """How many months from ``first`` to today's month fall in the year and month chosen (either can be any).

    **The month in progress counts by its days, not in full** (the user, 22 Dec 2026: "dont who 100000 at
    once better use number of days in month"). A whole month of a fixed contract is earned over the
    month, and showing the lot on the 1st made December's revenue jump by ten lakh overnight. On 22
    December that is 22/31 of the month. A month that is over counts 1.
    """
    count, at = 0.0, (first.year, first.month)
    while at <= (today.year, today.month):
        if (not year or at[0] == year) and (not month or at[1] == month):
            count += (today.day / monthrange(today.year, today.month)[1]
                      if at == (today.year, today.month) else 1)
        at = (at[0], at[1] + 1) if at[1] < 12 else (at[0] + 1, 1)
    return count


def contract_totals(year: int | None, month: int | None, today: date) -> list[dict]:
    """Each contract's revenue (Basic) and billing (with GST, toll and parking) for the period the
    dashboard shows, with the days of the month in progress so the card can say what it counted."""
    out = []
    for contract in CONTRACTS:
        months = months_counted(contract.first_month, today, year, month)
        running = (contract.first_month <= date(today.year, today.month, 1)
                   and (not year or year == today.year) and (not month or month == today.month))
        out.append({"name": contract.name, "months": round(months, 4), "monthly": contract.basic,
                    "revenue": round(contract.basic * months), "billing": round(contract.billed * months),
                    "days": today.day if running else None,
                    "days_in_month": monthrange(today.year, today.month)[1] if running else None})
    return out
