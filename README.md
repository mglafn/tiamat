<<<<<<< Updated upstream
# Secondary Market Trading Terminal & Price Forecasting Pipeline

A quantitative data pipeline, machine learning forecasting service, and trading terminal for secondary market collectible assets (Magic: The Gathering).

The system streams and processes high-cardinality multi-vendor pricing feeds (>1.2GB daily) under a strict 150MB RAM footprint, engineers rolling technical features in DuckDB, and forecasts 7-day price returns using a two-stage hurdle XGBoost model calibrated against real-world fulfillment fees and grading risks.
=======
# Tiamat Forecast

Tiamat is a research pipeline and dashboard for ranking Magic: The Gathering cards by
their estimated probability of a short-term price spike. It streams MTGJSON price and
card data into DuckDB, engineers a daily feature store, trains an XGBoost classifier,
and serves scored watchlist rows through a read-only FastAPI API and a Next.js UI.

The model estimates the probability that a card's return reaches **at least +12% over
the 7–8 day forward label window**. This is a ranking signal, not a price target,
guarantee, or recommendation to trade. See [the latest evaluation](docs/experiments.md)
for the holdout results, baselines, calibration, and illustrative fee impact.
>>>>>>> Stashed changes

## Architecture

- **ETL:** `backend/tiamat/download.py` fetches the MTGJSON feeds; `load.py` filters and
  cleans price series and builds the DuckDB tables. Normal pipeline runs stage a database
  rebuild and swap it into place after scoring succeeds.
- **Features:** `features.py` builds price histories, 10 model features, and labeled
  forward returns. The model uses TCGplayer retail pricing with buylist, vendor, finish,
  and card metadata where available.
- **Model:** `model.py` evaluates a single binary spike classifier against volatility
  baselines, reports ranking and calibration metrics, refits on all labeled rows, and
  writes current scores and metadata into DuckDB.
- **API:** `api.py` reads the scored database without loading the training model.
- **Web:** `web/` is a Next.js dashboard for the watchlist, per-card history and details,
  model evaluation, and card search.

<<<<<<< Updated upstream
- **Streaming ETL (<150MB RAM):** Parses nested JSON files (>1.2GB) using `ijson` chunk generators and batches them into DuckDB columnar storage without exceeding memory constraints.
- **DuckDB Feature Store & ASOF Joins:** Computes rolling moving averages (SMA-7, SMA-30), volatility, and spread velocity using SQL window functions. Uses `ASOF JOIN` to align asynchronous Card Kingdom buylist quotes to preceding TCGplayer retail prices, preventing temporal lookahead bias.
- **Two-Stage Hurdle ML Model:** Solves asset zero-inflation (where over 65% of cards have 0.0% return over 7 days).
  - *Stage 1 (Classifier):* Predicts breakout volatility P(|Return| >= 4.5%) using weighted log-loss.
  - *Stage 2 (Regressor):* Predicts return magnitude strictly on verified movers using L1 loss.
  - *Decision Gate:* Filters out stationary assets unless breakout probability clears a validation-tuned threshold (tau = 0.89).
- **Anti-Leakage Chronological Partitions:** Enforces 14-day calendar embargoes between Train, Validation, and Test splits to match the 7-to-14 day forward target horizon.
- **Fulfillment & Fee Modeling:** 
  - Implements TCGplayer Direct piecewise fee tiers and payment processing drag.
  - Automatically clamps the [$2.50, $2.67] fee cliff dead-zone to $2.49 to optimize net payout.
  - Incorporates condition downgrade risk haircuts (kappa_risk) to model intake grading attrition.
  - Enforces IEEE 754 Banker's Rounding (ROUND_HALF_EVEN) across all ledger calculations.
- **Interactive Trading Terminal:** Next.js 15 interface with linear SVG time-series charting, keyboard navigation (J / K / Space), dynamic fee decomposition waterfall charts, and CSV manifest export.

---

## Model Benchmark & Validation

Evaluated on an out-of-time test partition protected by a 14-day calendar embargo:

- **Model MAE:** 4.0177% (beats naive zero-return baseline of 4.0389% by +2.12 bps)
- **Directional Accuracy:** 66.50% on triggered trade signals
- **Test Set Size:** 476,539 instances

---

## Tech Stack

- **Data & ETL:** Python 3.10+, `ijson`, DuckDB, Pandas, NumPy, Apache Airflow
- **Machine Learning:** XGBoost, Scikit-Learn, Joblib
- **Backend API:** FastAPI, Uvicorn, Pydantic v2
- **Frontend Terminal:** Next.js 15 (App Router), React 19, Tailwind CSS, SWR, Lucide Icons
- **Testing & Quality:** PyTest, Black, GitHub Actions CI

---

## Project Structure

├── app/ # Next.js 15 terminal client ├── components/terminal/ # UI panels
(Spread book, forecast chart, telemetry) ├── dags/ # Airflow DAG for daily
pipeline execution ├── lib/ # API client, unit economics engine, types ├── src/
│ ├── analytics/ # Feature engineering, XGBoost training, backtesting │ ├──
api/ # FastAPI REST endpoints and fee logic │ └── etl/ # ijson streaming
extractor and DuckDB loader ├── test/ # PyTest suite for API and rate card math
├── run_pipeline.py # Unified CLI pipeline orchestrator └── requirements.txt #
Locked Python dependencies


---

## Getting Started

### 1. Installation

```bash
# Clone the repository
git clone https://github.com/mglafn/mtg-trading-terminal.git
cd mtg-trading-terminal

# Setup Python virtual environment
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate
pip install -r requirements.txt

# Install frontend dependencies
npm install

2. Run the Data & Training Pipeline

# Full end-to-end run (ETL, feature build, model training, and backtest)
python run_pipeline.py --backtest

# Fast run (re-build features & train without re-downloading raw files)
python run_pipeline.py --analytics-only --backtest

3. Start Backend & Terminal

Start the FastAPI microservice on port 8000:

python src/api/main.py

Start the Next.js terminal on port 3000:

=======
## Run locally

Use Python 3.12 or newer and Node.js 24. From the repository root:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
cd backend
python -m pip install --upgrade pip
pip install -e ".[dev]"

# Download the current feeds, incrementally build DuckDB, train, and score.
python run_pipeline.py

# Or rebuild from the current feeds without carrying forward old database history.
python run_pipeline.py --full-rebuild

# Rebuild features and refit/rescore using an already-populated database.
python run_pipeline.py --analytics-only
```

The default database is `data/mtg_prices.duckdb` at the repository root. Set
`TIAMAT_DB_PATH` to use another location. Start the API from `backend/`:

```bash
uvicorn tiamat.api:app --host 127.0.0.1 --port 8000
```

In another terminal, install the web dependencies and start the development server:

```bash
cd web
npm ci
>>>>>>> Stashed changes
npm run dev

<<<<<<< Updated upstream
API Reference

  - GET /health - Engine diagnostics and model status
  - GET /api/v1/arbitrage - Top multi-vendor price spreads filtered by minimum
    spread and finish
  - GET /api/v1/forecast/{uuid} - 7-day XGBoost price forecast, net payout, and
    condition risk haircut
  - GET /api/v1/card/history/{uuid} - Historical price observations with rolling
    SMA-7 and SMA-30
  - GET /api/v1/card/summary/{uuid} - High-level market statistics, variant
    counts, and vendor consensus
  - GET /api/v1/search - Autocomplete card name resolution across catalog
  - GET /api/v1/catalog - Core asset dictionary for client-side resolution

Testing

Run the test suite to validate API endpoints, piecewise rate card math,
dead-zone clamping, and risk haircuts:

pytest test/ -v

License

MIT License.

=======
For a production build, set `API_URL` to the backend origin at build time so Next.js
can proxy `/api/v1/*` and `/health`:

```bash
API_URL=http://127.0.0.1:8000 npm run build
API_URL=http://127.0.0.1:8000 npm run start
```

## API

- `GET /health` — database, snapshot, and model status.
- `GET /api/v1/signals` — scored watchlist; supports finish, minimum price, sort, and
  limit filters.
- `GET /api/v1/model` — holdout metrics, baselines, calibration, and fee summaries.
- `GET /api/v1/forecast/{uuid}` — one card's score, feature values, and staleness.
- `GET /api/v1/card/history/{uuid}` — recent price and SMA-7 history.
- `GET /api/v1/card/summary/{uuid}` — card metadata.
- `GET /api/v1/search?name=...` — search scored catalog cards.

## Checks

Run backend checks from `backend/`:

```bash
ruff format --check tiamat/ run_pipeline.py scripts/ tests/
ruff check tiamat/ run_pipeline.py scripts/ tests/
pytest tests/ -v
```

Run web checks from `web/`:

```bash
npx next typegen
npm run typecheck
npm run lint
npm run format:check
npm test
npm run build
```

## Limitations

- Inputs are historical vendor quotes, not live executable prices or an order book.
- Only cards priced at or above $1 are included in training and serving scores.
- The target is a forward return over a fixed 7–8 day window; liquidity, condition,
  inventory, shipping, taxes, and market impact are not modeled.
- Fee presets are illustrative. In particular, the marketplace estimate uses 13.25%
  plus $0.30 and excludes tax, shipping, and the per-item commission cap.
- Historical holdout results do not guarantee future performance. Probabilities can be
  uncertain, especially for rare high-score predictions and thinly traded cards.
>>>>>>> Stashed changes
