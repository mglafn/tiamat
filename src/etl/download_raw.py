"""
src/etl/download_raw.py
-----------------------
Streams MTGJSON AllPrices and cards.csv archives into the local raw feed directory.
"""

import lzma
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import requests

from src.cli.console import print_banner, print_msg, status, step_progress
from src.config import CARDS_CSV_PATH, RAW_DATA_DIR, ensure_data_dirs


@dataclass(frozen=True)
class FeedSpec:
    filename: str
    url: str
    extract_to: Optional[Path] = None


FEEDS: tuple[FeedSpec, ...] = (
    FeedSpec("AllPrices.json.xz", "https://mtgjson.com/api/v5/AllPrices.json.xz"),
    FeedSpec("cards.csv.xz", "https://mtgjson.com/api/v5/csv/cards.csv.xz", CARDS_CSV_PATH),
)
URLS = {feed.filename: feed.url for feed in FEEDS}


def _download_file(url: str, destination: Path, filename: str) -> None:
    print_msg(
        f"[bold cyan]↓ Downloading[/bold cyan] [bold white]{filename}[/bold white] "
        f"from [dim]{url}[/dim]"
    )
    response = requests.get(url, stream=True, timeout=120)
    response.raise_for_status()
    total_size = int(response.headers.get("content-length", 0))

    with step_progress(f"Fetching {filename}", total=total_size, download=True) as task:
        with open(destination, "wb") as f:
            for chunk in response.iter_content(chunk_size=1024 * 1024):
                if chunk:
                    f.write(chunk)
                    task.update(advance=len(chunk))


def _decompress_cards_csv(compressed_path: Path, extracted_path: Path) -> None:
    with status(
        f"[bold yellow]Decompressing {compressed_path.name} -> {extracted_path.name}...[/bold yellow]"
    ):
        with lzma.open(compressed_path, "rb") as f_in, open(extracted_path, "wb") as f_out:
            shutil.copyfileobj(f_in, f_out, length=1024 * 1024)
        compressed_path.unlink()
    print_msg(f"  [bold green]✓ Ready:[/bold green] [white]{extracted_path}[/white]\n")


def download_feeds() -> None:
    ensure_data_dirs()
    print_banner(
        "MTGJSON Streaming Data Ingestion Feed",
        "Acquiring bulk price matrices and comprehensive card dimension tables",
    )

    for feed in FEEDS:
        compressed_path = RAW_DATA_DIR / feed.filename
        _download_file(feed.url, compressed_path, feed.filename)
        if feed.extract_to is not None:
            _decompress_cards_csv(compressed_path, feed.extract_to)
        else:
            print_msg(
                f"  [bold green]✓ Ready (compressed archive):[/bold green] "
                f"[white]{compressed_path}[/white]\n"
            )


if __name__ == "__main__":
    download_feeds()
