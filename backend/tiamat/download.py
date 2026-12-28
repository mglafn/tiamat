"""
tiamat/download.py
-----------------------
Streams MTGJSON AllPrices and cards.csv archives into the local raw feed directory.
"""

import logging
import lzma
import shutil
from dataclasses import dataclass
from pathlib import Path

import requests

from tiamat.config import ALL_PRICES_XZ_PATH, CARDS_CSV_PATH, RAW_DATA_DIR, ensure_data_dirs

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class FeedSpec:
    filename: str
    url: str
    extract_to: Path | None = None


FEEDS: tuple[FeedSpec, ...] = (
    FeedSpec(ALL_PRICES_XZ_PATH.name, "https://mtgjson.com/api/v5/AllPrices.json.xz"),
    FeedSpec("cards.csv.xz", "https://mtgjson.com/api/v5/csv/cards.csv.xz", CARDS_CSV_PATH),
)


def _download_file(url: str, destination: Path, filename: str) -> None:
    logger.info("Downloading %s from %s", filename, url)
    part_path = destination.with_name(f"{destination.name}.part")
    bytes_written = 0

    try:
        with requests.get(url, stream=True, timeout=120) as response:
            response.raise_for_status()
            with open(part_path, "wb") as f:
                for chunk in response.iter_content(chunk_size=1024 * 1024):
                    if chunk:
                        f.write(chunk)
                        bytes_written += len(chunk)
        part_path.replace(destination)
        logger.info("Downloaded %s (%.1f MB)", filename, bytes_written / (1024 * 1024))
    except Exception:
        part_path.unlink(missing_ok=True)
        raise


def _decompress_cards_csv(compressed_path: Path, extracted_path: Path) -> None:
    part_path = extracted_path.with_name(f"{extracted_path.name}.part")
    logger.info("Decompressing %s -> %s", compressed_path.name, extracted_path.name)
    try:
        with lzma.open(compressed_path, "rb") as f_in, open(part_path, "wb") as f_out:
            shutil.copyfileobj(f_in, f_out, length=1024 * 1024)
        part_path.replace(extracted_path)
        compressed_path.unlink()
        logger.info("Ready: %s", extracted_path)
    except Exception:
        part_path.unlink(missing_ok=True)
        raise


def download_feeds() -> None:
    ensure_data_dirs(RAW_DATA_DIR)
    for feed in FEEDS:
        compressed_path = RAW_DATA_DIR / feed.filename
        _download_file(feed.url, compressed_path, feed.filename)
        if feed.extract_to is not None:
            _decompress_cards_csv(compressed_path, feed.extract_to)
        else:
            logger.info("Ready (compressed archive): %s", compressed_path)


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    download_feeds()
