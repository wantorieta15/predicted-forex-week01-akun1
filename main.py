"""Entrypoint sandbox predicted-forex-week-01.

Menyalin PREDICTED.json dari direktori repo (/bot di sandbox grader) ke
/output/PREDICTED.json. Bot live berjalan di infrastruktur sendiri
(bot.py) melawan api.predicted.gg; sandbox tidak punya jaringan dan
tidak memakai secret lingkungan.
"""

from __future__ import annotations

import os
import shutil
import sys


def main() -> int:
    bot_dir = os.environ.get("MAKEFUN_BOT_DIR", "/bot")
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    os.makedirs(out_dir, exist_ok=True)
    src = os.path.join(bot_dir, "PREDICTED.json")
    dst = os.path.join(out_dir, "PREDICTED.json")
    try:
        with open(src, "rb") as fh:
            payload = fh.read()
    except OSError as exc:
        print(f"PREDICTED.json tidak terbaca dari {bot_dir}: {exc}", file=sys.stderr)
        return 1
    # Tulis langsung ke tujuan (tanpa file sementara) lalu chmod 644
    # supaya grader dengan uid lain bisa membacanya.
    with open(dst, "wb") as fh:
        fh.write(payload)
    os.chmod(dst, 0o644)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
