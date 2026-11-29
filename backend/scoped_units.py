"""Exact conversions for the length and pressure units used by scoped checks."""

from decimal import Decimal


_SCALES = {
    "μm": ("length", -6),
    "mm": ("length", -3),
    "cm": ("length", -2),
    "m": ("length", 0),
    "km": ("length", 3),
    "Pa": ("pressure", 0),
    "hPa": ("pressure", 2),
    "kPa": ("pressure", 3),
    "MPa": ("pressure", 6),
}


def convert_scoped_unit(value: Decimal, source: str, target: str) -> Decimal | None:
    """Convert compatible units without rounding or converting other quantities."""
    if not value.is_finite():
        return None
    if source == target:
        return value
    original, destination = _SCALES.get(source), _SCALES.get(target)
    if original is None or destination is None or original[0] != destination[0]:
        return None
    sign, digits, exponent = value.as_tuple()
    return Decimal((sign, digits, exponent + original[1] - destination[1]))
