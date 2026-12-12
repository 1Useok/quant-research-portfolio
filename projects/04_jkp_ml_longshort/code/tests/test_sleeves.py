import unittest

import numpy as np
import pandas as pd

from run_sleeve_demo import run
from sleeves import combine, cycle_signals, make_market, month_end_signals, pick, portfolio, run_sleeve, stats


def frame(rows, cols=("A", "B", "C")):
    return pd.DataFrame(rows, index=pd.bdate_range("2024-01-01", periods=len(rows)), columns=list(cols), dtype=float)


class SleeveTests(unittest.TestCase):
    def test_one_sleeve_signals_per_day_and_each_returns_after_the_cycle(self):
        signals = cycle_signals(days=23, sleeves=5)
        self.assertEqual(signals[0], [0, 5, 10, 15, 20])
        self.assertEqual(signals[4], [4, 9, 14, 19])
        every = sorted(p for s in signals for p in s)
        self.assertEqual(every, list(range(22)))            # the last session has no next open to trade at
        index = pd.bdate_range("2024-01-29", periods=5)     # Jan 29, 30, 31, Feb 1, 2
        self.assertEqual(month_end_signals(index), [[2]])

    def test_a_held_name_stays_inside_the_exit_rank_and_leaves_outside_it(self):
        score = frame([[9, 8, 1, 0], [7, 9, 8, 0], [1, 9, 8, 7]], cols="ABCD")
        # day 0: A, B.  day 1: A is 3rd -> kept with exit rank 3, B stays.  day 2: A is 4th -> out, C comes in.
        self.assertEqual(pick(score, [0, 1, 2], n=2, exit_rank=3), {0: ("A", "B"), 1: ("A", "B"), 2: ("B", "C")})
        # with no buffer the sleeve simply follows the top two
        self.assertEqual(pick(score, [0, 1, 2], n=2, exit_rank=2), {0: ("A", "B"), 1: ("B", "C"), 2: ("B", "C")})

    def test_trade_day_return_splits_at_the_open(self):
        open_ = frame([[100, 100, 100], [110, 100, 100], [100, 105, 200], [100, 100, 100]])
        close = frame([[100, 100, 100], [121, 100, 100], [100, 110, 220], [100, 100, 100]])
        daily, book = run_sleeve(open_, close, {0: ("A", "B"), 1: ("B", "C")}, cost_one_way=0.01)
        # day 1: enter A and B at the open with 0.5 each; cost 1% of 1.0 traded
        #        A 0.495 * 121/110 = 0.5445, B 0.495 -> 1.0395
        self.assertAlmostEqual(daily.ret.iloc[1], 0.0395)
        self.assertAlmostEqual(daily.cost.iloc[1], 0.01)
        self.assertAlmostEqual(daily.traded.iloc[1], 1.0)
        # day 2: carried to the open, A 0.5445 * 100/121 = 0.45, B 0.495 * 105/100 = 0.51975 -> 0.96975
        #        targets B, C = 0.484875 each: sell A 0.45, sell B 0.034875, buy C 0.484875 -> traded 0.96975
        #        after cost 0.96975 * 0.99, then open -> close: half * 110/105 + half * 220/200
        total = 0.45 + 0.51975
        after = total * 0.99 * (0.5 * 110 / 105 + 0.5 * 220 / 200)
        self.assertAlmostEqual(daily.traded.iloc[2], total / 1.0395)
        self.assertAlmostEqual(daily.ret.iloc[2], after / 1.0395 - 1)
        self.assertAlmostEqual(book.A.iloc[2], 0.0)
        self.assertAlmostEqual(book.iloc[2].sum(), 1.0)
        self.assertEqual(daily.ret.iloc[0], 0.0)            # nothing held before the first open

    def test_fixed_amount_brings_a_sleeve_back_to_one_on_its_signal_day(self):
        index = pd.bdate_range("2024-01-01", periods=4)
        a = pd.DataFrame({"ret": [0.10, 0.10, -0.50, 0.20], "cost": 0.0, "traded": 0.0}, index=index)
        b = pd.DataFrame({"ret": [0.00, 0.00, 0.10, 0.10], "cost": 0.0, "traded": 0.0}, index=index)
        d = combine([a, b], signals=[[1], [3]])
        # day 0: both at 1.  A grows to 1.1, then to 1.21 on day 1 and is reset to 1 at that close (0.21 taken out)
        self.assertAlmostEqual(d.fixed.iloc[1], (1.1 * 0.10) / 2)
        self.assertAlmostEqual(d.flow.iloc[1], -0.21 / 2)
        # day 2: A is back at 1, so its loss is 0.50 and not 0.605
        self.assertAlmostEqual(d.fixed.iloc[2], (-0.50 + 0.10) / 2)
        self.assertAlmostEqual(d.capital.iloc[2], 1.0)
        # day 3: A 0.5, B 1.1 -> the three ways of adding sleeves up differ
        self.assertAlmostEqual(d.fixed.iloc[3], (0.5 * 0.20 + 1.1 * 0.10) / 2)
        self.assertAlmostEqual(d.nav.iloc[3], (0.5 * 0.20 + 1.1 * 0.10) / 1.6)
        self.assertAlmostEqual(d["eq"].iloc[3], 0.15)
        self.assertAlmostEqual(d.flow.iloc[3], (1 - 1.1 * 1.1) / 2)

    def test_the_three_combinations_agree_when_sleeve_amounts_are_equal(self):
        index = pd.bdate_range("2024-01-01", periods=3)
        mk = lambda r: pd.DataFrame({"ret": r, "cost": 0.0, "traded": 0.0}, index=index)
        d = combine([mk([0.02, 0.03, -0.01]), mk([0.02, -0.04, 0.05])], signals=[[1], [1]])
        # same return on day 0 and a common reset on day 1: amounts are equal at the start of every day
        for t in range(3):
            self.assertAlmostEqual(d.nav.iloc[t], d["eq"].iloc[t])
        self.assertAlmostEqual(d.fixed.iloc[1], d.nav.iloc[1] * 1.02)     # fixed = nav x capital in use
        self.assertAlmostEqual(d.fixed.iloc[2], d.nav.iloc[2])

    def test_holdings_do_not_depend_on_later_scores_or_prices(self):
        open_, close, score = make_market(days=120, names=40)
        signals = cycle_signals(len(close), 5)
        base, weights = portfolio(open_, close, score, signals, n=4, exit_rank=8)
        cut = 80
        open2, close2, score2 = open_.copy(), close.copy(), score.copy()
        score2.iloc[cut:] = score2.iloc[cut:].to_numpy()[:, ::-1]
        close2.iloc[cut + 1:] *= 1.5
        open2.iloc[cut + 1:] *= 1.5
        again, weights2 = portfolio(open2, close2, score2, signals, n=4, exit_rank=8)
        # the score of day `cut` is first traded at the open of cut + 1
        pd.testing.assert_frame_equal(base.iloc[:cut + 1], again.iloc[:cut + 1])
        pd.testing.assert_frame_equal(weights.iloc[:cut + 1], weights2.iloc[:cut + 1])
        self.assertFalse(np.allclose(weights.iloc[cut + 1:], weights2.iloc[cut + 1:]))

    def test_structures_differ_in_trading_not_in_the_signal(self):
        summary, days = run()
        row = summary.set_index("structure")
        month, daily, full, buffer = row.index
        # sleeves spread the month-end trade over the cycle and the exit rank removes boundary swaps
        self.assertLess(row.largest_day_traded[buffer], row.largest_day_traded[month] / 5)
        self.assertLess(row.turnover_one_way_per_year[buffer], row.turnover_one_way_per_year[full])
        self.assertLess(row.turnover_one_way_per_year[full], row.turnover_one_way_per_year[daily])
        self.assertLess(row.cost_per_year[buffer], row.cost_per_year[daily])
        # cost charged = one-way rate x amount traded, for every structure
        for label, d in days.items():
            np.testing.assert_allclose(d.cost, d.traded * 0.0025, atol=1e-12)
        self.assertGreater(stats(days[buffer].fixed.iloc[40:])["vol"], 0)


if __name__ == "__main__":
    unittest.main()
