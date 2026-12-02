from __future__ import annotations
from dataclasses import dataclass


@dataclass(frozen=True)
class Money:
    amount_in_cents: int
    currency: str = "USD"

    def __post_init__(self):
        if not isinstance(self.amount_in_cents, int):
            raise TypeError(f"amount_in_cents must be an integer. Received: {type(self.amount_in_cents)}")
        if not self.currency or len(self.currency) != 3:
            raise ValueError(f"Invalid ISO-4217 currency code: {self.currency}")
        object.__setattr__(self, "currency", self.currency.upper())

    @classmethod
    def from_cents(cls, cents: int, currency: str = "USD") -> Money:
        return cls(int(round(cents)), currency)

    @classmethod
    def from_dollars(cls, dollars: float, currency: str = "USD") -> Money:
        return cls(int(round(dollars * 100)), currency)

    @classmethod
    def zero(cls, currency: str = "USD") -> Money:
        return cls(0, currency)

    def _assert_same_currency(self, other: Money) -> None:
        if self.currency != other.currency:
            raise ValueError(f"Currency mismatch: cannot operate on {self.currency} and {other.currency}")

    def add(self, other: Money) -> Money:
        self._assert_same_currency(other)
        return Money(self.amount_in_cents + other.amount_in_cents, self.currency)

    def subtract(self, other: Money) -> Money:
        self._assert_same_currency(other)
        return Money(self.amount_in_cents - other.amount_in_cents, self.currency)

    def multiply(self, factor: float) -> Money:
        return Money(int(round(self.amount_in_cents * factor)), self.currency)

    def is_greater_than(self, other: Money) -> bool:
        self._assert_same_currency(other)
        return self.amount_in_cents > other.amount_in_cents

    def is_less_than_or_equal(self, other: Money) -> bool:
        self._assert_same_currency(other)
        return self.amount_in_cents <= other.amount_in_cents

    def to_dollars(self) -> float:
        return self.amount_in_cents / 100.0

    def equals(self, other: object) -> bool:
        if not isinstance(other, Money):
            return False
        return self.amount_in_cents == other.amount_in_cents and self.currency == other.currency

    def __eq__(self, other: object) -> bool:
        return self.equals(other)
