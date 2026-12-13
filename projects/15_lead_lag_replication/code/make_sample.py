"""python make_sample.py : 합성 입력 두 개를 data/에 쓴다 (시드 고정, 다시 만들어도 바이트 단위로 같다).

daily_returns.csv   종목 40개 × 400거래일의 일간 수익률. 공통 요인 하나가 있고,
                    선도주 12개는 그날, 추종주 20개는 그날과 다음 날에 걸쳐 반응한다. 나머지 8개는 잡음이다.
intraday_quotes.csv 한 종목의 1분 체결가와 최우선 호가 20일치. 중간값은 랜덤워크이고
                    체결가는 매 분 매수호가나 매도호가 중 한쪽에서 무작위로 찍힌다.

실제 종목, 가격, 호가는 들어 있지 않다.
"""
from __future__ import annotations

import csv
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"

T, N_LEAD, N_FOLLOW, N_NOISE = 400, 12, 20, 8
DAYS, MINUTES = 20, 381                     # 09:00 ~ 15:20
HALF_SPREAD_BP, MID_SD_BP = 4.0, 3.0


def daily_panel(seed: int = 7) -> np.ndarray:
    rng = np.random.default_rng(seed)
    n = N_LEAD + N_FOLLOW + N_NOISE
    f = rng.standard_normal(T + 1)
    ret = rng.standard_normal((T, n))
    ret[:, :N_LEAD] += f[1:, None]
    ret[:, N_LEAD:N_LEAD + N_FOLLOW] += 0.6 * f[1:, None] + 0.5 * f[:-1, None]
    ret *= 0.01
    ret[rng.random((T, n)) < 0.003] = np.nan          # 거래정지일
    return np.round(ret, 6)


def intraday_quotes(seed: int = 11):
    rng = np.random.default_rng(seed)
    rows = []
    level = np.log(50_000.0)
    for d in range(1, DAYS + 1):
        mid = np.exp(level + np.cumsum(MID_SD_BP / 1e4 * rng.standard_normal(MINUTES)))
        level = float(np.log(mid[-1]))
        bid = mid * (1.0 - HALF_SPREAD_BP / 1e4)
        ask = mid * (1.0 + HALF_SPREAD_BP / 1e4)
        trade = np.where(rng.random(MINUTES) < 0.5, bid, ask)
        for m in range(MINUTES):
            rows.append((d, m, f"{trade[m]:.2f}", f"{bid[m]:.2f}", f"{ask[m]:.2f}"))
    return rows


def write(out: Path = DATA) -> None:
    out.mkdir(parents=True, exist_ok=True)
    ret = daily_panel()
    with (out / "daily_returns.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["day"] + [f"S{j + 1:02d}" for j in range(ret.shape[1])])
        for t in range(ret.shape[0]):
            w.writerow([t + 1] + ["" if not np.isfinite(x) else f"{x:.6f}" for x in ret[t]])
    with (out / "intraday_quotes.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["day", "minute", "trade", "bid", "ask"])
        w.writerows(intraday_quotes())


if __name__ == "__main__":
    write()
    print(f"wrote {DATA / 'daily_returns.csv'} and {DATA / 'intraday_quotes.csv'}")
