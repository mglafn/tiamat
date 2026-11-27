"""
src/etl/schema.py
-----------------
Shared DuckDB ENUM vocabulary, vendor filters, and display sentinels.
"""

PRICE_FORMATS = ("paper", "mtgo")
PRICE_VENDORS = (
    "tcgplayer",
    "cardkingdom",
    "cardmarket",
    "cardsphere",
    "starcitygames",
    "cardhoarder",
    "manapool",
)
LIST_TYPES = ("retail", "buylist")
FINISHES = ("normal", "foil", "etched")

# Excluded during USD ingestion/analytics (Cardmarket quotes in EUR)
NON_USD_VENDORS = ("cardmarket",)

CONSENSUS_VENDOR = "consensus"
UNKNOWN_CARD_NAME = "Unknown Asset"
NO_SET_CODE = "OTC"


def _sql_values(values: tuple[str, ...]) -> str:
    return ", ".join(f"'{value}'" for value in values)


NON_USD_VENDORS_SQL = _sql_values(NON_USD_VENDORS)

PRICE_ENUM_DDL = f"""
    CREATE OR REPLACE TYPE price_format AS ENUM ({_sql_values(PRICE_FORMATS)});
    CREATE OR REPLACE TYPE price_vendor AS ENUM ({_sql_values(PRICE_VENDORS)});
    CREATE OR REPLACE TYPE price_list_type AS ENUM ({_sql_values(LIST_TYPES)});
    CREATE OR REPLACE TYPE price_finish AS ENUM ({_sql_values(FINISHES)});
"""
