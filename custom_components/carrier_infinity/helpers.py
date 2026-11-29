"""Small pure functions shared by the platforms."""

import math
from typing import Any


def finite(value: Any) -> float | None:
    """A reading from Carrier as a number, or None when it isn't a usable one.

    Carrier's data passes through carrier_api unchecked, so a reading can be missing, text, NaN or infinity. Any of
    those counts as missing: the entity shows Unknown for that reading instead of a wrong number, and the electricity
    meter skips it rather than adding NaN to a lifetime total that could then never recover.
    """
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    if not math.isfinite(value):
        return None
    return float(value)
