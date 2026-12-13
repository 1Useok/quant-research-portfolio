"""python run_demo.py [--out DIR] : 합성 입력으로 선도·추종 포트폴리오와 bid-ask bounce 점검을 끝까지 돌린다."""
from __future__ import annotations

import argparse
import csv
from pathlib import Path

import numpy as np

import backtest as bt
import bounce
import evaluate as ev

ROOT = Path(__file__).resolve().parent
METHODS = ["Sig", "C2", "C1", "SVLCN", "PC"]
L, KAPPA, K, ALPHA = 60, 0.20, 5, 0.01


def load_daily(path: Path) -> np.ndarray:
    with path.open(encoding="utf-8", newline="") as f:
        rows = list(csv.reader(f))[1:]
    return np.array([[float(x) if x else np.nan for x in r[1:]] for r in rows], dtype=np.float64)


def load_intraday(path: Path):
    with path.open(encoding="utf-8", newline="") as f:
        rows = list(csv.reader(f))[1:]
    a = np.array(rows, dtype=np.float64)
    return a[:, 0].astype(int), a[:, 2], a[:, 3], a[:, 4]


def run_portfolios(ret: np.ndarray) -> dict:
    """방법별 헤지 수익률과 회전율. 시장 수익률은 패널의 동일가중 평균으로 둔다."""
    active = {L: bt.full_window_mask(ret, L)}
    res, _, _ = bt.backtest(ret, active, L + 1, len(ret), METHODS, [L], [KAPPA], K, ALPHA)
    mkt = np.nanmean(ret[L + 1:], axis=1)
    out = {}
    for i, (m, _, _) in enumerate(bt.config_list(METHODS, [L], [KAPPA])):
        hedged = bt.hedged_return(res["stock_ret"][i], res["net_expo"][i], mkt)
        out[m] = {"ret": hedged, "tvr": res["tvr"][i]}
    return out


def compute(daily_path: Path, intraday_path: Path) -> dict:
    runs = run_portfolios(load_daily(daily_path))
    perf, costs = [], []
    for m, r in runs.items():
        s = ev.perf_stats(r["ret"])
        perf.append({"method": m, "return_ann": s["Mean Return"], "vol_ann": s["Volatility"],
                     "sharpe": s["Sharpe"], "t_stat": s["t-stat"], "max_drawdown": s["Max Drawdown"],
                     "turnover_daily": float(np.nanmean(r["tvr"])),
                     "breakeven_bps": ev.breakeven_bps(r["ret"], r["tvr"]), "days": s["Days"]})
        for row in ev.cost_table(r["ret"], r["tvr"]):
            costs.append({"method": m, **row})
    day, trade, bid, ask = load_intraday(intraday_path)
    return {"performance": perf, "costs": costs, "bounce": bounce.compare(trade, bid, ask, day)}


def write_outputs(tables: dict, out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    for name, rows in tables.items():
        with (out / f"{name}.csv").open("w", encoding="utf-8", newline="") as f:
            w = csv.writer(f, lineterminator="\n")
            w.writerow(rows[0].keys())
            for r in rows:
                w.writerow([f"{v:.5f}" if isinstance(v, float) else v for v in r.values()])


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=ROOT / "outputs")
    args = ap.parse_args()
    tables = compute(ROOT / "data" / "daily_returns.csv", ROOT / "data" / "intraday_quotes.csv")
    write_outputs(tables, args.out)

    print("선도·추종 포트폴리오 (합성, 비용 전, 시장 헤지)")
    print(f"{'method':<7}{'return':>9}{'sharpe':>8}{'t':>7}{'turnover':>10}{'breakeven':>11}")
    for p in tables["performance"]:
        print(f"{p['method']:<7}{100 * p['return_ann']:>8.1f}%{p['sharpe']:>8.2f}{p['t_stat']:>7.1f}"
              f"{100 * p['turnover_daily']:>9.0f}%{p['breakeven_bps']:>9.1f}bp")
    print("\n5분 수익률의 1차 자기상관 (합성 호가)")
    for b in tables["bounce"]:
        print(f"{b['price']:<9} pairs {b['pairs']:>5}  corr {b['lag1_corr']:+.3f}  "
              f"반전 매매 총수익 {b['top10_reversal_gross_bp']:+.2f}bp")
    print(f"\nCSV: {args.out}")


if __name__ == "__main__":
    main()
