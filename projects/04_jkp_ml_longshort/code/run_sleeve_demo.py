"""Compare rebalancing structures on the same synthetic daily score."""
import argparse
from pathlib import Path

import pandas as pd

from sleeves import cycle_signals, make_market, month_end_signals, portfolio, stats

ROOT = Path(__file__).resolve().parent
WARMUP = 40  # sessions skipped in the summary so that every sleeve is already invested

STRUCTURES = [
    # label, sleeves ("M" = one book replaced at month end), names per sleeve, exit rank
    ("month-end, 30 names replaced at once", "M", 30, 30),
    ("daily, 30 names re-ranked every day", 1, 30, 30),
    ("20 sleeves x 12 names, full replacement", 20, 12, 12),
    ("20 sleeves x 12 names, exit rank 20", 20, 12, 20),
]


def run(cost_round_trip=0.005, seed=4117):
    open_, close, score = make_market(seed)
    rows, days = [], {}
    for label, sleeves, n, exit_rank in STRUCTURES:
        signals = month_end_signals(close.index) if sleeves == "M" else cycle_signals(len(close), sleeves)
        daily, _ = portfolio(open_, close, score, signals, n, exit_rank, cost_round_trip)
        x = daily.iloc[WARMUP:]
        s = stats(x["fixed"])
        rows.append({
            "structure": label,
            "names": round(x["names"].mean(), 1),
            "max_weight": round(x["max_weight"].mean(), 4),
            "turnover_one_way_per_year": round(x["traded"].sum() / 2 / s["years"], 2),
            "largest_day_traded": round(x["traded"].max(), 4),
            "cost_per_year": round(x["cost"].sum() / s["years"], 4),
            "fixed_minus_nav_bp_per_year": round((x["fixed"] - x["nav"]).mean() * len(x) / s["years"] * 1e4, 2),
            "nav_minus_eq_bp_per_year": round((x["nav"] - x["eq"]).mean() * len(x) / s["years"] * 1e4, 2),
            "capital_min": round(x["capital"].min(), 4),
            "capital_max": round(x["capital"].max(), 4),
        })
        days[label] = daily
    return pd.DataFrame(rows), days


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "outputs" / "sleeves")
    parser.add_argument("--cost", type=float, default=0.005, help="round-trip cost, e.g. 0.005 = 50bp")
    args = parser.parse_args()
    summary, days = run(args.cost)
    args.out.mkdir(parents=True, exist_ok=True)
    summary.to_csv(args.out / "structure_summary.csv", index=False, lineterminator="\n")
    days[STRUCTURES[-1][0]].round(8).to_csv(args.out / "sleeve_daily.csv", lineterminator="\n")
    print(summary.to_string(index=False))
    print(f"\nwritten to {args.out}")


if __name__ == "__main__":
    main()
