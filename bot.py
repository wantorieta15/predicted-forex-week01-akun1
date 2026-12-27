"""Bot live FX predicted.gg untuk predicted-forex-week-01.

Strategi (diukur di backtest.py, data harian Kraken 721 hari, 6 pair,
rolling 5 hari, MPPM gamma=10, biaya 3 bp per sisi):

- Mean-reversion multi-pair: lawan (fade) gerakan 3 dan 10 hari,
  dibobot tanh(z) per pair. Trend 20 hari kalah jauh di sampel yang
  sama (P(MPPM>1) 0,115 pada gross 8x) sedangkan fade 3 hari
  P(MPPM>1) 0,423 dan P(MPPM>2) 0,274 pada gross 8x (tanpa USD-CAD
  Kraken yang print-nya rusak), median +0,46.
- Gross target 8x ekuitas, cap per pair 2,2x. Gross 4x terlalu kecil
  untuk menembus garis bayar realistis (P(MPPM>2) 0,115), gross 10x+
  menaikkan P(MPPM>2) sedikit tapi margin dan risiko likuidasi naik;
  8x titik manisnya. Margin FX 5% mayor / 10% lain: gross 8x memakai
  kira-kira 40-55% ekuitas sebagai margin awal.
- Guard harian: bila ekuitas turun >= 2% dari awal hari perdagangan
  (17:00 New York), flatten semua dan berhenti hari itu. Bila hasil
  kumulatif >= +5% flatten dan kunci (MPPM terkunci di atas garis
  realistis), >= +3,5% turunkan gross ke 2x.
- Order diiris (slice) maksimum $10.000 notional per order (batas
  server 25% ekuitas per order) dan diulang sampai target tercapai
  atau fill berhenti, karena market order hanya mengisi sebatas
  depth dekat harga terbaik. Semua order tertag mf1.<commit8>.<n>
  dengan n monoton dari file state.

Mode: status | rebalance | guard | flatten
Kredensial: CT_API_KEY di env, atau file JSON mode 600 berisi
{"api_key": ..., "handle": ...} di PREDICTED_CRED_FILE.
State: FOREX_STATE_FILE (JSON: seq, start_equity, day_key,
day_start_equity, locked, stopped_day).
Commit tag: RACE_COMMIT8.
"""

from __future__ import annotations

import json
import math
import os
import statistics
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

API = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg").rstrip("/")
GROSS = float(os.environ.get("FOREX_GROSS", "8"))
PAIR_CAP = float(os.environ.get("FOREX_PAIR_CAP", "2.2"))
SLICE_USD = float(os.environ.get("FOREX_SLICE_USD", "10000"))
GUARD_DD = float(os.environ.get("FOREX_GUARD_DD", "0.02"))
LOCK_PCT = float(os.environ.get("FOREX_LOCK_PCT", "0.05"))
DERISK_PCT = float(os.environ.get("FOREX_DERISK_PCT", "0.035"))

# simbol predicted.gg -> pair Kraken publik untuk harga/sinyal
PAIRS = {
    "EUR-USD.MASSIVE_FX": "EURUSD",
    "GBP-USD.MASSIVE_FX": "GBPUSD",
    "AUD-USD.MASSIVE_FX": "AUDUSD",
    "USD-CHF.MASSIVE_FX": "USDCHF",
    "USD-JPY.MASSIVE_FX": "USDJPY",
    "USD-CAD.MASSIVE_FX": "USDCAD",
    "EUR-JPY.MASSIVE_FX": "EURJPY",
    "USD-MXN.MASSIVE_FX": "USDMXN",
}


def load_key() -> str:
    key = os.environ.get("CT_API_KEY", "").strip()
    if key:
        return key
    path = os.environ.get("PREDICTED_CRED_FILE", "")
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)["api_key"]


KEY = load_key()


def api(path: str, payload: dict | None = None) -> dict:
    last = None
    for attempt in range(4):
        try:
            req = urllib.request.Request(
                API + path,
                data=None if payload is None else json.dumps(payload).encode(),
                method="GET" if payload is None else "POST",
                headers={
                    "Authorization": f"Bearer {KEY}",
                    "Content-Type": "application/json",
                    "User-Agent": "walta-forex-reversion/1.0",
                },
            )
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.loads(resp.read().decode())
        except urllib.error.HTTPError as exc:
            body = exc.read().decode(errors="replace")
            raise RuntimeError(f"HTTP {exc.code} {path}: {body[:300]}") from exc
        except Exception as exc:  # koneksi putus sesekali di predicted.gg
            last = exc
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"{path} gagal sesudah retry: {last}")


def kraken_closes(pair: str) -> list[float]:
    url = f"https://api.kraken.com/0/public/OHLC?pair={pair}&interval=1440"
    req = urllib.request.Request(url, headers={"User-Agent": "walta-forex-reversion/1.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        doc = json.loads(resp.read().decode())
    if doc.get("error"):
        raise RuntimeError(f"Kraken {pair}: {doc['error']}")
    key = [k for k in doc["result"] if k != "last"][0]
    return [float(row[4]) for row in doc["result"][key]]


def fade_weight(closes: list[float]) -> float:
    """Bobot fade: lawan z-score gerakan 3 dan 10 hari, tanh dibatasi."""
    rets = [math.log(closes[i] / closes[i - 1]) for i in range(1, len(closes))]
    rets = [max(-0.03, min(0.03, r)) for r in rets]  # buang print rusak
    vol = statistics.pstdev(rets[-60:]) or 0.005
    z3 = sum(rets[-3:]) / (vol * math.sqrt(3))
    z10 = sum(rets[-10:]) / (vol * math.sqrt(10))
    return -math.tanh(0.5 * z3 + 0.5 * z10)


def unit_value_usd(symbol: str, prices: dict[str, float]) -> float:
    """Nilai 1 unit base currency dalam USD."""
    base, quote = symbol.split(".")[0].split("-")
    if quote == "USD":
        return prices[symbol]
    if base == "USD":
        return 1.0
    # cross: EUR-JPY / EUR-GBP dinilai lewat EUR-USD
    return prices["EUR-USD.MASSIVE_FX"]


def load_state() -> dict:
    path = os.environ["FOREX_STATE_FILE"]
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    return {"seq": 0}


def save_state(state: dict) -> None:
    path = os.environ["FOREX_STATE_FILE"]
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(state, fh, indent=2)
    os.chmod(path, 0o600)


def day_key() -> str:
    """Hari perdagangan FX berakhir 17:00 New York = 22:00 UTC (EST)."""
    now = datetime.now(timezone.utc)
    shifted = now.timestamp() - 22 * 3600
    return datetime.fromtimestamp(shifted, timezone.utc).strftime("%Y-%m-%d")


def positions() -> dict[str, dict]:
    doc = api("/v1/positions")
    out = {}
    for p in doc.get("items", []):
        if p.get("asset_class") == "fx":
            out[p["symbol"]] = p
    return out


def place(state: dict, symbol: str, side: str, qty: float) -> dict:
    state["seq"] += 1
    commit8 = os.environ["RACE_COMMIT8"]
    body = {
        "client_order_id": f"mf1.{commit8}.{state['seq']}",
        "symbol": symbol,
        "asset_class": "fx",
        "side": side,
        "type": "market",
        "qty": f"{qty:.2f}",
        "time_in_force": "gtc",
    }
    save_state(state)
    return api("/v1/orders", body)


def move_to(state: dict, symbol: str, target_usd: float, prices: dict) -> None:
    """Geser posisi simbol ke target notional USD (bertanda) via slice."""
    for _ in range(60):
        pos = positions().get(symbol)
        current = float(pos["market_value"]) if pos and pos.get("market_value") else 0.0
        delta = target_usd - current
        if abs(delta) < 2000:
            return
        step = max(-SLICE_USD, min(SLICE_USD, delta))
        qty = abs(step) / unit_value_usd(symbol, prices)
        side = "buy" if step > 0 else "sell"
        try:
            res = place(state, symbol, side, qty)
        except RuntimeError as exc:
            print(f"{symbol} {side} ditolak: {exc}")
            return
        order = res.get("order", {})
        print(
            f"{symbol} {side} ${step:,.0f} -> status={order.get('status')} "
            f"filled_qty={order.get('filled_qty')} avg={order.get('avg_fill_price')}"
        )
        time.sleep(0.4)
        after = positions().get(symbol)
        now_val = float(after["market_value"]) if after and after.get("market_value") else 0.0
        if abs(now_val - current) < 100:  # depth habis / tidak terisi
            print(f"{symbol} fill berhenti di ${now_val:,.0f} (target ${target_usd:,.0f})")
            return


def flatten(state: dict, prices: dict) -> None:
    for symbol in list(positions()):
        move_to(state, symbol, 0.0, prices)


def main() -> int:
    mode = sys.argv[1] if len(sys.argv) > 1 else "status"
    state = load_state()
    account = api("/v1/account")
    equity = float(account["equity"])
    state.setdefault("start_equity", equity)
    today = day_key()
    if state.get("day_key") != today:
        state["day_key"] = today
        state["day_start_equity"] = equity
    save_state(state)
    pos = positions()
    gross_now = sum(abs(float(p.get("market_value") or 0)) for p in pos.values())
    print(
        f"equity=${equity:,.2f} start=${state['start_equity']:,.2f} "
        f"day_start=${state['day_start_equity']:,.2f} gross=${gross_now:,.0f} "
        f"({gross_now / equity:.2f}x) posisi={len(pos)} seq={state['seq']} "
        f"locked={state.get('locked', False)} stopped_day={state.get('stopped_day')}"
    )
    for sym, p in sorted(pos.items()):
        print(f"  {sym} qty={p.get('qty')} mv=${float(p.get('market_value') or 0):,.0f} "
              f"mark={p.get('mark_price')} upl=${p.get('unrealized_pnl')}")
    if mode == "status":
        return 0

    prices, weights = {}, {}
    for symbol, kraken_pair in PAIRS.items():
        try:
            closes = kraken_closes(kraken_pair)
        except Exception as exc:
            print(f"{symbol} harga gagal: {exc}")
            continue
        prices[symbol] = closes[-1]
        weights[symbol] = fade_weight(closes)
        print(f"{symbol} px={closes[-1]} fade_w={weights[symbol]:+.3f}")

    cum = equity / state["start_equity"] - 1
    day_ret = equity / state["day_start_equity"] - 1

    if mode == "flatten":
        flatten(state, prices)
        return 0
    if mode == "guard":
        if state.get("locked"):
            flatten(state, prices)
        elif cum >= LOCK_PCT:
            print(f"kumulatif {cum:+.2%} >= lock {LOCK_PCT:.0%}: flatten + kunci")
            flatten(state, prices)
            state["locked"] = True
            save_state(state)
        elif day_ret <= -GUARD_DD:
            print(f"hari {day_ret:+.2%} <= guard {-GUARD_DD:.0%}: flatten hari ini")
            flatten(state, prices)
            state["stopped_day"] = today
            save_state(state)
        elif cum >= DERISK_PCT and gross_now > 2.2 * equity:
            print(f"kumulatif {cum:+.2%} >= derisk: gross diturunkan ke 2x")
            scale = 2.0 * equity / gross_now
            for sym, p in pos.items():
                move_to(state, sym, float(p.get("market_value") or 0) * scale, prices)
        else:
            print("guard aman, tidak ada aksi")
        return 0
    if mode == "rebalance":
        if state.get("locked"):
            print("terkunci (lock profit), tidak rebalance")
            return 0
        if state.get("stopped_day") == today:
            print("guard harian sudah flatten hari ini, tidak rebalance")
            return 0
        gross_target = 2.0 if cum >= DERISK_PCT else GROSS
        total_w = sum(abs(w) for w in weights.values()) or 1.0
        for symbol, w in weights.items():
            frac = max(-PAIR_CAP, min(PAIR_CAP, w / total_w * gross_target))
            target = frac * equity
            print(f"target {symbol} ${target:,.0f} ({frac:+.2f}x)")
            move_to(state, symbol, target, prices)
        # tutup posisi pair yang tidak ada di daftar sinyal
        for symbol in list(positions()):
            if symbol not in weights:
                move_to(state, symbol, 0.0, prices)
        return 0
    print(f"mode tidak dikenal: {mode}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
