# Tiamat Forecast

Tiamat is a research pipeline and dashboard for ranking Magic: The Gathering cards by
their estimated probability of a short-term price spike. It streams MTGJSON price and
card data into DuckDB, engineers a daily feature store, trains an XGBoost classifier,
and serves scored watchlist rows through a read-only FastAPI API and a Next.js UI.

The model estimates the probability that a card's return reaches **at least +12% over
the 7–8 day forward label window**. This is a ranking signal, not a price target,
guarantee, or recommendation to trade. See [the latest evaluation](docs/experiments.md)
for the holdout results, baselines, calibration, and illustrative fee impact.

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
- **Web:** `web/` is a Next.js dashboard with a 2-column watchlist/card-inspection workspace
  at `/` and a dedicated model evaluation page at `/model`.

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
npm run dev
```

For a production build, set `API_URL` to the backend origin at build time so Next.js
can proxy `/api/v1/*` and `/health`:

```bash
API_URL=http://127.0.0.1:8000 npm run build
API_URL=http://127.0.0.1:8000 npm run start
```

## API

- `GET /health` — database, snapshot, and model status.
- `GET /api/v1/signals` — top-100 scored watchlist ordered by spike probability; supports
  finish, minimum price, and limit filters.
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
