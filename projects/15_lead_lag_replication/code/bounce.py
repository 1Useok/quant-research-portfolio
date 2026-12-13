"""분 단위 수익률의 자기 반전이 실제 가격 움직임인지, 체결가가 매수·매도 호가를 오가서 생긴 값인지 가른다.

같은 구간의 수익률을 체결가와 호가 중간값으로 각각 계산해 1차 자기상관을 비교한다.
체결가에서만 음의 자기상관이 보이고 중간값에서 사라지면 bid-ask bounce다.
"""
from __future__ import annotations

import numpy as np


def bar_return_pairs(price: np.ndarray, day: np.ndarray, step: int = 5) -> tuple[np.ndarray, np.ndarray]:
    """하루 안에서 step분 간격 로그수익률을 만들고, 연속한 두 봉의 (앞, 뒤) 쌍을 모은다.

    날짜가 바뀌는 구간은 쌍에 넣지 않는다. 결측 가격이 낀 봉도 뺀다.
    """
    prev, nxt = [], []
    for d in np.unique(day):
        p = np.asarray(price[day == d], dtype=float)[::step]
        r = np.diff(np.log(p))
        ok = np.isfinite(r[:-1]) & np.isfinite(r[1:])
        prev.append(r[:-1][ok])
        nxt.append(r[1:][ok])
    return np.concatenate(prev), np.concatenate(nxt)


def lag1_corr(prev: np.ndarray, nxt: np.ndarray) -> float:
    """연속한 두 봉 수익률의 Pearson 상관."""
    return float(np.corrcoef(prev, nxt)[0, 1])


def reversal_gross_bp(prev: np.ndarray, nxt: np.ndarray, top: float = 0.10) -> float:
    """앞 봉의 |수익률|이 상위 top인 봉에서 반대 방향으로 한 봉 보유했을 때의 평균 총수익(bp)."""
    thr = np.quantile(np.abs(prev), 1.0 - top)
    sel = np.abs(prev) >= thr
    return float(1e4 * np.mean(-np.sign(prev[sel]) * nxt[sel]))


def compare(trade: np.ndarray, bid: np.ndarray, ask: np.ndarray, day: np.ndarray, step: int = 5) -> list[dict]:
    """체결가와 호가 중간값으로 같은 통계를 계산해 나란히 돌려준다."""
    rows = []
    for name, price in (("trade", trade), ("midquote", 0.5 * (bid + ask))):
        a, b = bar_return_pairs(price, day, step)
        rows.append({"price": name, "pairs": int(len(a)), "lag1_corr": lag1_corr(a, b),
                     "top10_reversal_gross_bp": reversal_gross_bp(a, b)})
    return rows
