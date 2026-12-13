"""미래 참조 검증: t일 이후 수익률을 바꿔도 t일 비중은 그대로여야 한다."""
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import backtest as bt

METHODS = ["Sig", "SVLCN", "PC", "C1", "C2"]


def make_panel(seed=0, T=140, N=30):
    rng = np.random.default_rng(seed)
    f = rng.standard_normal(T + 1)
    ret = 0.01 * (rng.standard_normal((T, N)) + f[1:, None])
    ret[:, 10:] += 0.008 * f[:-1, None]              # 뒤쪽 종목은 하루 늦게 반응
    ret[rng.random((T, N)) < 0.01] = np.nan
    return ret.astype(np.float32)


def run(ret, t0, t1):
    active = {L: bt.full_window_mask(ret, L) for L in (20, 40)}
    keep = [(m, 40, 0.2) for m in METHODS]
    return bt.backtest(ret, active, t0, t1, METHODS, [20, 40], [0.1, 0.2], 3, 0.05, keep_weights=keep)


class LookaheadTests(unittest.TestCase):
    def test_weights_do_not_depend_on_future(self):
        ret = make_panel()
        cut = 100
        res_a, _, w_a = run(ret, 60, 120)
        shuffled = ret.copy()
        shuffled[cut:] = make_panel(seed=99)[cut:]
        res_b, _, w_b = run(shuffled, 60, 120)
        k = cut - 60                                  # cut일 비중까지는 cut-1일 자료만 쓴다
        for c in w_a:
            self.assertTrue(np.array_equal(w_a[c][:k + 1], w_b[c][:k + 1]), c)
            self.assertFalse(np.array_equal(w_a[c][k + 1:], w_b[c][k + 1:]), c)
        self.assertTrue(np.allclose(res_a["stock_ret"][:, :k], res_b["stock_ret"][:, :k], equal_nan=True))

    def test_weights_normalised_and_active_only(self):
        ret = make_panel(seed=1)
        res, n_act, w = run(ret, 60, 120)
        active = bt.full_window_mask(ret, 40)
        for c, arr in w.items():
            gross = np.abs(arr).sum(axis=1)
            self.assertTrue(np.all(np.isclose(gross, 1.0, atol=1e-5) | (gross == 0)), c)
            self.assertFalse((arr != 0)[~active[60:120]].any(), c)
        self.assertTrue((n_act[40] > 0).all())
        # 구간을 나눠 돌려도 결과가 같아야 한다 (병렬 실행의 전제)
        res1, _, _ = run(ret, 60, 90)
        res2, _, _ = run(ret, 90, 120)
        for f in bt.FIELDS:
            joined = np.concatenate([res1[f], res2[f]], axis=1)
            self.assertTrue(np.allclose(joined, res[f], equal_nan=True), f)


if __name__ == "__main__":
    unittest.main()
