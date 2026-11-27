"""
src/etl/extract_prices.py
-------------------------
Low-memory ijson streaming generator over MTGJSON AllPrices.json(.xz) feeds.
"""

import lzma
from pathlib import Path

import ijson

from src.config import resolve_raw_prices_path


def stream_mtg_prices(file_path: str | Path):
    path = Path(file_path)
    print(f"Starting stream extraction from {path}...")
    opener = lzma.open if path.suffix == ".xz" else open
    with opener(path, "rb") as f:
        for card_uuid, price_data in ijson.kvitems(f, "data"):
            yield card_uuid, price_data


def main() -> None:
    raw_data_path = resolve_raw_prices_path()
    if not raw_data_path.exists():
        print("Please download AllPrices.json.xz and place it in data/raw/")
        return

    for processed_count, (uuid, data) in enumerate(stream_mtg_prices(raw_data_path), start=1):
        print(f"Found UUID: {uuid}")
        print(f"Data keys available: {list(data.keys())}\n")
        if processed_count >= 3:
            print("Successfully streamed 3 records. Exiting test run.")
            break


if __name__ == "__main__":
    main()
