"""선도→추종 점수 행렬. 모든 행렬에서 W[i, j]는 "i가 j를 선도"하는 강도다.

입력 X는 창 [t-L, t-1]의 수익률 블록 (L×M, 결측 없음)이다.
"""
from __future__ import annotations

from functools import lru_cache

import numpy as np
from scipy import stats


def zscore(X: np.ndarray) -> np.ndarray:
    """열별 표준화. 분산이 0인 열은 0으로 둔다."""
    Z = X - X.mean(axis=0)
    sd = np.sqrt((Z * Z).mean(axis=0))
    sd[sd < 1e-12] = np.inf
    return Z / sd


def lag_corr(X: np.ndarray, k: int) -> np.ndarray:
    """C[i, j] = Corr(R_{i,s}, R_{j,s+k}), 겹치는 L-k개 쌍으로 계산한 Pearson 상관."""
    if k == 0:
        Z = zscore(X)
        return Z.T @ Z / len(X)
    A, B = zscore(X[:-k]), zscore(X[k:])
    return A.T @ B / (len(X) - k)


def _no_diag(W: np.ndarray) -> np.ndarray:
    np.fill_diagonal(W, 0.0)
    return W


# ---------------------------------------------------------------- (i) Signature
def ordered_sig(X: np.ndarray) -> np.ndarray:
    """식 (12): 창 내 표준화 수익률의 순서 있는 시차 1 적률 S[i, j] = mean(z_{i,m-1} z_{j,m})."""
    Z = zscore(X)
    return Z[:-1].T @ Z[1:] / (len(X) - 1)


def score_sig(X: np.ndarray) -> np.ndarray:
    """식 (18): |S[i,j]| > |S[j,i]| 인 방향만 남긴다."""
    S = ordered_sig(X)
    return _no_diag(np.where(np.abs(S) > np.abs(S.T), S, 0.0))


# ---------------------------------------------------------------- (ii)(iii) 상관 기준
def score_c1(C0: np.ndarray, Ck: list[np.ndarray]) -> np.ndarray:
    """k∈{-K..K} 중 |상관|이 최대인 시차가 양수일 때만 그 상관을 점수로 쓴다."""
    stack = np.stack(Ck)                                   # (K, M, M), 양의 시차
    pos = np.take_along_axis(stack, np.abs(stack).argmax(axis=0)[None], axis=0)[0]
    apos = np.abs(pos)
    # 음의 시차 k에서 i→j 상관은 C_k[j, i] 이므로 최대 절댓값은 apos의 전치
    return _no_diag(np.where((apos > np.abs(C0)) & (apos > apos.T), pos, 0.0))


def score_c2(C0: np.ndarray, Ck: list[np.ndarray]) -> np.ndarray:
    """m[i,j] = Σ_{k=0..K} ρ_{i→j}(k). m[i,j] ≥ m[j,i] 인 방향에 m/K."""
    m = C0 + np.sum(Ck, axis=0)
    return _no_diag(np.where(m >= m.T, m / len(Ck), 0.0))


# ---------------------------------------------------------------- BH-FDR 검증
@lru_cache(maxsize=None)
def _r_crit(alpha: float, df: int) -> float:
    t = stats.t.isf(alpha / 2.0, df)
    return float(t / np.sqrt(df + t * t))


def bh_validated(C: np.ndarray, df: int, alpha: float) -> np.ndarray:
    """비대각 M(M-1)개 상관에 양측 t검정 + Benjamini-Hochberg. 통과한 칸의 bool 행렬."""
    M = C.shape[0]
    m = M * (M - 1)
    a = np.abs(C).copy()
    np.fill_diagonal(a, 0.0)
    cand = a[a >= _r_crit(alpha, df)]                      # p ≤ alpha 인 후보만 정렬
    if cand.size == 0:
        return np.zeros_like(C, dtype=bool)
    cand = np.sort(cand)[::-1]                             # |r| 내림차순 = p 오름차순
    with np.errstate(divide="ignore"):
        tval = cand * np.sqrt(df / np.maximum(1.0 - cand * cand, 0.0))
    p = 2.0 * stats.t.sf(tval, df)
    ok = p <= alpha * np.arange(1, cand.size + 1) / m
    if not ok.any():
        return np.zeros_like(C, dtype=bool)
    return a >= cand[np.nonzero(ok)[0].max()]


def score_svlcn(C1: np.ndarray, n: int, alpha: float) -> np.ndarray:
    """부록 E.2: 시차 1 상관 중 BH-FDR을 통과한 칸만 남긴다 (자유도 n-2)."""
    return _no_diag(np.where(bh_validated(C1, n - 2, alpha), C1, 0.0))


def partial_corr(C0: np.ndarray, C1: np.ndarray) -> np.ndarray:
    """부록 식 (B.4): 추종주 자신의 전일 수익률을 통제한 시차 1 편상관."""
    ac = np.diag(C1)[None, :]                              # ρ_{j→j}(1)
    with np.errstate(divide="ignore", invalid="ignore"):
        P = (C1 - C0 * ac) / np.sqrt((1.0 - C0 * C0) * (1.0 - ac * ac))
    P[~np.isfinite(P)] = 0.0
    return _no_diag(np.clip(P, -1.0, 1.0))


def score_pc(C0: np.ndarray, C1: np.ndarray, n: int, alpha: float) -> np.ndarray:
    """부록 E.3: 편상관 중 BH-FDR을 통과한 칸만 남긴다 (자유도 n-3)."""
    P = partial_corr(C0, C1)
    return np.where(bh_validated(P, n - 3, alpha), P, 0.0)


# ---------------------------------------------------------------- 묶음 계산
def all_scores(X: np.ndarray, methods, K: int, alpha: float) -> dict[str, np.ndarray]:
    L = len(X)
    out = {}
    need_corr = any(m in methods for m in ("SVLCN", "PC", "C1", "C2"))
    if need_corr:
        C0 = lag_corr(X, 0)
        kmax = K if ("C1" in methods or "C2" in methods) else 1
        Ck = [lag_corr(X, k) for k in range(1, kmax + 1)]
    for m in methods:
        if m == "Sig":
            out[m] = score_sig(X)
        elif m == "SVLCN":
            out[m] = score_svlcn(Ck[0], L - 1, alpha)
        elif m == "PC":
            out[m] = score_pc(C0, Ck[0], L - 1, alpha)
        elif m == "C1":
            out[m] = score_c1(C0, Ck[:K])
        elif m == "C2":
            out[m] = score_c2(C0, Ck[:K])
        else:
            raise ValueError(m)
    return out
