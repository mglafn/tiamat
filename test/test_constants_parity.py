"""
test/test_constants_parity.py
-----------------------------
Ensures frontend TypeScript fee and policy mirrors stay synchronized with
src/config.py and guards key config invariants.
"""

from pathlib import Path
import re
import pytest

from src.analytics.condition import DEFAULT_CONDITION_POLICY
from src.config import BASE_DIR, EVAL_CONFIG, FEATURE_COLS, FEE_CONFIG, MODEL_CONFIG
from src.pricing.fees import derive_dead_zone_max


def _parse_ts_numeric_object(ts_path: Path, export_name: str) -> dict[str, float]:
    content = ts_path.read_text(encoding="utf-8")
    content = re.sub(r"//.*?$", "", content, flags=re.MULTILINE)
    content = re.sub(r"/\*.*?\*/", "", content, flags=re.DOTALL)
    match = re.search(
        rf"export\s+const\s+{re.escape(export_name)}\s*=\s*\{{(.*?)\}}\s*as\s+const",
        content,
        re.DOTALL,
    )
    assert match is not None, f"Could not locate {export_name} in {ts_path}"

    parsed: dict[str, float] = {}
    for raw_line in match.group(1).splitlines():
        line = raw_line.strip().rstrip(",")
        if not line:
            continue
        key, value = line.split(":", 1)
        parsed[key.strip()] = float(value.strip())
    return parsed


@pytest.mark.fee_contract
def test_fee_config_matches_typescript_constants():
    ts_constants = _parse_ts_numeric_object(BASE_DIR / "lib" / "constants.ts", "FEE_CONSTANTS")
    assert set(ts_constants.keys()) == set(FEE_CONFIG.keys())
    for key, py_val in FEE_CONFIG.items():
        assert ts_constants[key] == py_val, f"Drift on {key}: TS={ts_constants[key]} vs PY={py_val}"


@pytest.mark.placeholder_policy
def test_policy_mirrors_match_typescript_constants():
    ts_policy = _parse_ts_numeric_object(BASE_DIR / "lib" / "policy.ts", "POLICY_MIRRORS")
    expected = {
        "DEFAULT_ROI_HURDLE_PCT": MODEL_CONFIG["DEFAULT_ROI_HURDLE_PCT"],
        "Q10_FLOOR_PCT": MODEL_CONFIG["Q10_FLOOR_PCT"],
        "DEFAULT_KAPPA_PCT": round(float(DEFAULT_CONDITION_POLICY.evaluate(10.0)) * 100.0, 4),
        "DEFAULT_TAX_RATE_PCT": round(FEE_CONFIG["DEFAULT_TAX_RATE"] * 100.0, 4),
    }
    assert set(ts_policy.keys()) == set(expected.keys())
    for key, py_val in expected.items():
        assert ts_policy[key] == py_val, f"Drift on {key}: TS={ts_policy[key]} vs PY={py_val}"


@pytest.mark.fee_contract
def test_dead_zone_ceilings_match_derived_schedule():
    assert derive_dead_zone_max(is_pro=False) == FEE_CONFIG["DIRECT_DEAD_ZONE_MAX"]
    assert derive_dead_zone_max(is_pro=True) == FEE_CONFIG["DIRECT_DEAD_ZONE_MAX_PRO"]


def test_feature_cols_and_embargo_invariants():
    assert len(FEATURE_COLS) == len(set(FEATURE_COLS)), "Duplicate entries in FEATURE_COLS"
    assert MODEL_CONFIG["EMBARGO_DAYS"] == EVAL_CONFIG["PURGE_HORIZON_DAYS"]