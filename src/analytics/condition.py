"""
src/analytics/condition.py
--------------------------
Condition risk haircut and intake grading deduction rules.
"""

from typing import Protocol

import pandas as pd

from src.analytics.types import NumericOrSeries
from src.config import CONDITION_CONFIG


class ConditionPolicy(Protocol):
    """Policy interface returning expected condition realization factor kappa in [0, 1]."""

    def evaluate(
        self,
        prices: NumericOrSeries,
        target_venue: str = "cardkingdom",
        declared_grade: str = "NM",
    ) -> NumericOrSeries: ...


class FlatConditionPolicy:
    """PLACEHOLDER (HQ-03): Uniform scalar haircut pending venue grading matrix."""

    def __init__(self, kappa: float = CONDITION_CONFIG["DIRECT_KAPPA"]):
        self.kappa = kappa

    def evaluate(
        self,
        prices: NumericOrSeries,
        target_venue: str = "cardkingdom",
        declared_grade: str = "NM",
    ) -> NumericOrSeries:
        del target_venue, declared_grade
        if isinstance(prices, pd.Series):
            return pd.Series(self.kappa, index=prices.index)
        return self.kappa


DEFAULT_CONDITION_POLICY = FlatConditionPolicy()


# Legacy wrapper retained for test_api.py compatibility pending HQ-03
def evaluate_condition_haircut(
    prices: NumericOrSeries,
    target_venue: str = "cardkingdom",
    declared_grade: str = "NM",
) -> NumericOrSeries:
    """Evaluates condition risk haircut factor kappa in [0.0, 1.0]."""
    return DEFAULT_CONDITION_POLICY.evaluate(
        prices, target_venue=target_venue, declared_grade=declared_grade
    )
