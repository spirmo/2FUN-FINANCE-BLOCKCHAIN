"""Native 2FUNC supply and exact denomination arithmetic."""

from dataclasses import dataclass
from decimal import Decimal

COIN_NAME = "2FUNC"
ECOSYSTEM_NAME = "2FUN"

# Maximum supply expressed in whole 2FUNC coins.
MAX_SUPPLY = 14_441_417_005_600

# Native coin precision: 18 decimal places.
COIN_DECIMALS = 18
BASE_UNITS_PER_2FUNC = 10**COIN_DECIMALS

# Economic denomination.
DRIKA_PER_2FUNC = 5_000

# Exact integer conversion: 1 Drika = 2 * 10**14 base units.
BASE_UNITS_PER_DRIKA = (
    BASE_UNITS_PER_2FUNC // DRIKA_PER_2FUNC
)

# The same supply cap represented in native base units.
MAX_SUPPLY_BASE_UNITS = MAX_SUPPLY * BASE_UNITS_PER_2FUNC


# New Native Ledger scale: one Drika is exactly 10**18 native units.
# Legacy BASE_UNITS constants above remain unchanged for compatibility.
NATIVE_UNITS_PER_DRIKA = 10**18
NATIVE_UNITS_PER_2FUNC = DRIKA_PER_2FUNC * NATIVE_UNITS_PER_DRIKA
MAX_SUPPLY_NATIVE_UNITS = MAX_SUPPLY * NATIVE_UNITS_PER_2FUNC


class SupplyLimitError(ValueError):
    """Raised when an issuance request violates the supply cap."""


def drika_to_base_units(amount: int) -> int:
    """Convert whole Drika to native base units exactly."""
    if isinstance(amount, bool) or not isinstance(amount, int):
        raise TypeError("Drika amount must be an integer")
    if amount < 0:
        raise ValueError("Drika amount cannot be negative")
    return amount * BASE_UNITS_PER_DRIKA


def decimal_drika_to_base_units(amount: int | Decimal) -> int:
    """Convert Drika to base units exactly, without rounding."""
    if isinstance(amount, bool) or isinstance(amount, float):
        raise TypeError("Drika amount must be an integer or Decimal")
    if not isinstance(amount, (int, Decimal)):
        raise TypeError("Drika amount must be an integer or Decimal")

    value = Decimal(amount)
    if not value.is_finite():
        raise ValueError("Drika amount must be finite")

    sign, digits, exponent = value.as_tuple()
    coefficient = int("".join(str(digit) for digit in digits) or "0")

    if coefficient == 0:
        return 0
    if sign:
        raise ValueError("Drika amount cannot be negative")

    # Remove insignificant trailing zeros without Decimal arithmetic.
    while exponent < 0 and coefficient % 10 == 0:
        coefficient //= 10
        exponent += 1

    if exponent < -COIN_DECIMALS:
        raise ValueError("Drika amount exceeds 18 decimal places")

    numerator = coefficient * BASE_UNITS_PER_DRIKA
    if exponent >= 0:
        return numerator * (10 ** exponent)

    denominator = 10 ** (-exponent)
    result, remainder = divmod(numerator, denominator)
    if remainder:
        raise ValueError("Drika amount is not exactly representable in base units")

    return result


def drika_to_native_units(amount: int) -> int:
    """Convert whole Drika to the new Native Ledger scale exactly."""
    if isinstance(amount, bool) or not isinstance(amount, int):
        raise TypeError("Drika amount must be an integer")
    if amount < 0:
        raise ValueError("Drika amount cannot be negative")
    return amount * NATIVE_UNITS_PER_DRIKA


def decimal_drika_to_native_units(amount: int | Decimal) -> int:
    """Convert Drika to Native Units exactly, without rounding."""
    if isinstance(amount, bool) or isinstance(amount, float):
        raise TypeError("Drika amount must be an integer or Decimal")
    if not isinstance(amount, (int, Decimal)):
        raise TypeError("Drika amount must be an integer or Decimal")

    value = Decimal(amount)
    if not value.is_finite():
        raise ValueError("Drika amount must be finite")

    sign, digits, exponent = value.as_tuple()
    coefficient = int("".join(str(digit) for digit in digits) or "0")

    if coefficient == 0:
        return 0
    if sign:
        raise ValueError("Drika amount cannot be negative")

    # Ignore insignificant trailing zeros without Decimal arithmetic.
    while exponent < 0 and coefficient % 10 == 0:
        coefficient //= 10
        exponent += 1

    if exponent < -COIN_DECIMALS:
        raise ValueError("Drika amount exceeds 18 decimal places")

    # Native scale is 10**18, so every accepted Decimal is exact.
    return coefficient * (10 ** (exponent + COIN_DECIMALS))


def base_units_to_drika(amount: int) -> int:
    """Convert base units to whole Drika without rounding."""
    if isinstance(amount, bool) or not isinstance(amount, int):
        raise TypeError("base-unit amount must be an integer")
    if amount < 0:
        raise ValueError("base-unit amount cannot be negative")
    if amount % BASE_UNITS_PER_DRIKA:
        raise ValueError("amount is not an exact whole-Drika value")
    return amount // BASE_UNITS_PER_DRIKA


def whole_2func_to_base_units(amount: int) -> int:
    """Convert whole 2FUNC coins to native base units."""
    if isinstance(amount, bool) or not isinstance(amount, int):
        raise TypeError("2FUNC amount must be an integer")
    if amount < 0:
        raise ValueError("2FUNC amount cannot be negative")
    return amount * BASE_UNITS_PER_2FUNC


@dataclass(frozen=True)
class SupplyState:
    """Cumulative issued supply measured in native base units."""

    issued: int = 0

    def __post_init__(self) -> None:
        if isinstance(self.issued, bool) or not isinstance(self.issued, int):
            raise TypeError("issued supply must be an integer base-unit amount")
        if self.issued < 0:
            raise SupplyLimitError("issued supply cannot be negative")
        if self.issued > MAX_SUPPLY_BASE_UNITS:
            raise SupplyLimitError("issued supply exceeds the maximum supply")

    @property
    def remaining(self) -> int:
        """Return remaining supply in native base units."""
        return MAX_SUPPLY_BASE_UNITS - self.issued

    def issue(self, amount: int) -> "SupplyState":
        """Validate supply arithmetic only; this does not mint coins."""
        if isinstance(amount, bool) or not isinstance(amount, int):
            raise TypeError("issuance amount must be an integer base-unit amount")
        if amount <= 0:
            raise SupplyLimitError("issuance amount must be positive")
        if amount > self.remaining:
            raise SupplyLimitError("issuance would exceed the maximum supply")
        return SupplyState(issued=self.issued + amount)
