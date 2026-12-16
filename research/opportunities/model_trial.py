"""Fixed, retrospective SOL experiment. Print a replay receipt to stdout.

Run python -m research.opportunities.model_trial [--deep]. All models see the
same *past* opportunities. The first 256 rows are warmup. Later scores remain
exploratory because this history and the enclosing strategy family have been
examined before. The experiment does not access a sealed holdout or brokerage.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
from pathlib import Path

import numpy as np
import pandas as pd

from backtester.core.data import validate_bars
from research.opportunities import models

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "research/json/hype-structure-20261127/SOL_1d.csv"
START = 256
FEE_BPS = 25
SLIPPAGE_BPS = 2
# Match the repository cash engine. Spend all available cash including
# entry costs, then deduct exit costs on the actual disposal proceeds.
SIDE_COST = (FEE_BPS + SLIPPAGE_BPS) / 10_000
FACTOR = (1 - SIDE_COST) / (1 + SIDE_COST)


def daily_net(opens: pd.Series) -> pd.Series:
    """Decision close t, one-day position from t+1 open to t+2 open."""
    return opens.shift(-2) / opens.shift(-1) * FACTOR - 1


def _stats(net: pd.Series, accepted: pd.Series) -> dict:
    if (
        not net.index.equals(accepted.index)
        or accepted.isna().any()
        or not np.isfinite(net).all()
    ):
        raise ValueError("incomplete replay")
    chosen = net[accepted]
    equity = np.r_[1.0, (1 + chosen).cumprod().to_numpy()]
    return {
        "trades": len(chosen),
        "net_pct": round(float((equity[-1] - 1) * 100), 6),
        "exit_drawdown_pct": round(
            float((1 - equity / np.maximum.accumulate(equity)).max() * 100), 6
        ),
        "mean_trade_bp": round(float(chosen.mean() * 10_000), 4)
        if len(chosen)
        else None,
    }


def _scores(result: pd.DataFrame, net: pd.Series) -> dict:
    covered = result.probability.notna()
    measured = result[covered]
    win = (net[covered] > 0).astype(float)
    output = {"calibrated_decisions": len(win)}
    if not len(win):
        return output
    for col in ("probability", "base_probability", "raw_probability"):
        output["brier_" + col] = round(float(((measured[col] - win) ** 2).mean()), 6)
    output["predicted_positive_rate"] = round(float(measured.probability.mean()), 6)
    output["observed_positive_rate"] = round(float(win.mean()), 6)
    if "q10" in measured and measured.q10.notna().all():
        output["q10_to_q90_coverage"] = round(
            float(net[covered].between(measured.q10, measured.q90).mean()), 6
        )
    return output


def trial(*, deep: bool = False) -> dict:
    data = SOURCE.read_bytes()
    bars = validate_bars(pd.read_csv(io.BytesIO(data)), "1d")
    if not bars.timestamp.diff().iloc[1:].eq(86400).all() or len(bars) < START + 3:
        raise ValueError("regular daily history required")
    bars.index = pd.to_datetime(bars.timestamp, unit="s", utc=True)
    daily = np.log(bars.close).diff()
    x = models.market_state(daily)
    x["return_1"] = daily
    x["momentum_20"] = bars.close.pct_change(20)
    x["volatility_10"] = daily.rolling(10).std()
    x["volume_surprise"] = np.log1p(bars.volume).diff()
    y = daily_net(bars.open)
    candidate = x.momentum_20 > 0
    score = slice(START, -2)
    realized = y.iloc[score]
    trend = candidate.iloc[score]
    version = {"numpy": np.__version__, "pandas": pd.__version__}
    estimators = ["boost", "online"]
    if deep:
        import torch

        version["torch"] = str(torch.__version__)
        estimators += ["tcn", "transformer"]
    report = {
        "scope": "Exploratory walk-forward. Hyperliquid SOL perpetual prices proxy spot. No leverage or funding. No untouched test set.",
        "input": str(SOURCE.relative_to(ROOT)),
        "sha256": hashlib.sha256(data).hexdigest(),
        "implementation_sha256": {
            p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (Path(__file__), Path(models.__file__))
        },
        "packages": version,
        "bars": len(bars),
        "first_entry_open_utc": bars.index[START + 1].isoformat(),
        "last_exit_open_utc": bars.index[-1].isoformat(),
        "fee_bp_per_side": FEE_BPS,
        "slippage_bp_per_side": SLIPPAGE_BPS,
        "replay": "At close t take positive 20-day momentum candidates only if calibrated expected net > 0. Buy t+1 open, sell t+2 open. Repeated daily entries pay both legs again. Drawdowns at exits only.",
        "cash_net_pct": 0,
        "buy_hold_net_pct": round(
            float((FACTOR * bars.open.iloc[-1] / bars.open.iloc[START + 1] - 1) * 100),
            6,
        ),
        "daily_round_trips": _stats(realized, pd.Series(True, index=realized.index)),
        "unfiltered_trend": _stats(realized, trend),
        "selection": {},
        "scoring": "Lower Brier is better. Compare to the pooled past out-of-sample win frequency with identical smoothing. Score only rows where the model has calibration support. Model coverage varies.",
        "policy_setup": "Every second decision, choose cash, full exposure on positive 20-day momentum or half exposure after a down day. Each policy observes only its chosen reward. Both start cold.",
        "policy": {},
    }
    for name in estimators:
        result = models.predictions(x, y, candidates=candidate, model=name).iloc[score]
        report["selection"][name] = {
            **_scores(result, realized),
            "covered_unfiltered": _stats(realized, result.probability.notna()),
            "filtered": _stats(realized, result.expected_net > 0),
        }
    # Time to either barrier and event-type classification are separate.
    # No barrier fill price or associated trading profit is inferred.
    outcomes = models.barrier_outcomes(bars, horizon=5)
    decision = outcomes.iloc[START:-5]
    events = decision[candidate.reindex(decision.index)]
    km = models.survival(events)
    stop = models.predictions(x, outcomes.stop_label, 5, candidates=candidate).reindex(
        events.index
    )
    known = events.stop_label.notna()
    report["barriers"] = {
        "setup": "Next open, -2% stop vs +4% target, 5 bars on trend candidates. Expiry counts as no stop. Both touched without clear order count toward duration only. Dependent overlapping windows.",
        "opportunities": len(events),
        "ambiguous": int((~known).sum()),
        "survival_by_day": {int(k): round(float(v), 6) for k, v in km.survival.items()},
        "stop_first_on_resolved": _scores(
            stop[known].drop(columns=["q10", "q90"]), events.stop_label[known]
        ),
    }
    actions = pd.DataFrame({"trend": candidate, "dip_half": daily < 0}).iloc[score]
    rewards = pd.DataFrame({"trend": realized, "dip_half": realized * 0.5})
    context = x[["momentum_20", "anomaly_z"]].iloc[score]
    for policy in ("linucb", "q_learning"):
        selected = models.allocation(context, rewards, actions, policy=policy).iloc[::2]
        if selected.isna().any():
            raise ValueError("missing action")
        payoffs = rewards.assign(cash=0.0)
        net = pd.Series(
            [payoffs.at[i, s] for i, s in selected.items()], index=selected.index
        )
        report["policy"][policy] = {
            "actions": {str(k): int(v) for k, v in selected.value_counts().items()},
            **_stats(net, selected != "cash"),
        }
    report["policy"]["unfiltered_trend"] = _stats(realized.iloc[::2], trend.iloc[::2])
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--deep",
        action="store_true",
        help="Also run the optional CPU TCN and transformer.",
    )
    args = parser.parse_args()
    if args.deep:
        import torch

        torch.set_num_threads(1)
    print(json.dumps(trial(deep=args.deep), sort_keys=True, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
