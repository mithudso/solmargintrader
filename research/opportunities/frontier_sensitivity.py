"""Post-selection checks. No independent qualification."""

import numpy as np
import pandas as pd

from .paired_study import omit_best
from .replay import Costs, replay
from .signals import STRATEGIES, exposure


def stress(frames, intervals):
    btc = frames["BTC"].close
    results = {}
    effects = {}
    risk = {}
    for asset, f in frames.items():
        base = exposure(f)[STRATEGIES[14]].fillna(0)
        sample = f.loc["2021-12-31":]
        for delay in (1, 2):
            for cost in (27, 54, 81):
                fees = Costs(cost - 2, 2)
                baseline = replay(
                    sample, base.loc[sample.index], delay=delay, costs=fees
                )
                for n in (150, 200, 250):
                    target = base * (btc > btc.rolling(n).mean()).reindex(base.index)
                    p = replay(
                        sample, target.loc[sample.index], delay=delay, costs=fees
                    )
                    name = f"{asset}/{delay}/{cost}/{n}"
                    delta = np.diff(np.log(p.equity / baseline.equity)) * 10000
                    effects[name] = delta
                    yearly = (
                        pd.Series(delta, index=sample.index[1:])
                        .groupby(sample.index[1:].year)
                        .sum()
                    )
                    results[name] = {
                        "net_pct": 100 * (p.equity.iloc[-1] - 1),
                        "base_pct": 100 * (baseline.equity.iloc[-1] - 1),
                        "years_ahead": int((yearly > 0).sum()),
                        "omit_two_pct": omit_best(p),
                    }
        sq = np.log(f.close).diff() ** 2
        start = "2021-12-31"
        observed = sq.shift(-1).loc[start:].iloc[:-1]

        def score(pred, actual=observed):
            v = pred.loc["2021-12-31":].iloc[:-1].clip(lower=1e-12)
            return np.log(v) + actual / v

        baseline_loss = score(sq.rolling(30).mean())
        for alpha in (0.03, 0.06, 0.12):
            loss = (
                score(sq.ewm(alpha=alpha, adjust=False, min_periods=90).mean())
                - baseline_loss
            )
            risk[f"{asset}/{alpha}"] = loss.to_numpy()
    return {
        "filter": results,
        "paired_log_bp": intervals(effects, 60),
        "variance": {str(block): intervals(risk, block) for block in (7, 30, 90)},
    }


def allocation(frames, forecasts, intervals):
    """Economic cross-check of EWMA versus month at identical risk targets."""
    results = {}
    contrasts = {}
    errors = {}
    calendar = pd.date_range("2022", "2026", inclusive="left", tz="UTC")
    for asset, frame in frames.items():
        variance = forecasts(frame.close)
        test = frame.loc["2021-12-31":]
        for target in (0.2, 0.3, 0.4):
            for fee in (27, 54, 81):
                values = {}
                name = f"{asset}/{int(target * 100)}/{fee}"
                for method in ("month", "ewma"):
                    w = (target / np.sqrt(365 * variance[method])).clip(upper=1)
                    path = replay(test, w.loc[test.index], costs=Costs(fee - 2, 2))
                    ret = path.equity.pct_change().dropna()
                    monthly = ret.groupby(ret.index.strftime("%Y-%m")).std() * np.sqrt(
                        365
                    )
                    values[method] = np.log1p(ret).to_numpy()
                    values[method + "_risk"] = 100 * (monthly - target).abs().to_numpy()
                    results[name + "/" + method] = {
                        "net_pct": 100 * (path.equity.iloc[-1] - 1),
                        "realized_pct": 100 * ret.std() * np.sqrt(365),
                        "mean_monthly_abs_error_pp": 100
                        * (monthly - target).abs().mean(),
                        "max_drawdown_pct": 100
                        * (1 - path.equity / path.equity.cummax()).max(),
                        "exposure_pct": 100 * path.weight.mean(),
                    }
                errors[name] = values["ewma_risk"] - values["month_risk"]
                contrasts[name] = 10000 * (values["ewma"] - values["month"])
    return {
        "paths": results,
        "paired_log_bp": intervals(contrasts, 60),
        "monthly_abs_error_delta_pp": intervals(errors, 3),
        "years_closer": {
            k: int((v.reshape(4, 12).mean(axis=1) < 0).sum()) for k, v in errors.items()
        },
        "years_higher_return": {
            k: int(
                (pd.Series(v, index=calendar).groupby(calendar.year).sum() > 0).sum()
            )
            for k, v in contrasts.items()
        },
    }
