"""데모 검증: 합성 입력 재생성, 결정성, 비용 항등식, bid-ask bounce."""
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import bounce
import evaluate as ev
import make_sample
import run_demo

DAILY = ROOT / "data" / "daily_returns.csv"
INTRADAY = ROOT / "data" / "intraday_quotes.csv"


class DemoTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tables = run_demo.compute(DAILY, INTRADAY)
        cls.runs = run_demo.run_portfolios(run_demo.load_daily(DAILY))

    def test_sample_files_regenerate_identically(self):
        with TemporaryDirectory() as tmp:
            make_sample.write(Path(tmp))
            for name in ("daily_returns.csv", "intraday_quotes.csv"):
                self.assertEqual((Path(tmp) / name).read_bytes(), (ROOT / "data" / name).read_bytes(), name)

    def test_demo_is_deterministic(self):
        again = run_demo.compute(DAILY, INTRADAY)
        self.assertEqual(again, self.tables)

    def test_planted_lead_lag_is_found(self):
        perf = {p["method"]: p for p in self.tables["performance"]}
        self.assertGreater(perf["Sig"]["t_stat"], 3.0)
        self.assertGreater(perf["Sig"]["breakeven_bps"], 0.0)

    def test_net_return_is_zero_at_breakeven_cost(self):
        for m, r in self.runs.items():
            be = ev.breakeven_bps(r["ret"], r["tvr"])
            net = ev.net_return(r["ret"], r["tvr"], be)
            self.assertAlmostEqual(float(np.nanmean(net)), 0.0, places=12, msg=m)

    def test_cost_table_matches_direct_calculation(self):
        r = self.runs["Sig"]
        row = next(c for c in self.tables["costs"] if c["method"] == "Sig" and c["cost_bps"] == 10)
        direct = np.nanmean(r["ret"] - 10 / 1e4 * np.nan_to_num(r["tvr"])) * ev.ANN
        self.assertAlmostEqual(row["net_return_ann"], float(direct), places=12)

    def test_reversal_is_in_trade_prices_only(self):
        b = {x["price"]: x for x in self.tables["bounce"]}
        self.assertLess(b["trade"]["lag1_corr"], -0.10)
        self.assertLess(abs(b["midquote"]["lag1_corr"]), 0.06)
        self.assertGreater(b["trade"]["top10_reversal_gross_bp"], 1.0)
        self.assertLess(abs(b["midquote"]["top10_reversal_gross_bp"]), 1.0)

    def test_bounce_autocorrelation_matches_theory(self):
        # 중간값이 랜덤워크(분당 표준편차 s)이고 체결가가 ±h에서 무작위로 찍히면
        # step분 수익률의 1차 자기공분산은 -h², 분산은 step·s² + 2h² 이다.
        h, s, step = make_sample.HALF_SPREAD_BP, make_sample.MID_SD_BP, 5
        theory = -h * h / (step * s * s + 2 * h * h)
        b = {x["price"]: x for x in self.tables["bounce"]}
        self.assertAlmostEqual(b["trade"]["lag1_corr"], theory, delta=0.06)

    def test_pairs_do_not_cross_days(self):
        day = np.repeat([1, 2], 11)
        price = np.concatenate([np.linspace(100, 110, 11), np.linspace(200, 190, 11)])
        prev, nxt = bounce.bar_return_pairs(price, day, step=5)
        self.assertEqual(len(prev), 2)                      # 하루에 5분 수익률 2개 → 쌍 1개
        self.assertTrue((prev[:1] > 0).all() and (prev[1:] < 0).all())


if __name__ == "__main__":
    unittest.main()
