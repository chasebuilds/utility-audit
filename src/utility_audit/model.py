"""Records read from the input CSVs: sites, accounts, bills, tariff versions and weather."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

# Commodity -> the billing unit every bill for it must use.
UNITS = {"electric": "kWh", "gas": "therms", "water": "kgal"}
COMMODITIES = tuple(UNITS)
READ_TYPES = ("actual", "estimated")

SITE_COLUMNS = ("site", "name", "type", "floor_area_sqft", "accounts")
ACCOUNT_COLUMNS = ("account", "site", "commodity", "utility", "meter", "rate_schedule",
                   "multiplier", "tax_exempt", "closed_on")
BILL_COLUMNS = ("bill_id", "account", "period_start", "period_end", "read_type", "usage",
                "units", "multiplier", "demand_kw", "energy_cents", "demand_cents",
                "fixed_cents", "tax_cents", "fees_cents", "late_fee_cents", "credit_cents",
                "total_cents")
TARIFF_COLUMNS = ("rate_schedule", "commodity", "utility", "effective", "fixed_cents",
                  "block_limits", "block_rates_mc", "demand_cents_per_kw", "ratchet_pct",
                  "ratchet_months", "tax_bp")
WEATHER_COLUMNS = ("date", "temp_f")
COLUMNS = {"sites": SITE_COLUMNS, "accounts": ACCOUNT_COLUMNS, "bills": BILL_COLUMNS,
           "tariffs": TARIFF_COLUMNS, "weather": WEATHER_COLUMNS}
FILES = {k: f"{k}.csv" for k in COLUMNS}


@dataclass(frozen=True)
class Site:
    line: int
    site: str
    name: str
    type: str
    floor_area: int
    accounts: tuple[str, ...]


@dataclass(frozen=True)
class Account:
    line: int
    account: str
    site: str
    commodity: str
    utility: str
    meter: str
    rate_schedule: str
    multiplier: int
    tax_exempt: bool
    closed_on: date | None

    @property
    def unit(self) -> str:
        return UNITS[self.commodity]


@dataclass(frozen=True)
class Bill:
    line: int
    bill_id: str
    account: str
    start: date
    end: date
    read_type: str
    usage: int
    units: str
    multiplier: int
    demand_kw: int | None
    energy: int
    demand: int
    fixed: int
    tax: int
    fees: int
    late_fee: int
    credit: int
    total: int

    @property
    def days(self) -> int:
        return (self.end - self.start).days + 1

    @property
    def line_sum(self) -> int:
        """What the line items add up to: charges, tax, fees and late fee, less credits."""
        return (self.energy + self.demand + self.fixed + self.tax + self.fees + self.late_fee
                - self.credit)

    @property
    def tariff_part(self) -> int:
        """The charges a tariff sets, before tax."""
        return self.energy + self.demand + self.fixed


@dataclass(frozen=True)
class Tariff:
    """One version of a rate schedule, in force from its effective date until the next."""
    line: int
    schedule: str
    commodity: str
    utility: str
    effective: date
    fixed: int
    limits: tuple[int, ...]
    rates_mc: tuple[int, ...]
    demand_rate: int
    ratchet_pct: int
    ratchet_months: int
    tax_bp: int


@dataclass(frozen=True)
class Problem:
    file: str
    line: int
    text: str


@dataclass
class Dataset:
    sites: dict[str, Site] = field(default_factory=dict)
    accounts: dict[str, Account] = field(default_factory=dict)
    bills: list[Bill] = field(default_factory=list)
    tariffs: dict[str, list[Tariff]] = field(default_factory=dict)
    weather: dict[date, int] = field(default_factory=dict)
    problems: list[Problem] = field(default_factory=list)
