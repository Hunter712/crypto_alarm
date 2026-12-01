# Crypto Alarm

A lightweight cryptocurrency price tracker that monitors trading pairs on Binance and sends Telegram alerts when prices move by a configured percentage threshold.

## Features

- **Per-coin thresholds:** Configure an individual percentage threshold (`COINS` in `main.py`) for each trading pair.
- **Gradual & sharp move detection:** Baseline prices in `data/state.json` are only updated when a threshold is reached, so slow, steady price drifts are caught just as reliably as sudden spikes.
- **Full-market alert context:** When any coin crosses its threshold, the Telegram alert lists all tracked pairs—highlighting triggered coins in bold with `📈`/`📉` and `old → new` prices while keeping unchanged pairs in the standard format.
- **Crash-safe persistence:** State is written atomically via a temporary file (`state.tmp` → `state.json`), and baseline prices are not updated if Telegram delivery fails.
- **Resilient networking:** Reuses a `requests.Session` with automatic retries (`429`, `5xx`) and `10s` request timeouts.

## Project Structure

```text
.
├── main.py              # Tracker loop, Binance polling, and Telegram notifications
├── requirements.txt     # Python dependencies
├── Dockerfile           # Container image definition
├── docker-compose.yml   # Docker Compose service configuration
├── .dockerignore        # Files excluded from Docker build context
├── .env                 # Local secrets (not committed to Git)
└── data/
    └── state.json       # Persisted baseline prices
```

## Configuration

Create a `.env` file in the project root with your Telegram bot token and target chat ID:

```env
TG_TOKEN=your_telegram_bot_token
TG_CHAT_ID=your_telegram_chat_id
```

To customize the polling interval or tracked pairs, edit `INTERVAL` (default: `60` seconds) and `COINS` in `main.py`.

## Running with Docker (Recommended)

```bash
# Build and start in the background
docker compose up -d --build

# View logs
docker compose logs -f

# Stop and remove container
docker compose down
```

The `docker-compose.yml` mounts `./data:/app/data` to persist `state.json` across restarts and sets `restart: unless-stopped` for automatic recovery after reboots or power outages.

## Running Locally

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python main.py
```

## How It Works

1. **Startup:** Loads baseline prices from `data/state.json` (filtered to pairs currently in `COINS`), or fetches initial prices from Binance if no valid state exists, then sends a startup summary to Telegram.
2. **Polling:** Every `INTERVAL` seconds, fetches current prices for all `COINS` in a single Binance API request.
3. **Alerting:** Calculates the percentage change from each coin's baseline price. If one or more coins reach `abs(diff) >= threshold`, sends a Telegram `Market Alert` with the full coin list and updates `data/state.json` only after the message is delivered.
