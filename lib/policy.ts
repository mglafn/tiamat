/**
 * lib/policy.ts
 * -------------
 * Non-fee policy defaults mirrored from Python config/policies, plus UI-only display thresholds.
 */

export const POLICY_MIRRORS = {
  // mirrors src/config.py MODEL_CONFIG["DEFAULT_ROI_HURDLE_PCT"]
  DEFAULT_ROI_HURDLE_PCT: 8.0,
  // mirrors src/config.py MODEL_CONFIG["Q10_FLOOR_PCT"]
  Q10_FLOOR_PCT: -15.0,
  // PLACEHOLDER (HQ-03) — mirrors src/analytics/condition.py FlatConditionPolicy default
  DEFAULT_KAPPA_PCT: 98.5,
  // mirrors src/config.py FEE_CONFIG["DEFAULT_TAX_RATE"] as percentage
  DEFAULT_TAX_RATE_PCT: 7.5,
} as const

export const DISPLAY_THRESHOLDS = {
  HOT_SPREAD_PCT: 25.0,
  GOOD_BLENDED_ROI_PCT: 10.0,
  TICKER_ITEMS: 16,
  SENSITIVITY_TAX_PCTS: [5.0, 7.5, 10.0] as const,
  SENSITIVITY_KAPPA_PCTS: [99.0, 97.0, 95.0] as const,
} as const