import json
import os
import time
from pathlib import Path

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

ENV_FILE = Path(__file__).with_name(".env")
STATE_FILE = Path(__file__).with_name("data") / "state.json"


def load_env(path: Path = ENV_FILE) -> None:
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip("'\""))


load_env()

# --- CONFIGURATION ---
TOKEN = os.environ.get("TG_TOKEN", "")
CHAT_ID = os.environ.get("TG_CHAT_ID", "")
if not TOKEN or not CHAT_ID:
    raise RuntimeError("TG_TOKEN and TG_CHAT_ID must be set in environment or .env")

INTERVAL = 60  # Check every 60 seconds

# Dictionary mapping trading pairs to their individual alert thresholds (%)
COINS: dict[str, float] = {
    "BTCUSDT": 5.0,
    "ETHUSDT": 5.0,
    "GRAMUSDT": 5.0,
    "NEARUSDT": 5.0,
    "ATOMUSDT": 5.0,
    "POLUSDT": 5.0,
    "AVAXUSDT": 5.0,
    "GRTUSDT": 5.0,
    "ARBUSDT": 5.0,
    "OPUSDT": 5.0,
}

BINANCE_URL = "https://api.binance.com/api/v3/ticker/price"
TG_URL = f"https://api.telegram.org/bot{TOKEN}/sendMessage"
PARAMS = {"symbols": json.dumps(list(COINS), separators=(",", ":"))}

session = requests.Session()
session.mount(
    "https://",
    HTTPAdapter(max_retries=Retry(total=3, backoff_factor=1, status_forcelist=[429, 500, 502, 503, 504], allowed_methods=["GET", "POST"])),
)


def format_price(price: float) -> str:
    return f"${price:,.2f}" if price >= 1 else f"${price:.6g}"


def _request(method: str, url: str, label: str, **kwargs) -> requests.Response | None:
    try:
        r = session.request(method, url, timeout=10, **kwargs)
        r.raise_for_status()
        return r
    except requests.HTTPError as e:
        detail = e.response.text if e.response is not None else ""
        print(f"[{label} HTTP Error] {e} {detail}".strip())
    except requests.RequestException as e:
        print(f"[{label} Error] {e}")
    return None


def fetch_prices() -> dict[str, float]:
    r = _request("GET", BINANCE_URL, "Binance", params=PARAMS)
    if not r:
        return {}
    try:
        return {item["symbol"]: float(item["price"]) for item in r.json()}
    except (ValueError, KeyError, TypeError) as e:
        print(f"[Binance Parse Error] {e}")
        return {}


def notify(text: str) -> bool:
    return _request("POST", TG_URL, "Telegram", json={"chat_id": CHAT_ID, "text": text, "parse_mode": "HTML"}) is not None


def save_base(base: dict[str, float]) -> None:
    # Write to a temp file first, then atomically replace state.json to prevent corruption on power loss
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(base, indent=2), encoding="utf-8")
    tmp.replace(STATE_FILE)


def load_base() -> tuple[dict[str, float], bool]:
    if STATE_FILE.exists():
        try:
            raw = json.loads(STATE_FILE.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                restored = {sym: float(price) for sym, price in raw.items() if sym in COINS}
                if restored:
                    return restored, True
        except (json.JSONDecodeError, OSError, ValueError, TypeError):
            pass

    while not (prices := fetch_prices()):
        time.sleep(5)
    save_base(prices)
    return prices, False


def main() -> None:
    base, is_restored = load_base()
    status = "restored from state.json" if is_restored else "initialized from Binance"
    notify(
        f"🤖 <b>Tracker started ({status})</b>\n"
        + "\n".join(f"• {s}: {format_price(p)} (±{COINS[s]}%)" for s, p in base.items())
    )

    while True:
        time.sleep(INTERVAL)
        prices = fetch_prices()
        if not prices:
            continue

        triggered = False
        updates: dict[str, float] = {}
        lines: list[str] = []

        for sym, threshold in COINS.items():
            price = prices.get(sym)
            old = base.get(sym)

            if price is None:
                if old:
                    lines.append(f"• {sym}: {format_price(old)} (±{threshold}%)")
                continue

            if not old:
                updates[sym] = price
                lines.append(f"• {sym}: {format_price(price)} (±{threshold}%)")
                continue

            diff = (price - old) / old * 100
            if abs(diff) >= threshold:
                icon = "📈" if diff > 0 else "📉"
                lines.append(f"{icon} <b>{sym}</b>: <b>{diff:+.2f}%</b> ({format_price(old)} → {format_price(price)})")
                updates[sym] = price
                triggered = True
            else:
                lines.append(f"• {sym}: {format_price(old)} (±{threshold}%)")

        if triggered and not notify("🚨 <b>Market Alert</b>\n\n" + "\n".join(lines)):
            continue

        if updates:
            base.update(updates)
            save_base(base)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nTracker stopped.")
