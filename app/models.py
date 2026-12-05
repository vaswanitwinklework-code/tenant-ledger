"""Input validation and money handling. Money is an integer of minor units, never a float."""
import datetime as dt
import re
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

# Number of decimal places for each currency we accept.
CURRENCIES = {"USD": 2, "EUR": 2, "GBP": 2, "INR": 2, "JPY": 0}

CLIENT_REF_PATTERN = r"^[A-Za-z0-9_-]{1,64}$"
INFLOW_TYPES = ("deposit", "transfer_in")
TransactionType = Literal["deposit", "withdrawal", "fee", "transfer_in", "transfer_out"]


def to_minor(amount: str, currency: str) -> int:
    """'10.50', 'USD' -> 1050. Rejects rather than rounds."""
    # At most 13 whole digits, so the value always fits the database's bigint.
    if not re.fullmatch(r"[0-9]{1,13}(\.[0-9]+)?", amount):
        raise ValueError("amount must be a plain positive number such as 10.50")
    places = CURRENCIES[currency]
    if len(amount.partition(".")[2]) > places:
        raise ValueError(f"{currency} allows at most {places} decimal places")
    minor = int(Decimal(amount).scaleb(places))
    if minor <= 0:
        raise ValueError("amount must be greater than zero")
    return minor


def from_minor(minor: int, currency: str) -> str:
    places = CURRENCIES[currency]
    return f"{Decimal(minor).scaleb(-places):.{places}f}"


class TransactionIn(BaseModel):
    # forbid: unknown fields (a client name, a firm_id) are refused, not silently kept
    model_config = ConfigDict(extra="forbid")

    external_id: str = Field(pattern=r"^[A-Za-z0-9._:-]{1,128}$")
    client_ref: str = Field(pattern=CLIENT_REF_PATTERN)
    type: TransactionType
    amount: str  # a string, so no float ever touches the value
    currency: str
    effective_date: dt.date

    @field_validator("currency")
    @classmethod
    def known_currency(cls, value: str) -> str:
        if value not in CURRENCIES:
            raise ValueError(f"unknown currency; use one of {', '.join(CURRENCIES)}")
        return value

    @field_validator("effective_date", mode="before")
    @classmethod
    def iso_date_only(cls, value):
        # Without this, pydantic would read a number as a Unix timestamp.
        if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            raise ValueError("date must be YYYY-MM-DD")
        return value

    @field_validator("effective_date")
    @classmethod
    def plausible_date(cls, value: dt.date) -> dt.date:
        if value.year < 1900:
            raise ValueError("date is implausibly old")
        if value > dt.datetime.now(dt.timezone.utc).date():
            raise ValueError("date is in the future")
        return value

    @model_validator(mode="after")
    def valid_amount(self):
        to_minor(self.amount, self.currency)
        return self

    @property
    def signed_minor(self) -> int:
        minor = to_minor(self.amount, self.currency)
        return minor if self.type in INFLOW_TYPES else -minor


class ReversalIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    # Required, for compliance. No control characters.
    reason: str = Field(min_length=3, max_length=200, pattern=r"^[^\x00-\x1f]+$")
