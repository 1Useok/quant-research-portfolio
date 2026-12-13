"""점수·신호 계산 검증: 합성 요인 모형과 반복문 구현 대조."""
import sys
import unittest
from pathlib import Path

import numpy as np
from scipy import stats
from statsmodels.stats.multitest import multipletests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import scores
import signals


def factor_model(n, beta_lag, rng, noise=0.5):
    """논문 식 (11): X = f + e, Y = f + beta_lag * f_{t-1} + e."""
    f = rng.standard_normal(n + 1)
    x = f[1:] + noise * rng.standard_normal(n)
    y = f[1:] + beta_lag * f[:-1] + noise * rng.standard_normal(n)
    return np.column_stack([x, y])


class ScoreTests(unittest.TestCase):
    def test_sig_identifies_direction_and_sign(self):
        rng = np.random.default_rng(0)
        for beta in (0.8, -0.8):
            hits = 0
            for _ in range(200):
                W = scores.score_sig(factor_model(60, beta, rng))
                hits += (W[0, 1] != 0) and (W[1, 0] == 0) and (np.sign(W[0, 1]) == np.sign(beta))
            self.assertGreater(hits, 180, beta)

    def test_sig_ignores_contemporaneous_comovement(self):
        rng = np.random.default_rng(1)
        s = np.array([scores.ordered_sig(factor_model(60, 0.0, rng))[0, 1] for _ in range(2000)])
        # 동시 노출만 있으면 기댓값은 0. 창 내 평균 제거 때문에 생기는 소표본 편의(-ρ0/L)만 남는다.
        rho0 = 1.0 / (1.0 + 0.5 ** 2)
        self.assertLess(abs(s.mean() + rho0 / 60), 0.01)
        self.assertLess(abs(s.mean()), 0.03)
        s = np.array([scores.ordered_sig(factor_model(60, 0.8, rng))[0, 1] for _ in range(2000)])
        self.assertGreater(s.mean(), 0.3)

    def test_matrix_forms_match_loops(self):
        rng = np.random.default_rng(2)
        L, M, K = 40, 7, 3
        X = rng.standard_normal((L, M)) + 0.5 * rng.standard_normal((L, 1))
        Z = (X - X.mean(0)) / X.std(0)
        S = scores.ordered_sig(X)
        for i in range(M):
            for j in range(M):
                self.assertTrue(np.isclose(S[i, j], np.mean(Z[:-1, i] * Z[1:, j])))
        C = {k: scores.lag_corr(X, k) for k in range(K + 1)}
        for k in range(K + 1):
            for i in range(M):
                for j in range(M):
                    ref = np.corrcoef(X[:L - k, i], X[k:, j])[0, 1]
                    self.assertTrue(np.isclose(C[k][i, j], ref))
        Ck = [C[k] for k in range(1, K + 1)]
        W1, W2 = scores.score_c1(C[0], Ck), scores.score_c2(C[0], Ck)
        for i in range(M):
            for j in range(M):
                if i == j:
                    self.assertEqual((W1[i, j], W2[i, j]), (0, 0))
                    continue
                # C1: k = -K..K, 음의 시차는 j가 i를 선도하는 상관
                cand = {k: (C[k][i, j] if k >= 0 else C[-k][j, i]) for k in range(-K, K + 1)}
                kbest = max(cand, key=lambda k: abs(cand[k]))
                self.assertTrue(np.isclose(W1[i, j], cand[kbest] if kbest > 0 else 0.0))
                mij = sum(C[k][i, j] for k in range(K + 1))
                mji = sum(C[k][j, i] for k in range(K + 1))
                self.assertTrue(np.isclose(W2[i, j], mij / K if mij >= mji else 0.0))

    def test_bh_matches_statsmodels(self):
        rng = np.random.default_rng(3)
        L, M, alpha = 60, 25, 0.05
        f = rng.standard_normal(L + 1)
        X = rng.standard_normal((L, M))
        X[:, :5] += 1.5 * f[1:, None]
        X[:, 5:12] += 1.5 * f[:-1, None]            # 앞 5개가 다음 7개를 선도
        C1 = scores.lag_corr(X, 1)
        n = L - 1
        mask = scores.bh_validated(C1, n - 2, alpha)
        off = ~np.eye(M, dtype=bool)
        r = C1[off]
        p = 2 * stats.t.sf(np.abs(r) * np.sqrt((n - 2) / (1 - r * r)), n - 2)
        ref = multipletests(p, alpha=alpha, method="fdr_bh")[0]
        self.assertTrue(np.array_equal(mask[off], ref))
        self.assertGreater(ref.sum(), 0)
        self.assertFalse(mask.diagonal().any())

    def test_partial_corr_matches_formula(self):
        rng = np.random.default_rng(4)
        L, M = 80, 4
        X = rng.standard_normal((L, M)) + rng.standard_normal((L, 1))
        P = scores.partial_corr(scores.lag_corr(X, 0), scores.lag_corr(X, 1))
        # 부록 식 (B.4)의 세 상관으로 직접 계산
        i, j = 0, 2
        r1 = np.corrcoef(X[:-1, i], X[1:, j])[0, 1]
        r0 = np.corrcoef(X[:, i], X[:, j])[0, 1]
        rjj = np.corrcoef(X[:-1, j], X[1:, j])[0, 1]
        self.assertTrue(np.isclose(P[i, j], (r1 - r0 * rjj) / np.sqrt((1 - r0 ** 2) * (1 - rjj ** 2))))

    def test_topk_signal_matches_loop(self):
        rng = np.random.default_rng(5)
        M = 12
        W = rng.standard_normal((M, M))
        W[rng.random((M, M)) < 0.3] = 0.0
        np.fill_diagonal(W, 0.0)
        r = rng.standard_normal(M)
        for kap, sig in signals.signals_for_kappas(W, r, [0.1, 0.3, 1.0]).items():
            n = int(np.ceil(kap * (M - 1)))
            for j in range(M):
                order = np.argsort(-np.abs(W[:, j]))[:n]
                self.assertTrue(np.isclose(sig[j], sum(W[i, j] * r[i] for i in order)))
        w, denom = signals.normalize(sig)
        self.assertTrue(np.isclose(np.abs(w).sum(), 1.0))
        self.assertGreater(denom, 0)


if __name__ == "__main__":
    unittest.main()
