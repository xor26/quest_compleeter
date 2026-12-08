"""Human-like timing helpers.

Uniform random delays look synthetic in aggregate. Log-normal distributions
around a median (with occasional long tails) match human reaction times better.
"""

from __future__ import annotations

import math
import random


def lognormal_ms(median_ms: float, sigma: float = 0.25) -> float:
    """Sample a positive delay whose median is ``median_ms``."""
    return random.lognormvariate(math.log(median_ms), sigma)


def hold_ms(lo: int, hi: int, sigma: float = 0.25) -> float:
    """Pick a key-hold duration, biased toward the low end of [lo, hi]."""
    mid = (lo + hi) / 2.0
    return max(lo, min(hi, lognormal_ms(mid, sigma)))
