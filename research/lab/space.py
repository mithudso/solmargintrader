"""The search space and the generator.

The generator is random search on purpose. Random search is the baseline every
adaptive optimizer must beat at equal budget (Bergstra and Bengio 2012; the
Hyperband authors found Bayesian methods overfitting the validation set while
random search at twice the budget beat them), and it cannot read the holdout,
because it reads nothing. A smarter searcher over an objective with PBO 0.700
(the SOL daily measurement) finds overfit configurations faster.

Candidates are registered strategies with sampled parameters, optionally gated by
a second registered strategy (`Composite` mode "all": long only when both agree).
Floats are rounded to two decimals: more precision than three decimals "usually
results in overfitted results" (Freqtrade hyperopt docs).
"""
from __future__ import annotations

import hashlib
import json
from typing import Any

import numpy as np

from backtester.core.strategies import FAMILY, build, build_composite

# name -> {param: (kind, low, high)}; kind "int" or "float". Ranges bracket each
# strategy's documented default; they are not tuned to any asset.
SPACE: dict[str, dict[str, tuple[str, float, float]]] = {
    "ma_crossover": {"fast": ("int", 5, 50), "slow": ("int", 20, 200)},
    "ema_crossover": {"fast": ("int", 10, 80), "slow": ("int", 50, 250)},
    "macd": {"fast": ("int", 6, 20), "slow": ("int", 20, 50), "signal": ("int", 5, 15)},
    "ts_momentum": {"window": ("int", 10, 200), "threshold": ("float", 0.0, 0.05)},
    "breakout": {"entry_lookback": ("int", 10, 100), "exit_lookback": ("int", 5, 50)},
    "bb_breakout": {"window": ("int", 10, 60), "num_std": ("float", 1.5, 3.0)},
    "keltner": {"ema_span": ("int", 10, 60), "atr_period": ("int", 7, 28), "mult": ("float", 1.0, 3.0)},
    "rsi": {"period": ("int", 5, 28), "oversold": ("float", 15.0, 40.0), "exit_level": ("float", 45.0, 70.0)},
    "bb_reversion": {"window": ("int", 10, 60), "num_std": ("float", 1.5, 3.0)},
    "zscore": {"window": ("int", 10, 100), "entry_z": ("float", -3.0, -1.0), "exit_z": ("float", -0.5, 0.5)},
    "stochastic": {"k_period": ("int", 5, 28), "d_period": ("int", 2, 5),
                   "oversold": ("float", 10.0, 30.0), "exit_level": ("float", 60.0, 90.0)},
    "sma_regime": {"window": ("int", 50, 250)},
    "voltarget": {"trend_window": ("int", 50, 200), "vol_window": ("int", 10, 60), "target_vol": ("float", 0.2, 1.0)},
    "obv_trend": {"ma_window": ("int", 10, 60)},
}

# Gates for two-member candidates: trend or regime state, so the pair reads
# "take the entry rule's trades only while the regime agrees".
GATES = ("sma_regime", "ts_momentum", "ma_crossover")

# Order constraints the generator must respect; violating samples are redrawn.
CONSTRAINTS = {
    "ma_crossover": lambda p: p["fast"] < p["slow"],
    "ema_crossover": lambda p: p["fast"] < p["slow"],
    "macd": lambda p: p["fast"] < p["slow"],
    "breakout": lambda p: p["exit_lookback"] < p["entry_lookback"],
    "rsi": lambda p: p["oversold"] < p["exit_level"],
    "zscore": lambda p: p["entry_z"] < p["exit_z"],
    "stochastic": lambda p: p["oversold"] < p["exit_level"],
}


def canonical(value: Any) -> str:
    """One byte string per spec, so identity and duplicate checks are exact."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def spec_id(spec: dict[str, Any]) -> str:
    return hashlib.sha256(canonical(spec).encode()).hexdigest()[:16]


def _sample_params(rng: np.random.Generator, name: str) -> dict[str, Any]:
    for _ in range(100):
        params: dict[str, Any] = {}
        for key, (kind, low, high) in SPACE[name].items():
            if kind == "int":
                params[key] = int(rng.integers(int(low), int(high) + 1))
            else:
                params[key] = round(float(rng.uniform(low, high)), 2)
        if CONSTRAINTS.get(name, lambda p: True)(params):
            return params
    raise RuntimeError(f"could not satisfy the constraint for {name}")


def sample(rng: np.random.Generator, families: tuple[str, ...], gate_share: float) -> dict[str, Any]:
    """One random candidate spec."""
    name = str(rng.choice(families))
    entry = {"strategy": name, "params": _sample_params(rng, name)}
    gates = [g for g in GATES if g != name and FAMILY.get(g) != FAMILY.get(name)]
    if gates and rng.random() < gate_share:
        gate = str(rng.choice(gates))
        return {"members": [entry, {"strategy": gate, "params": _sample_params(rng, gate)}], "mode": "all"}
    return entry


def complexity(spec: dict[str, Any]) -> int:
    """Free parameters in the candidate: the OP-23 and RB-22 count."""
    members = spec.get("members", [spec])
    return sum(len(m["params"]) for m in members) + (len(members) - 1)


def describe(spec: dict[str, Any]) -> str:
    members = spec.get("members", [spec])
    parts = [f"{m['strategy']}({', '.join(f'{k}={v}' for k, v in sorted(m['params'].items()))})" for m in members]
    return " AND ".join(parts)


def make(spec: dict[str, Any]):
    """A zero-argument factory, because strategies carry state between bars."""
    if "members" in spec:
        members = [(m["strategy"], dict(m["params"])) for m in spec["members"]]
        mode = spec.get("mode", "all")
        return lambda: build_composite(members, mode=mode)
    name, params = spec["strategy"], dict(spec["params"])
    return lambda: build(name, **params)


def validate_spec(spec: dict[str, Any]) -> None:
    """Refuse a hand-written spec the engine would reject later, before it costs a trial."""
    members = spec.get("members", [spec])
    if not 1 <= len(members) <= 2:
        raise ValueError("a spec has one strategy or a two-member gate")
    for member in members:
        build(member["strategy"], **member["params"])
