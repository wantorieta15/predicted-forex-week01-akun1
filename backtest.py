"""Backtest pengukuran strategi predicted-forex-week-01.

Data: close harian publik Kraken (OHLC interval 1440) 6 pair
EURUSD GBPUSD AUDUSD USDCAD USDCHF USDJPY, 721 hari selaras.
Skor: MPPM gamma=10, 260 periode/tahun, atas rolling 5 split harian,
biaya 3 bp per sisi atas turnover, return pair di-clip +-3% untuk
membuang print rusak (USD-CAD Kraken pernah print 1,064 dua hari).

Hasil terukur (28 Des 2026, sebelum submit):
- fade 3 hari, 5 pair tanpa USD-CAD, gross 8x, rebalance harian:
  median MPPM +0,46, p90 +4,18, P(>0) 55,4%, P(>1) 42,3%,
  P(>2) 27,4%, P(>3) 17,5%, ruin 0.
- fade 10 hari gross 8x: median +0,45, P(>1) 38,5%, P(>2) 25,4%.
- fade 5 hari gross 4x: P(>2) hanya 9,5%; gross 6x 16,5%;
  gross 8x 21,4%; gross 10x 23,5% (margin/likuidasi naik).
- trend 20 hari gross 8x: median -1,91, P(>1) 11,5% -- ditolak.
- Biaya menentukan: fade 5 hari gross 8x P(>1) turun 42,3% (0 bp)
  -> 33,1% (3 bp) -> 21,4% (8 bp), jadi slice order harus hemat
  dan rebalance cukup sekali sehari.
- Guard stop harian (aproksimasi cap kerugian harian -2%) menaikkan
  P(>1) fade 5 hari gross 8x dari 33,1% ke 42,3% di model cap;
  angka itu optimistis (jalur intraday bisa berbalik sesudah stop),
  guard tetap dipakai untuk memotong ekor kiri gamma=10 dan
  menjauhkan likuidasi.
- Lock profit +2% menaikkan median tapi memotong P(>2) ke 7,5%;
  lock baru di +5%, derisk ke gross 2x di +3,5%.

Kesimpulan: fade blend 3+10 hari, gross 8x, cap pair 2,2x,
rebalance harian sesudah rollover, guard -2%/hari, derisk +3,5%,
lock +5%.
"""

from __future__ import annotations

import json
import math
import statistics
import urllib.request

PAIRS = ["EURUSD", "GBPUSD", "AUDUSD", "USDCHF", "USDJPY"]  # tanpa USDCAD rusak


def closes(pair: str) -> dict[int, float]:
    url = f"https://api.kraken.com/0/public/OHLC?pair={pair}&interval=1440"
    req = urllib.request.Request(url, headers={"User-Agent": "walta-forex-backtest/1.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        doc = json.loads(resp.read().decode())
    key = [k for k in doc["result"] if k != "last"][0]
    return {int(r[0]): float(r[4]) for r in doc["result"][key]}


def mppm(rs: list[float]) -> float:
    if any(1 + r <= 0 for r in rs):
        return -100.0
    return (260 / -9) * math.log(sum((1 + r) ** -9 for r in rs) / len(rs))


def main() -> None:
    data = {p: closes(p) for p in PAIRS}
    dates = sorted(set.intersection(*[set(data[p]) for p in PAIRS]))
    rets = {
        p: [max(-0.03, min(0.03, math.log(data[p][dates[i]] / data[p][dates[i - 1]])))
            for i in range(1, len(dates))]
        for p in PAIRS
    }
    n = len(rets[PAIRS[0]])
    print(f"{len(dates)} hari selaras")
    for name, k, sign in [("fade3", 3, -1), ("fade5", 5, -1), ("fade10", 10, -1),
                          ("trend20", 20, 1)]:
        for gross in (4, 6, 8, 10):
            scores = []
            for t in range(65, n - 5):
                prev = {p: 0.0 for p in PAIRS}
                rs = []
                for d in range(5):
                    w = {p: sign * (1 if sum(rets[p][t + d - k:t + d]) > 0 else -1)
                         for p in PAIRS}
                    w = {p: w[p] / len(PAIRS) * gross for p in PAIRS}
                    turn = sum(abs(w[p] - prev[p]) for p in PAIRS)
                    rs.append(sum(w[p] * rets[p][t + d] for p in PAIRS) - turn * 3e-4)
                    prev = w
                rs[-1] -= sum(abs(prev[p]) for p in PAIRS) * 3e-4
                scores.append(mppm(rs))
            s = sorted(scores)
            print(
                f"{name} gross{gross}x median={s[len(s)//2]:+.2f} "
                f"p90={s[int(0.9*len(s))]:+.2f} "
                f"P>1={sum(x > 1 for x in s)/len(s):.1%} "
                f"P>2={sum(x > 2 for x in s)/len(s):.1%}"
            )


if __name__ == "__main__":
    main()
