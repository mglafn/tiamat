# Model Evaluation

This report records the holdout evaluation and serving refit written to
`dim_model_metadata` by the analytics-only pipeline run on 2026-12-28. The scored price
snapshot is dated 2026-12-25. Metrics are historical and should not be read as a promise
of future results.

## Task and split

The classifier estimates the probability that a card's forward return is at least
`+12%` in the inclusive `[7D, 8D]` target window. The holdout is the final chronological
split; the validation split is used to tune the `F0.5` probability threshold. An
8-day embargo separates the temporal splits.

| Split | Date range | Labeled rows |
| --- | --- | ---: |
| Train | 2026-09-26 – 2026-11-08 | 2,587,532 |
| Validation | 2026-11-17 – 2026-11-28 | 726,657 |
| Holdout | 2026-12-07 – 2026-12-18 | 732,627 |
| Serving refit | 2026-09-26 – 2026-12-18 | 5,024,081 |

The holdout spike base rate was **2.52%**. The production classifier was subsequently
refit using all 5,024,081 labeled rows. The latest snapshot has 61,674 scored rows.

## Holdout results

The selected threshold was `0.1533`; it was tuned on validation for `F0.5` (precision
weighted more heavily than recall). At this threshold, 15,241 holdout rows were flagged.

| Metric | Classifier | XGBoost volatility-only baseline | Raw 14-day volatility baseline |
| --- | ---: | ---: | ---: |
| PR-AUC | 0.1397 | 0.0952 | 0.0898 |
| Top 20% spike rate | 8.44% | 8.11% | 8.12% |
| Top 5% spike rate | 16.90% | 13.22% | 12.96% |
| Top 2% spike rate | 21.16% | 14.13% | 13.10% |
| Top 1% spike rate | 24.67% | 14.13% | 11.55% |
| Top 100 per day spike rate | 35.42% | 10.83% | 4.25% |

| Threshold/calibration metric | Result |
| --- | ---: |
| Precision | 20.9% |
| Recall | 17.3% |
| `F0.5` | 0.201 |
| Brier score | 0.02297 |
| Brier skill score | 0.0645 |
| Expected calibration error | 0.139 percentage points |

`PR-AUC` and the top-ranked spike rates describe ranking performance on this one
chronological holdout. The baseline comparisons use the same test observations.

## Calibration

Predicted and observed rates by probability band on the holdout:

| Probability band | Rows | Mean predicted | Observed spike rate |
| --- | ---: | ---: | ---: |
| 0–5% | 644,341 | 1.30% | 1.30% |
| 5–10% | 53,102 | 6.93% | 7.66% |
| 10–20% | 27,656 | 13.72% | 15.06% |
| 20–30% | 5,466 | 23.78% | 21.81% |
| 30–50% | 1,976 | 35.97% | 30.77% |
| 50–100% | 86 | 54.74% | 61.63% |

The highest-probability band is small, so its observed rate is especially sensitive to
the individual outcomes in the holdout.

## Feature set

The model uses these 10 features: `volatility_14d`, `price_vs_sma7_pct`,
`daily_return_pct`, `slope_3obs_pct_per_day`, `sma_ratio`, `vendor_delta_7d`,
`bid_ask_spread_ratio`, `spread_velocity_7d`, `is_foil`, and `rarity_score`.
`volatility_14d` was the largest feature importance in this run (0.5304); importance is
model-specific and is not a causal explanation.

## Illustrative return and fee summary

On the threshold-selected holdout signals, mean gross return was **+3.77%** with a
53.11% win rate. The illustrative marketplace preset reduced mean return to **−23.35%**
with a 6.56% win rate. It applies 13.25% plus $0.30 and excludes sales tax, shipping,
the per-item commission cap, and other costs. These estimates show that gross ranking
performance does not imply positive net economics.

| Entry tier | Signals | Gross mean / win rate | Marketplace mean / win rate |
| --- | ---: | ---: | ---: |
| $1–$5 | 11,941 | +3.31% / 52.68% | −26.49% / 5.35% |
| $5–$20 | 2,779 | +5.58% / 55.74% | −12.33% / 10.94% |
| $20+ | 521 | +4.70% / 49.14% | −9.95% / 10.94% |

## Caveats

- This is a single holdout window, not a prospective or randomized trading test.
- Rows are card/finish observations; repeated observations are not independent trades.
- The dashboard scores cards from historical vendor quotes. It does not account for
  order availability, condition, execution, liquidity, inventory, or price impact.
- Thresholds, fee estimates, and evaluation results can change when new feeds arrive
  and the pipeline is rerun.
