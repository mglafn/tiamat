"""
src/analytics/types.py
----------------------
Shared scalar-or-Series type aliases for analytics policies.
"""

from typing import Union

import pandas as pd

NumericOrSeries = Union[float, pd.Series]
UnitsOrSeries = Union[int, pd.Series]
