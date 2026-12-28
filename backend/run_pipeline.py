"""
backend/run_pipeline.py
-----------------------
Single-swap CLI orchestrator: download -> load -> build features -> train -> score.
Full/incremental runs populate one temporary DuckDB file and swap it in only after
scoring succeeds, keeping existing forecasts online if any stage fails.
"""

import argparse
import logging
import time

from tiamat.config import DB_PATH, ensure_data_dirs
from tiamat.db import write_connection
from tiamat.download import download_feeds
from tiamat.features import build_analytical_features
from tiamat.load import run_load_stages, staged_db_build
from tiamat.model import train_and_score

logger = logging.getLogger(__name__)


def run_pipeline(*, analytics_only: bool = False, full_rebuild: bool = False) -> None:
    started = time.perf_counter()
    if analytics_only:
        logger.info("[1/2] Rebuilding features in %s", DB_PATH)
        build_analytical_features(DB_PATH)
        logger.info("[2/2] Training classifier and scoring latest snapshot")
        train_and_score(DB_PATH)
    else:
        ensure_data_dirs(DB_PATH.parent)
        logger.info("[1/3] Downloading raw MTGJSON feeds")
        download_feeds()
        temp_db_path = DB_PATH.with_name(f"{DB_PATH.stem}_pipeline_tmp{DB_PATH.suffix}")
        with staged_db_build(DB_PATH, temp_db_path):
            logger.info("[2/3] Loading feed and building features in %s", temp_db_path)
            with write_connection(temp_db_path) as conn:
                run_load_stages(conn, prev_db_path=None if full_rebuild else DB_PATH)
            logger.info("[3/3] Training classifier and scoring latest snapshot")
            train_and_score(temp_db_path)
    logger.info("Pipeline complete in %.2fs.", time.perf_counter() - started)


def main() -> None:
    parser = argparse.ArgumentParser(description="Tiamat ETL and watchlist pipeline runner")
    parser.add_argument(
        "--analytics-only", "-a", action="store_true", help="Skip download and DuckDB load"
    )
    parser.add_argument(
        "--full-rebuild",
        action="store_true",
        help="Discard existing DuckDB history when loading the current feed",
    )
    args = parser.parse_args()

    if args.analytics_only and args.full_rebuild:
        parser.error("--full-rebuild cannot be used with --analytics-only")

    run_pipeline(analytics_only=args.analytics_only, full_rebuild=args.full_rebuild)


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    main()
