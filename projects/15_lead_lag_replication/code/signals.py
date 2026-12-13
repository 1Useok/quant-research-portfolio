"""점수 행렬 → 종목별 신호 (식 19)."""
from __future__ import annotations

import numpy as np


def signals_for_kappas(W: np.ndarray, r_last: np.ndarray, kappas) -> dict[float, np.ndarray]:
    """추종주 j마다 |W[i,j]| 상위 ceil(κ(M-1))개 선도주만 남기고
    signal_j = Σ_i W[i,j] · R_{i,t-1} 을 계산한다. W의 대각은 0이어야 한다."""
    M = W.shape[0]
    A = np.abs(W)
    A_sorted = -np.sort(-A, axis=0)                 # 열별 내림차순
    WR = W * r_last[:, None]
    out = {}
    for kap in kappas:
        n = min(max(int(np.ceil(kap * (M - 1))), 1), M)
        thr = A_sorted[n - 1][None, :]
        keep = (A >= thr) & (A > 0)
        out[kap] = (WR * keep).sum(axis=0)
    return out


def normalize(signal: np.ndarray) -> tuple[np.ndarray, float]:
    """식 (20): w_j = signal_j / Σ|signal|. 분모가 0이면 비중은 모두 0."""
    denom = float(np.abs(signal).sum())
    if denom <= 0 or not np.isfinite(denom):
        return np.zeros_like(signal), 0.0
    return signal / denom, denom
