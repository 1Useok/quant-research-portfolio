"""일별 백테스트 핵심 루프.

t일 비중은 [t-L, t-1] 수익률만으로 정하고, t일 수익률(t-1 종가 → t 종가)로 평가한다.
"""
from __future__ import annotations

from itertools import product

import numpy as np

import scores
import signals

FIELDS = ("stock_ret", "net_expo", "long_ret", "long_expo", "tvr", "jaccard", "flip", "denom")


def full_window_mask(ret: np.ndarray, L: int) -> np.ndarray:
    """t일 행 = [t-L, t-1] 수익률이 모두 관측됐는지 여부."""
    T, N = ret.shape
    valid = np.isfinite(ret).astype(np.int32)
    cs = np.vstack([np.zeros((1, N), np.int32), np.cumsum(valid, axis=0)])
    out = np.zeros((T, N), dtype=bool)
    out[L:] = (cs[L:T] - cs[0:T - L]) == L
    return out


def config_list(methods, windows, kappas):
    return [(m, L, k) for L, m, k in product(windows, methods, kappas)]


def backtest(ret, active, t_start, t_end, methods, windows, kappas, K, alpha,
             keep_weights=(), follower_block=None, last_row=None):
    """[t_start, t_end) 구간을 돌린다.

    ret            : (T, N) 소수 수익률, 결측은 NaN
    active         : {L: (T, N) bool}  t일 행 = t일에 거래 가능한 활성 집합
    keep_weights   : 비중 전체를 저장할 (method, L, kappa) 목록
    follower_block : (T, N) bool, True인 종목은 t일 추종주에서 제외 (선도주로는 남는다)
    last_row       : (T, N) 창의 마지막 날(t-1) 수익률을 대체할 패널. 장 마감 전 가격으로
                     신호를 확정하는 변형에 쓴다. 결측인 칸은 원래 수익률을 그대로 쓴다.

    회전율 등 전일 대비 지표를 구간 첫날에도 맞추려고 t_start-1일을 먼저 계산한다.
    반환: (지표 dict {field: (n_cfg, n_days)}, n_active {L: (n_days,)}, weights {cfg: (n_days, N)})
    """
    cfgs = config_list(methods, windows, kappas)
    pos = {c: i for i, c in enumerate(cfgs)}
    N = ret.shape[1]
    nd = t_end - t_start
    res = {f: np.full((len(cfgs), nd), np.nan) for f in FIELDS}
    n_active = {L: np.zeros(nd, dtype=np.int32) for L in windows}
    weights = {c: np.zeros((nd, N), dtype=np.float32) for c in keep_weights}
    prev = np.zeros((len(cfgs), N))
    has_prev = np.zeros(len(cfgs), dtype=bool)

    for t in range(t_start - 1, t_end):
        d = t - t_start
        r_next = np.nan_to_num(np.asarray(ret[t], dtype=np.float64), nan=0.0)
        for L in windows:
            if t < L:
                continue
            idx = np.nonzero(active[L][t])[0]
            if d >= 0:
                n_active[L][d] = len(idx)
            if len(idx) < 3:
                sc = None
            else:
                X = np.array(ret[t - L:t, idx], dtype=np.float64)
                if last_row is not None:
                    lr = np.asarray(last_row[t - 1, idx], dtype=np.float64)
                    X[-1] = np.where(np.isfinite(lr), lr, X[-1])
                sc = scores.all_scores(X, methods, K, alpha)
            for m in methods:
                sig = (signals.signals_for_kappas(sc[m], X[-1], kappas) if sc is not None else None)
                for kap in kappas:
                    c = pos[(m, L, kap)]
                    w_full = np.zeros(N)
                    denom = 0.0
                    if sig is not None:
                        s = sig[kap]
                        if follower_block is not None:
                            s = np.where(follower_block[t, idx], 0.0, s)
                        w, denom = signals.normalize(s)
                        w_full[idx] = w
                    if d >= 0:
                        res["stock_ret"][c, d] = w_full @ r_next
                        res["net_expo"][c, d] = w_full.sum()
                        lw = np.where(w_full > 0, w_full, 0.0)
                        res["long_ret"][c, d] = lw @ r_next
                        res["long_expo"][c, d] = lw.sum()
                        res["denom"][c, d] = denom
                        if has_prev[c]:
                            p = prev[c]
                            res["tvr"][c, d] = 0.5 * np.abs(w_full - p).sum()
                            a, b = w_full != 0, p != 0
                            union = (a | b).sum()
                            both = a & b
                            res["jaccard"][c, d] = 1.0 - both.sum() / union if union else np.nan
                            res["flip"][c, d] = ((w_full[both] * p[both]) < 0).mean() if both.any() else np.nan
                        if (m, L, kap) in weights:
                            weights[(m, L, kap)][d] = w_full
                    prev[c] = w_full
                    has_prev[c] = True
    return res, n_active, weights


def hedged_return(stock_ret, net_expo, mkt_ret):
    """식 (21)-(22): 순노출만큼 시장을 반대로 잡은 수익률."""
    return stock_ret - net_expo * mkt_ret
