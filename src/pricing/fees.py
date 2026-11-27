"""
src/pricing/fees.py
-------------------
Single source of truth for TCGplayer Direct fee schedules, Card Kingdom store
credit multipliers, and channel-aware landed acquisition basis.
"""

import math
from dataclasses import dataclass
from decimal import ROUND_HALF_EVEN, Decimal
from typing import Literal, Union

import numpy as np
import pandas as pd

from src.config import FEE_CONFIG

Channel = Literal["direct", "spatial_ck", "buyer"]

E4 = 10_000
E6 = 1_000_000
E10 = 10**10
CENTS_PER_DOLLAR = 100

CHANNEL_FREIGHT_USD: dict[Channel, float] = {
    "direct": FEE_CONFIG["HUB_FREIGHT_USD"],
    "spatial_ck": FEE_CONFIG["OUTBOUND_BATCH_FREIGHT_USD"],
    "buyer": 0.0,
}


@dataclass(frozen=True)
class _DirectSchedule:
    floor_usd: Decimal
    dead_min_usd: Decimal
    dead_max_std_usd: Decimal
    dead_max_pro_usd: Decimal
    tier1_max_usd: Decimal
    tier1_rate: Decimal
    direct_fixed_usd: Decimal
    commission_cap_usd: Decimal
    direct_commission: Decimal
    pro_fee: Decimal
    processing_rate: Decimal
    floor_e4: int
    dead_min_e4: int
    dead_max_std_e4: int
    dead_max_pro_e4: int
    tier1_max_e4: int
    tier1_rate_e4: int
    direct_fixed_e12: int
    cap_e8: int
    comm_e4: int
    pro_e4: int
    proc_e4: int


def _build_direct_schedule() -> _DirectSchedule:
    return _DirectSchedule(
        floor_usd=Decimal(str(FEE_CONFIG["DIRECT_FLOOR_USD"])),
        dead_min_usd=Decimal(str(FEE_CONFIG["DIRECT_DEAD_ZONE_MIN"])),
        dead_max_std_usd=Decimal(str(FEE_CONFIG["DIRECT_DEAD_ZONE_MAX"])),
        dead_max_pro_usd=Decimal(str(FEE_CONFIG["DIRECT_DEAD_ZONE_MAX_PRO"])),
        tier1_max_usd=Decimal(str(FEE_CONFIG["DIRECT_TIER1_MAX_USD"])),
        tier1_rate=Decimal(str(FEE_CONFIG["DIRECT_TIER1_RATE"])),
        direct_fixed_usd=Decimal(str(FEE_CONFIG["DIRECT_FIXED_USD"])),
        commission_cap_usd=Decimal(str(FEE_CONFIG["COMMISSION_CAP_USD"])),
        direct_commission=Decimal(str(FEE_CONFIG["DIRECT_COMMISSION"])),
        pro_fee=Decimal(str(FEE_CONFIG["PRO_FEE"])),
        processing_rate=Decimal(str(FEE_CONFIG["PROCESSING_RATE"])),
        floor_e4=int(round(FEE_CONFIG["DIRECT_FLOOR_USD"] * E4)),
        dead_min_e4=int(round(FEE_CONFIG["DIRECT_DEAD_ZONE_MIN"] * E4)),
        dead_max_std_e4=int(round(FEE_CONFIG["DIRECT_DEAD_ZONE_MAX"] * E4)),
        dead_max_pro_e4=int(round(FEE_CONFIG["DIRECT_DEAD_ZONE_MAX_PRO"] * E4)),
        tier1_max_e4=int(round(FEE_CONFIG["DIRECT_TIER1_MAX_USD"] * E4)),
        tier1_rate_e4=int(round(FEE_CONFIG["DIRECT_TIER1_RATE"] * E4)),
        direct_fixed_e12=int(round(FEE_CONFIG["DIRECT_FIXED_USD"] * CENTS_PER_DOLLAR)) * E10,
        cap_e8=int(round(FEE_CONFIG["COMMISSION_CAP_USD"] * CENTS_PER_DOLLAR)) * E6,
        comm_e4=int(round(FEE_CONFIG["DIRECT_COMMISSION"] * E4)),
        pro_e4=int(round(FEE_CONFIG["PRO_FEE"] * E4)),
        proc_e4=int(round(FEE_CONFIG["PROCESSING_RATE"] * E4)),
    )


_DIRECT = _build_direct_schedule()


def _round_half_even_div(num: np.ndarray, denom: int) -> np.ndarray:
    """Exact vectorized integer Banker's rounding of num / denom."""
    q = num // denom
    r = num % denom
    twice_r = 2 * r
    round_up = (twice_r > denom) | ((twice_r == denom) & ((q & 1) == 1))
    return q + round_up.astype(np.int64)


def calculate_direct_payout(
    price: float,
    tax_rate: float = FEE_CONFIG["DEFAULT_TAX_RATE"],
    clamp_dead_zone: bool = True,
    is_pro: bool = False,
) -> float:
    """
    Exact Decimal (ROUND_HALF_EVEN) TCGplayer Direct seller net payout.
    - < $0.40: ineligible ($0.00)
    - $0.40 - $2.49: flat 50% fee (commission, Pro, and processing waived)
    - >= $2.50: $1.12 Direct + 8.95% commission (cap $75) + [2.5% Pro (cap $75)] + 2.5% gross
    """
    f_price = float(price)
    if not math.isfinite(f_price) or f_price <= 0.0:
        return 0.00

    d_price = Decimal(str(round(f_price, 4)))
    d_tax = Decimal(str(round(float(tax_rate), 4)))

    if d_price < _DIRECT.floor_usd:
        return 0.00

    dead_max = _DIRECT.dead_max_pro_usd if is_pro else _DIRECT.dead_max_std_usd
    if clamp_dead_zone and _DIRECT.dead_min_usd <= d_price <= dead_max:
        d_price = _DIRECT.tier1_max_usd

    if d_price < _DIRECT.dead_min_usd:
        fee = (d_price * _DIRECT.tier1_rate).quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN)
        payout = max(Decimal("0.00"), d_price - fee)
        return float(payout.quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN))

    commission = min(d_price * _DIRECT.direct_commission, _DIRECT.commission_cap_usd)
    pro_fee = (
        min(d_price * _DIRECT.pro_fee, _DIRECT.commission_cap_usd) if is_pro else Decimal("0.00")
    )

    # PLACEHOLDER (HQ-06): Gross tax multiplier included in Direct processing base
    gross_total = d_price * (Decimal("1.00") + d_tax)
    processing_fee = gross_total * _DIRECT.processing_rate

    total_fee = (_DIRECT.direct_fixed_usd + commission + pro_fee + processing_fee).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_EVEN
    )
    payout = max(Decimal("0.00"), d_price - total_fee)
    return float(payout.quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN))


def calculate_direct_payout_series(
    prices: Union[pd.Series, np.ndarray],
    tax_rate: float = FEE_CONFIG["DEFAULT_TAX_RATE"],
    clamp_dead_zone: bool = True,
    is_pro: bool = False,
) -> Union[pd.Series, np.ndarray]:
    """
    Vectorized TCGplayer Direct payout matching calculate_direct_payout to the exact cent.

    Fixed-point integer scaling avoids binary float drift under Banker's rounding:
      - *_e4  = USD or rate scaled by 10^4 ($0.0001 / 0.01% precision)
      - *_e8  = price_e4 * rate_e4 (10^8)
      - *_e12 = price_e4 * (1 + tax_e4) * rate_e4 (10^12); divide by 10^10 -> integer cents
    """
    is_series = isinstance(prices, pd.Series)
    index = prices.index if is_series else None

    p_arr = (
        prices.to_numpy(dtype=np.float64, na_value=np.nan)
        if is_series
        else np.asarray(prices, dtype=np.float64)
    )
    p_clean = np.where(np.isfinite(p_arr) & (p_arr > 0.0), p_arr, 0.0)
    p_e4 = np.rint(p_clean * E4).astype(np.int64)

    dead_max_e4 = _DIRECT.dead_max_pro_e4 if is_pro else _DIRECT.dead_max_std_e4
    if clamp_dead_zone:
        in_dead_zone = (p_e4 >= _DIRECT.dead_min_e4) & (p_e4 <= dead_max_e4)
        p_e4 = np.where(in_dead_zone, _DIRECT.tier1_max_e4, p_e4)

    tier1_fee_cents = _round_half_even_div(p_e4 * _DIRECT.tier1_rate_e4, E6)

    comm_e12 = np.minimum(p_e4 * _DIRECT.comm_e4, _DIRECT.cap_e8) * E4
    pro_e12 = np.minimum(p_e4 * _DIRECT.pro_e4, _DIRECT.cap_e8) * E4 if is_pro else 0

    tax_e4 = int(Decimal(str(round(float(tax_rate), 4))) * E4)
    # PLACEHOLDER (HQ-06): Gross tax multiplier included in Direct processing base
    proc_e12 = p_e4 * (E4 + tax_e4) * _DIRECT.proc_e4

    tier2_fee_e12 = _DIRECT.direct_fixed_e12 + comm_e12 + pro_e12 + proc_e12
    tier2_fee_cents = _round_half_even_div(tier2_fee_e12, E10)

    fee_cents = np.where(p_e4 < _DIRECT.dead_min_e4, tier1_fee_cents, tier2_fee_cents)
    payout_e4 = np.maximum(0, p_e4 - fee_cents * CENTS_PER_DOLLAR)
    payout_cents = _round_half_even_div(payout_e4, CENTS_PER_DOLLAR)
    payout = np.where(p_e4 < _DIRECT.floor_e4, 0.0, payout_cents / CENTS_PER_DOLLAR)

    if is_series:
        return pd.Series(payout, index=index, dtype=np.float64)
    return payout


def derive_dead_zone_max(
    is_pro: bool = False,
    tax_rate: float = FEE_CONFIG["DEFAULT_TAX_RATE"],
) -> float:
    """
    Derive the highest cent >= DIRECT_DEAD_ZONE_MIN whose unclamped Direct payout
    remains strictly below the $2.49 Tier-1 payout.
    """
    tier1_max = calculate_direct_payout(
        FEE_CONFIG["DIRECT_TIER1_MAX_USD"],
        tax_rate=tax_rate,
        clamp_dead_zone=False,
        is_pro=is_pro,
    )
    cents = int(round(FEE_CONFIG["DIRECT_DEAD_ZONE_MIN"] * CENTS_PER_DOLLAR))
    while cents <= E4:
        payout = calculate_direct_payout(
            cents / CENTS_PER_DOLLAR,
            tax_rate=tax_rate,
            clamp_dead_zone=False,
            is_pro=is_pro,
        )
        if payout >= tier1_max:
            return (cents - 1) / CENTS_PER_DOLLAR
        cents += 1
    raise RuntimeError("Failed to locate Direct dead-zone recovery parity threshold")


def _channel_freight(channel: Channel) -> float:
    if channel not in CHANNEL_FREIGHT_USD:
        raise ValueError(f"Unsupported channel '{channel}'")
    return CHANNEL_FREIGHT_USD[channel]


def _inbound_postage_scalar(price: float) -> float:
    if price < FEE_CONFIG["INBOUND_POSTAGE_THRESHOLD_USD"]:
        return FEE_CONFIG["INBOUND_POSTAGE_LOW_USD"]
    return FEE_CONFIG["INBOUND_POSTAGE_HIGH_USD"]


def landed_basis(
    price: float,
    tax_rate: float = FEE_CONFIG["DEFAULT_TAX_RATE"],
    channel: Channel = "direct",
) -> float:
    """Scalar landed acquisition cost including sales tax, inbound postage, and channel freight."""
    return float(
        (price * (1.0 + tax_rate)) + _inbound_postage_scalar(price) + _channel_freight(channel)
    )


def landed_basis_series(
    prices: Union[pd.Series, np.ndarray],
    tax_rate: float = FEE_CONFIG["DEFAULT_TAX_RATE"],
    channel: Channel = "direct",
) -> Union[pd.Series, np.ndarray]:
    """Vectorized landed acquisition cost matching landed_basis."""
    is_series = isinstance(prices, pd.Series)
    index = prices.index if is_series else None
    p = (
        prices.to_numpy(dtype=np.float64, na_value=np.nan)
        if is_series
        else np.asarray(prices, dtype=np.float64)
    )
    inbound = np.where(
        p < FEE_CONFIG["INBOUND_POSTAGE_THRESHOLD_USD"],
        FEE_CONFIG["INBOUND_POSTAGE_LOW_USD"],
        FEE_CONFIG["INBOUND_POSTAGE_HIGH_USD"],
    )
    basis = (p * (1.0 + tax_rate)) + inbound + _channel_freight(channel)
    if is_series:
        return pd.Series(basis, index=index, dtype=np.float64)
    return basis


def ck_credit_payout(ck_cash_price: Union[float, pd.Series, np.ndarray]):
    """Card Kingdom Store Credit payout (+30% bonus multiplier)."""
    return ck_cash_price * FEE_CONFIG["STORE_CREDIT_MULTIPLIER"]


def spatial_landed_basis_sql(price_expr: str) -> str:
    """SQL expression for spatial CK landed acquisition basis derived from FEE_CONFIG."""
    tax_mult = 1.0 + FEE_CONFIG["DEFAULT_TAX_RATE"]
    thresh = FEE_CONFIG["INBOUND_POSTAGE_THRESHOLD_USD"]
    low_post = FEE_CONFIG["INBOUND_POSTAGE_LOW_USD"]
    high_post = FEE_CONFIG["INBOUND_POSTAGE_HIGH_USD"]
    freight = FEE_CONFIG["OUTBOUND_BATCH_FREIGHT_USD"]
    return (
        f"({price_expr} * {tax_mult} + "
        f"CASE WHEN {price_expr} < {thresh} THEN {low_post} ELSE {high_post} END + "
        f"{freight})"
    )


def ck_credit_payout_sql(price_expr: str) -> str:
    """SQL expression for Card Kingdom store credit payout derived from FEE_CONFIG."""
    return f"({price_expr} * {FEE_CONFIG['STORE_CREDIT_MULTIPLIER']})"
