"""
test/test_pricing_parity.py
---------------------------
SQL-vs-Python pricing parity tests and characterization of scalar-vs-frame
Direct flip exit rounding behavior.
"""

import duckdb
import pandas as pd
import pytest

from src.analytics.inference import evaluate_direct_flip_frame, evaluate_direct_flip_scalar
from src.pricing.fees import (
    calculate_direct_payout,
    ck_credit_payout,
    ck_credit_payout_sql,
    landed_basis,
    spatial_landed_basis_sql,
)


@pytest.mark.fee_contract
@pytest.mark.parametrize("price", [0.40, 2.49, 4.99, 5.00, 15.00, 100.00])
def test_spatial_sql_matches_python_pricing(price: float):
    conn = duckdb.connect(":memory:")
    try:
        basis_expr = spatial_landed_basis_sql("price")
        payout_expr = ck_credit_payout_sql("price")
        sql_basis, sql_payout = conn.execute(
            f"SELECT {basis_expr}, {payout_expr} FROM (SELECT ?::DOUBLE AS price)",
            [price],
        ).fetchone()
    finally:
        conn.close()

    assert sql_basis == pytest.approx(landed_basis(price, channel="spatial_ck"))
    assert sql_payout == pytest.approx(ck_credit_payout(price))


@pytest.mark.fee_contract
@pytest.mark.parametrize(
    ("price", "is_pro", "expected_payout"),
    [
        (0.39, False, 0.00),
        (0.40, False, 0.20),
        (2.49, False, 1.25),
        (2.50, False, 1.25),
        (2.67, False, 1.25),
        (2.68, False, 1.25),
        (2.75, True, 1.25),
        (2.76, True, 1.25),
        (5.00, False, 3.30),
        (5.00, True, 3.17),
        (100.00, False, 87.24),
        (100.00, True, 84.74),
        (1000.00, False, 897.00),
        (1000.00, True, 872.00),
    ],
)
def test_direct_payout_golden_schedule(price: float, is_pro: bool, expected_payout: float):
    assert calculate_direct_payout(price, tax_rate=0.075, clamp_dead_zone=True, is_pro=is_pro) == (
        expected_payout
    )


@pytest.mark.placeholder_policy
def test_scalar_and_frame_flip_economics_match_on_exact_cent_exit():
    scalar = evaluate_direct_flip_scalar(
        current_price=10.00,
        pred_return_pct=50.0,
        q10_return_pct=-5.0,
        is_pro=False,
    )
    frame_df = pd.DataFrame(
        [
            {
                "current_price": 10.00,
                "pred_magnitude": 50.0,
                "cqr_lpb": -5.0,
                "amihud_illiquidity_30d": 0.0,
            }
        ]
    )
    frame = evaluate_direct_flip_frame(frame_df, is_pro=False).iloc[0]

    assert scalar.basis == pytest.approx(float(frame["basis"]))
    assert scalar.expected_exit_price == pytest.approx(float(frame["exp_exit"]))
    assert scalar.expected_payout == pytest.approx(float(frame["exp_exit_payout"]))
    assert scalar.exp_net_roi_pct == pytest.approx(float(frame["exp_net_roi_pct"]))
    assert scalar.allocated_units == int(frame["allocated_units"])


@pytest.mark.placeholder_policy
def test_characterize_scalar_vs_frame_exit_rounding_divergence():
    # Characterizes current divergence prior to Phase C unification:
    # 0.39 * 1.02 = 0.3978; scalar rounds to $0.40 (eligible), frame passes $0.3978 (< $0.40 floor).
    scalar_floor = evaluate_direct_flip_scalar(
        current_price=0.39,
        pred_return_pct=2.0,
        q10_return_pct=-5.0,
        is_pro=False,
    )
    frame_floor = evaluate_direct_flip_frame(
        pd.DataFrame(
            [{"current_price": 0.39, "pred_magnitude": 2.0, "cqr_lpb": -5.0}]
        ),
        is_pro=False,
    ).iloc[0]

    assert scalar_floor.expected_exit_price == 0.40
    assert float(frame_floor["exp_exit"]) == pytest.approx(0.3978)
    assert scalar_floor.expected_payout == pytest.approx(0.20 * 0.985)
    assert float(frame_floor["exp_exit_payout"]) == 0.0
    assert (scalar_floor.exp_net_roi_pct - float(frame_floor["exp_net_roi_pct"])) > 13.5

    # 2.00 * 1.3365 = 2.673; scalar rounds to $2.67 (clamped to $2.49 -> $1.25),
    # whereas frame passes $2.673 (above $2.67 dead-zone ceiling -> $1.24).
    scalar_dz = evaluate_direct_flip_scalar(
        current_price=2.00,
        pred_return_pct=33.65,
        q10_return_pct=-5.0,
        is_pro=False,
    )
    frame_dz = evaluate_direct_flip_frame(
        pd.DataFrame(
            [{"current_price": 2.00, "pred_magnitude": 33.65, "cqr_lpb": -5.0}]
        ),
        is_pro=False,
    ).iloc[0]

    assert scalar_dz.expected_exit_price == 2.67
    assert scalar_dz.is_dead_zone_clamped is True
    assert scalar_dz.expected_payout == pytest.approx(1.25 * 0.985)
    assert float(frame_dz["exp_exit_payout"]) == pytest.approx(1.24 * 0.985)