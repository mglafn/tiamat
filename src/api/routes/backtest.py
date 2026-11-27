"""Holdout backtest simulation endpoint."""

from typing import Optional

from fastapi import APIRouter, Query

from src.analytics.backtest import run_arbitrage_backtest
from src.api.deps import get_db_path, get_model_path
from src.api.errors import FeatureStoreError, ServiceUnavailableError
from src.api.schemas import BacktestResponse
from src.config import MODEL_CONFIG

router = APIRouter()


@router.get("/api/v1/backtest", response_model=BacktestResponse, tags=["Analytics"])
def get_backtest_simulation(
    hurdle: float = Query(MODEL_CONFIG["DEFAULT_ROI_HURDLE_PCT"], ge=0.0, le=50.0),
    tau: Optional[float] = Query(None, ge=0.05, le=0.99),
    filter_mode: str = Query("cqr_veto", pattern="^(cqr_veto|exp_roi|win_roi)$"),
    sizing: str = Query("kelly", pattern="^(flat|kelly)$"),
    top_daily: int = Query(0, ge=0, le=20),
    is_pro: bool = Query(False),
):
    try:
        return run_arbitrage_backtest(
            min_net_roi_pct=hurdle,
            tau=tau,
            filter_mode=filter_mode,
            sizing=sizing,
            top_daily=top_daily,
            is_pro=is_pro,
            db_path=get_db_path(),
            model_path=get_model_path(),
            as_dict=True,
        )
    except FileNotFoundError as exc:
        raise ServiceUnavailableError(str(exc)) from exc
    except (AttributeError, ModuleNotFoundError, EOFError) as exc:
        raise ServiceUnavailableError(
            f"Model artifact stale or unreadable ({exc}); retrain via train_forecast.py."
        ) from exc
    except Exception as exc:
        raise FeatureStoreError(f"Backtest simulation failed: {exc}") from exc
