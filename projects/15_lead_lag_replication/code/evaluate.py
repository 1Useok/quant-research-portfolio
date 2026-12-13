"""성과 통계와 거래비용."""
from __future__ import annotations

import numpy as np

ANN = 252
COST_GRID_BPS = (0, 1, 2, 5, 10, 15, 20, 30, 50)


def nw_tstat(r: np.ndarray, lags: int | None = None) -> float:
    """평균이 0이라는 가설의 Newey-West t값 (Bartlett 가중)."""
    r = np.asarray(r, dtype=float)
    r = r[np.isfinite(r)]
    n = len(r)
    if n < 10:
        return np.nan
    if lags is None:
        lags = int(np.floor(4 * (n / 100.0) ** (2.0 / 9.0)))
    e = r - r.mean()
    lrv = e @ e / n
    for k in range(1, lags + 1):
        lrv += 2.0 * (1.0 - k / (lags + 1.0)) * (e[k:] @ e[:-k]) / n
    return float(r.mean() / np.sqrt(lrv / n))


def max_drawdown(r: np.ndarray) -> float:
    r = np.nan_to_num(np.asarray(r, dtype=float))
    wealth = np.cumprod(1.0 + r)
    peak = np.maximum.accumulate(np.maximum(wealth, 1.0))
    return float((wealth / peak - 1.0).min())


def perf_stats(r) -> dict:
    r = np.asarray(r, dtype=float)
    r = r[np.isfinite(r)]
    n = len(r)
    mean, sd = r.mean(), r.std(ddof=1)
    return {
        "Mean Return": mean * ANN,
        "Volatility": sd * np.sqrt(ANN),
        "Sharpe": mean / sd * np.sqrt(ANN) if sd > 0 else np.nan,
        "t-stat": mean / sd * np.sqrt(n) if sd > 0 else np.nan,
        "t-stat (NW)": nw_tstat(r),
        "Max Drawdown": max_drawdown(r),
        "Days": n,
    }


def net_return(r, tvr, bps: float):
    """편도 회전율에 비례하는 비용 차감: r - c/10000 × TVR."""
    return np.asarray(r, dtype=float) - bps / 1e4 * np.nan_to_num(np.asarray(tvr, dtype=float))


def cost_table(r, tvr, grid=COST_GRID_BPS) -> list[dict]:
    """편도 비용(bp)별 순수익률과 Sharpe."""
    rows = []
    for c in grid:
        s = perf_stats(net_return(r, tvr, c))
        rows.append({"cost_bps": c, "net_return_ann": s["Mean Return"], "net_sharpe": s["Sharpe"]})
    return rows


def breakeven_bps(r, tvr) -> float:
    """순수익률이 0이 되는 편도 비용(bp)."""
    r, tvr = np.asarray(r, dtype=float), np.nan_to_num(np.asarray(tvr, dtype=float))
    ok = np.isfinite(r)
    return float(1e4 * r[ok].mean() / tvr[ok].mean()) if tvr[ok].mean() > 0 else np.nan
