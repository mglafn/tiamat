"""
src/analytics/flipper_rules.py
------------------------------
Declarative Flipper gate specifications, funnel counts, and veto formatters.
"""

from dataclasses import dataclass
from typing import Callable, Protocol

import pandas as pd

from src.config import MODEL_CONFIG, SIZING_CONFIG


@dataclass(frozen=True)
class FlipperGates:
    """Vectorized Flipper gate masks and structured funnel inspection."""

    stage1_spike: pd.Series
    q10_floor_ok: pd.Series
    decay_ok: pd.Series
    roi_hurdle_ok: pd.Series
    sized_ok: pd.Series
    passed: pd.Series

    def funnel_counts(self, total_label: str, include_sizing: bool = True) -> dict[str, int]:
        hurdle_mask = (
            self.passed
            if include_sizing
            else (self.stage1_spike & self.q10_floor_ok & self.decay_ok & self.roi_hurdle_ok)
        )
        return {
            total_label: len(self.stage1_spike),
            "Stage 1 Spike Mover (τ)": int(self.stage1_spike.sum()),
            "q10 Downside Floor Passed": int((self.stage1_spike & self.q10_floor_ok).sum()),
            "Set Decay Filter Passed": int(
                (self.stage1_spike & self.q10_floor_ok & self.decay_ok).sum()
            ),
            "Net ROI Hurdle Cleared": int(hurdle_mask.sum()),
        }


class FlipperEntryRule(Protocol):
    """Swap point for HQ-01 Flipper entry logic."""

    prob_threshold: float
    q10_floor_pct: float
    decay_floor_pct: float
    min_net_roi_pct: float
    max_position_dollars: float

    def evaluate_batch(self, df: pd.DataFrame) -> FlipperGates: ...

    def veto_reasons_scalar(
        self,
        move_prob: float,
        cqr_lpb: float,
        decay_3d: float,
        net_expected_roi_pct: float,
        basis: float,
        allocated_units: int,
    ) -> list[str]: ...

    def primary_veto_reason(self, row: pd.Series) -> str: ...


@dataclass(frozen=True)
class GateSpec:
    """Single defensive Flipper risk gate mapping batch checks to CLI veto text."""

    key: str
    passed_mask: Callable[["BuyerRadarProxyFlipperRule", pd.DataFrame], pd.Series]
    cli_reason: Callable[["BuyerRadarProxyFlipperRule", pd.Series], str]


_TRAP_GATES: tuple[GateSpec, ...] = (
    GateSpec(
        key="q10_floor",
        passed_mask=lambda r, df: df["cqr_lpb"] >= r.q10_floor_pct,
        cli_reason=lambda r, row: (
            f"Downside Floor Breach ({row['cqr_lpb']:.1f}% < {r.q10_floor_pct:.1f}%)"
        ),
    ),
    GateSpec(
        key="decay_floor",
        passed_mask=lambda r, df: df["price_decay_velocity_3d"] >= r.decay_floor_pct,
        cli_reason=lambda _r, row: (
            f"Active Falling Knife ({row['price_decay_velocity_3d']:.2f}%/d)"
        ),
    ),
    GateSpec(
        key="roi_hurdle",
        passed_mask=lambda r, df: df["exp_net_roi_pct"] >= r.min_net_roi_pct,
        cli_reason=lambda r, row: (
            f"Sub-Hurdle E[ROI] ({row['exp_net_roi_pct']:.1f}% < {r.min_net_roi_pct:.1f}%)"
        ),
    ),
    GateSpec(
        key="capital_cap",
        passed_mask=lambda _r, df: df["allocated_units"] > 0,
        cli_reason=lambda _r, _row: "Exceeds Position Dollar Ceiling",
    ),
)


@dataclass(frozen=True)
class BuyerRadarProxyFlipperRule:
    """
    PLACEHOLDER (HQ-01): Reuses calibrated Buyer Radar tau on q_0.90 pending
    a dedicated Flipper entry specification.
    """

    prob_threshold: float
    q10_floor_pct: float = MODEL_CONFIG["Q10_FLOOR_PCT"]
    decay_floor_pct: float = MODEL_CONFIG["DECAY_VELOCITY_FLOOR_PCT"]
    min_net_roi_pct: float = MODEL_CONFIG["DEFAULT_ROI_HURDLE_PCT"]
    max_position_dollars: float = SIZING_CONFIG["MAX_POSITION_DOLLARS"]

    def evaluate_batch(self, df: pd.DataFrame) -> FlipperGates:
        stage1 = (df["move_prob"] >= self.prob_threshold) & (df["pred_magnitude"] > 0.0)
        masks = {gate.key: gate.passed_mask(self, df) for gate in _TRAP_GATES}
        passed = (
            stage1
            & masks["q10_floor"]
            & masks["decay_floor"]
            & masks["roi_hurdle"]
            & masks["capital_cap"]
        )
        return FlipperGates(
            stage1_spike=stage1,
            q10_floor_ok=masks["q10_floor"],
            decay_ok=masks["decay_floor"],
            roi_hurdle_ok=masks["roi_hurdle"],
            sized_ok=masks["capital_cap"],
            passed=passed,
        )

    def veto_reasons_scalar(
        self,
        move_prob: float,
        cqr_lpb: float,
        decay_3d: float,
        net_expected_roi_pct: float,
        basis: float,
        allocated_units: int,
    ) -> list[str]:
        reasons = []
        if move_prob < self.prob_threshold:
            reasons.append(
                f"Insufficient Spike Probability ({move_prob:.1%} < {self.prob_threshold:.1%})"
            )
        if cqr_lpb < self.q10_floor_pct:
            reasons.append(f"Downside Floor Breach ({cqr_lpb:.1f}% < {self.q10_floor_pct:.1f}%)")
        if decay_3d < self.decay_floor_pct:
            reasons.append(
                f"Active Price Decay / Falling Knife "
                f"({decay_3d:.2f}%/day < {self.decay_floor_pct:.2f}%/day)"
            )
        if net_expected_roi_pct < self.min_net_roi_pct:
            reasons.append(
                f"Net ROI Below Hurdle ({net_expected_roi_pct:.1f}% < {self.min_net_roi_pct:.1f}%)"
            )
        if basis > self.max_position_dollars or (
            allocated_units <= 0 and cqr_lpb >= self.q10_floor_pct and net_expected_roi_pct > 0.0
        ):
            reasons.append(f"Position Exceeds Capital Ceiling (${self.max_position_dollars:.2f})")
        return reasons

    def primary_veto_reason(self, row: pd.Series) -> str:
        gate_values = {
            "q10_floor": row["cqr_lpb"] >= self.q10_floor_pct,
            "decay_floor": row["price_decay_velocity_3d"] >= self.decay_floor_pct,
            "roi_hurdle": row["exp_net_roi_pct"] >= self.min_net_roi_pct,
            "capital_cap": row["allocated_units"] > 0,
        }
        for gate in _TRAP_GATES:
            if not gate_values[gate.key]:
                return gate.cli_reason(self, row)
        return "Microstructural Drag"
