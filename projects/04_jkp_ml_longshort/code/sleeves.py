"""Daily rebalancing with overlapping sleeves, each kept as its own book.

A sleeve picks names on its signal day (information up to that close) and trades at the
next session's open. With S sleeves on an S-day cycle, one sleeve is replaced per day.
"""
import numpy as np
import pandas as pd

RF = 0.02  # annual risk-free rate used in the Sharpe ratio


def make_market(seed=4117, days=756, names=150, persistence=0.99):
    """Synthetic open/close prices and a daily score. The score carries no return information."""
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2022-01-03", periods=days)
    cols = [f"SIM{i:03d}" for i in range(1, names + 1)]
    latent = np.zeros((days, names))
    latent[0] = rng.standard_normal(names)
    for t in range(1, days):
        latent[t] = persistence * latent[t - 1] + np.sqrt(1 - persistence ** 2) * rng.standard_normal(names)
    score = latent + 0.2 * rng.standard_normal((days, names))
    market = 0.008 * rng.standard_normal((days, 1))
    overnight = 0.4 * market + 0.006 * rng.standard_normal((days, names))
    intraday = 0.6 * market + 0.014 * rng.standard_normal((days, names))
    close = 10_000 * np.cumprod((1 + overnight) * (1 + intraday), axis=0)
    open_ = close / (1 + intraday)
    frame = lambda x: pd.DataFrame(x, index=dates, columns=cols)
    return frame(open_), frame(close), frame(score)


def cycle_signals(days, sleeves, first=0):
    """Signal positions of each sleeve: sleeve k signals every `sleeves` sessions, offset by k."""
    return [list(range(first + k, days - 1, sleeves)) for k in range(sleeves)]


def month_end_signals(index):
    """One sleeve that signals on the last session of each month."""
    last = np.r_[index.month[1:] != index.month[:-1], False]
    return [list(np.flatnonzero(last))]


def pick(score, signals, n, exit_rank):
    """Names held after each signal. A held name stays while its rank is within exit_rank."""
    picks, held = {}, []
    for pos in signals:
        order = score.iloc[pos].sort_values(ascending=False, kind="mergesort").index
        rank = {name: r for r, name in enumerate(order, start=1)}
        keep = [name for name in held if rank[name] <= exit_rank]
        fresh = [name for name in order if name not in keep][: n - len(keep)]
        held = keep + fresh
        picks[pos] = tuple(held)
    return picks


def run_sleeve(open_, close, picks, cost_one_way):
    """One sleeve's book. Returns daily net return, cost, traded amount (both sides) and holdings.

    Trade day: every position is carried from the previous close to the open, the book is
    reset to equal amounts across the picked names, and the result is carried to the close.
    So a sold name earns prev close -> open, a bought name open -> close.
    """
    names = close.columns
    o, c = open_.to_numpy(float), close.to_numpy(float)
    pos = np.zeros(len(names))
    cash = 1.0
    rows, books = [], []
    for t in range(len(close)):
        before = cash + pos.sum()
        cost = traded = 0.0
        if t - 1 in picks:
            pos = pos * o[t] / c[t - 1]
            total = cash + pos.sum()
            target = np.zeros(len(names))
            target[names.get_indexer(list(picks[t - 1]))] = total / len(picks[t - 1])
            traded = np.abs(target - pos).sum()
            cost = cost_one_way * traded
            pos = target * (total - cost) / total
            cash = 0.0
            pos = pos * c[t] / o[t]
        elif t:
            pos = pos * c[t] / c[t - 1]
        after = cash + pos.sum()
        rows.append((after / before - 1, cost / before, traded / before))
        books.append(pos / after)
    daily = pd.DataFrame(rows, index=close.index, columns=["ret", "cost", "traded"])
    return daily, pd.DataFrame(books, index=close.index, columns=names)


def combine(sleeve_days, signals):
    """Put sleeve books together.

    fixed  each sleeve is brought back to amount 1 at its own signal-day close (no compounding);
           daily return = sum of sleeve P&L / fixed capital
    nav    sum of sleeve P&L / sum of sleeve amounts at the previous close
    eq     simple average of sleeve returns
    """
    S = len(sleeve_days)
    index = sleeve_days[0].index
    ret = np.column_stack([d["ret"].to_numpy() for d in sleeve_days])
    cost = np.column_stack([d["cost"].to_numpy() for d in sleeve_days])
    traded = np.column_stack([d["traded"].to_numpy() for d in sleeve_days])
    reset = np.zeros(ret.shape, dtype=bool)
    for k, positions in enumerate(signals):
        reset[positions, k] = True
    amount = np.ones(S)
    out = np.zeros((len(index), 7))
    for t in range(len(index)):
        base = amount.sum()
        pnl = amount @ ret[t]
        out[t, :5] = pnl / S, pnl / base, ret[t].mean(), amount @ cost[t] / S, amount @ traded[t] / S
        amount = amount * (1 + ret[t])
        out[t, 5] = (1.0 - amount[reset[t]]).sum() / S   # money added (+) or taken out (-)
        amount[reset[t]] = 1.0
        out[t, 6] = base / S
    return pd.DataFrame(out, index=index, columns=["fixed", "nav", "eq", "cost", "traded", "flow", "capital"])


def portfolio(open_, close, score, signals, n, exit_rank, cost_round_trip=0.005):
    """Run every sleeve as a separate book and combine them. Returns (daily table, average weights)."""
    runs = [run_sleeve(open_, close, pick(score, s, n, exit_rank), cost_round_trip / 2) for s in signals]
    daily = combine([d for d, _ in runs], signals)
    weights = sum(w for _, w in runs) / len(runs)
    daily["names"] = (weights > 1e-12).sum(axis=1)
    daily["max_weight"] = weights.max(axis=1)
    return daily, weights


def stats(r):
    """Arithmetic annual return, volatility, Sharpe over a fixed risk-free rate, drawdown of the compounded curve."""
    r = pd.Series(r).dropna()
    years = (r.index[-1] - r.index[0]).days / 365.25 + 1 / 250
    per_year = len(r) / years
    mean, vol = r.mean() * per_year, r.std() * np.sqrt(per_year)
    curve = np.concatenate([[1.0], (1 + r).cumprod().to_numpy()])
    return {"mean": mean, "vol": vol, "sharpe": (mean - RF) / vol,
            "mdd": float((curve / np.maximum.accumulate(curve) - 1).min()), "years": years}
