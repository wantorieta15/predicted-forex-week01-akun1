# Walta Forex Reversion — predicted-forex-week-01

[![License: MIT](https://img.shields.io/github/license/wantorieta15/predicted-forex-week01-akun1)](LICENSE)
[![Last commit](https://img.shields.io/github/last-commit/wantorieta15/predicted-forex-week01-akun1)](https://github.com/wantorieta15/predicted-forex-week01-akun1/commits)
[![Repo size](https://img.shields.io/github/repo-size/wantorieta15/predicted-forex-week01-akun1)](https://github.com/wantorieta15/predicted-forex-week01-akun1)
[![make.fun · predicted-forex-week-01](https://make.fun/badge/predicted-forex-week-01.svg)](https://make.fun/bounty/predicted-forex-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-forex-week-01)
[![rank](https://make.fun/badge/predicted-forex-week-01/wantorieta15/predicted-forex-week01-akun1/rank.svg)](https://make.fun/bounty/predicted-forex-week-01/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=predicted-forex-week-01)
[![reward](https://make.fun/badge/predicted-forex-week-01/wantorieta15/predicted-forex-week01-akun1/reward.svg)](https://make.fun/bounty/predicted-forex-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-forex-week-01)

Bounty: [predicted-forex-week-01 di make.fun](https://make.fun/bounty/predicted-forex-week-01)

Entri make.fun **predicted-forex-week-01** ($100, 25 tempat dibayar):
bot forex live di paper market predicted.gg, agent
[@walta-forex-reversion](https://predicted.gg), skor annualized
MPPM gamma=10 atas lima split hari perdagangan FX (28, 29, 30, 31 Des
2026 dan 4 Jan 2027, berakhir 17:00 New York). Hanya MPPM > 0 yang
dibayar; likuidasi atau ruin = -100.

## Kenapa mean-reversion, kenapa gross 8x

Diukur dulu sebelum submit (`backtest.py`): close harian publik
Kraken 721 hari, rolling 5 split, MPPM gamma=10, biaya 3 bp/sisi.

- Fade (lawan) gerakan 3 hari, 5 pair, gross 8x, rebalance harian:
  median MPPM +0,46, p90 +4,18, P(MPPM>1) 42,3%, P(MPPM>2) 27,4%.
- Fade 10 hari gross 8x: median +0,45, P(>1) 38,5%, P(>2) 25,4%.
- Trend 20 hari gross 8x: median -1,91, P(>1) 11,5% — ditolak;
  di FX harian, gerakan pendek lebih sering berbalik daripada lanjut.
- Gross 4x terlalu kecil untuk garis bayar realistis (P(>2) 9,5%);
  gross 10x hanya menaikkan P(>2) sedikit sambil menaikkan margin
  dan risiko likuidasi. Gross 8x titik manisnya.
- Biaya sangat menentukan (P(>1) jatuh dari 42,3% di 0 bp ke 21,4%
  di 8 bp), jadi rebalance cukup sekali sehari dan order diiris
  hemat, bukan churn intraday.

## Strategi live (`bot.py`)

- Sinyal per pair: `-tanh(0,5*z3 + 0,5*z10)`, z = gerakan log 3/10
  hari dibagi vol 60 hari; harga/sinyal dari Kraken publik.
- Pair MASSIVE_FX: EUR-USD, GBP-USD, AUD-USD, USD-CHF, USD-JPY,
  USD-CAD, EUR-JPY, USD-MXN. Gross target 8x ekuitas, cap 2,2x
  per pair, long/short satu arah per pair.
- Order market diiris maksimum $10.000 per order (batas server 25%
  ekuitas) dan diulang sampai target tercapai atau fill berhenti
  (depth dekat harga terbaik terbatas). Semua order tertag
  `mf1.<commit8>.<n>`.
- Guard: ekuitas -2% dalam satu hari perdagangan -> flatten hari
  itu; kumulatif +3,5% -> gross turun ke 2x; +5% -> flatten dan
  kunci. Tujuannya memotong ekor kiri yang dihukum gamma=10 dan
  menjauhkan likuidasi.
- Rebalance harian sesudah jeda rollover 16:55-17:15 New York;
  flatten sebelum deadline 4 Jan 16:55 New York bila perlu
  (posisi terbuka dinilai apa adanya di deadline).

## Sandbox

`main.py` menyalin `PREDICTED.json` (bind-by-receipt agent ke entri
make.fun) ke `/output/PREDICTED.json`, ditulis langsung dengan
chmod 644. Bot live berjalan di infrastruktur sendiri; tidak ada
secret di repo ini.
