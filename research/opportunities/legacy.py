"""Daily SOL registry walk-forward ablation, research only.

Replay every default with the cash-comparison engine and cost assumptions on
the same perpetual-candle proxy. Learn on the first 40%, score the next 30%,
then expand training once to 70% and score the last 30%. Each scored window
starts with fresh strategy state and cash. The causal OHLCV regime classifier
can see prior bars. The historical sample has already been inspected, so
neither slice is a pristine prospective holdout.

The single predeclared filter suppresses a regime only if its removal alone
improved net training wealth and at least 20 actual invested bars followed
decisions in that regime. It combines all qualifying suppressions once,
without searching combinations or retuning thresholds on the scoring slice.
This tests a change in exposure, not independent evidence for 34 strategies.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

from backtester.core.data import frame_to_arrays, validate_bars
from backtester.core.engine import BacktestResult, EngineConfig, run_backtest
from backtester.core.strategies import FAMILY, REGISTRY
from backtester.core.types import BarWindow, CostConfig, Mode

from .signals import regimes

SOURCE = Path(__file__).resolve().parents[1] / "json/hype-structure-20261127/SOL_1d.csv"


class _Overlay:
    def __init__(self, name: str, labels: np.ndarray, blocked: tuple[str, ...]) -> None:
        self.strategy = REGISTRY[name]()
        self.name = "regime_" + name
        self.params = {"base": self.strategy.params, "blocked": blocked}
        self.labels = labels
        self.blocked = blocked

    def warmup_bars(self) -> int:
        return self.strategy.warmup_bars()

    def on_bar(self, history: BarWindow) -> float:
        # Advance the original rule in shadow even while its exposure is cut.
        target = self.strategy.on_bar(history)
        return 0.0 if self.labels[history.i] in self.blocked else target


def _replay(
    name: str, frame: pd.DataFrame, labels: np.ndarray, blocked: tuple[str, ...] = ()
) -> BacktestResult:
    if len(labels) != len(frame):
        raise ValueError("misaligned regime history")
    cfg = EngineConfig(
        mode=Mode.SPOT,
        leverage=1.0,
        fill_delay=1,
        costs=CostConfig(fee_bps=25, slippage_bps=2),
    )
    return run_backtest(_Overlay(name, labels, blocked), frame_to_arrays(frame), cfg)


def _states(frame: pd.DataFrame) -> np.ndarray:
    bars = frame.copy()
    bars.index = pd.to_datetime(bars.timestamp, unit="s", utc=True)
    return regimes(bars).fillna("").to_numpy()


def _fit(
    name: str, history: pd.DataFrame, labels: np.ndarray
) -> tuple[tuple[str, ...], int]:
    base = _replay(name, history, labels)
    # The exposure at t+1 follows the decision at t. Exclude decisions without
    # a fill bar and missing states during classifier warm-up.
    states, counts = np.unique(labels[:-1][base.exposure[1:] > 0], return_counts=True)
    candidates = [s for s, n in zip(states, counts, strict=True) if s and n >= 20]
    return tuple(
        s
        for s in candidates
        if _replay(name, history, labels, (s,)).equity[-1] > base.equity[-1]
    ), len(candidates)


def _summary(run: BacktestResult) -> tuple[float, float]:
    normalized = np.r_[1.0, run.equity / 10_000.0]
    return (normalized[-1] - 1) * 100, (
        1 - normalized / np.maximum.accumulate(normalized)
    ).max() * 100


def evaluate(
    frame: pd.DataFrame, names: tuple[str, ...] = tuple(REGISTRY)
) -> pd.DataFrame:
    """Return both per-rule validation windows, including unchanged defaults."""
    frame = validate_bars(frame, "1d")
    split, last = int(0.4 * len(frame)), int(0.7 * len(frame))
    rows = []
    for tag, cut, end in (("40-70%", split, last), ("last-30%", last, len(frame))):
        train, score = frame.iloc[:cut], frame.iloc[cut:end]
        labels = _states(train)
        score_labels = _states(frame.iloc[:end])[cut:]
        for name in names:
            blocked, trials = _fit(name, train, labels)
            base = _replay(name, score, score_labels)
            gated = _replay(name, score, score_labels, blocked)
            original, base_dd = _summary(base)
            filtered, dd = _summary(gated)
            rows.append(
                {
                    "strategy": name,
                    "window": tag,
                    "train_bars": cut,
                    "bars": end - cut,
                    "first_utc": pd.Timestamp(
                        score.timestamp.iloc[0], unit="s", tz="UTC"
                    ).isoformat(),
                    "last_utc": pd.Timestamp(
                        score.timestamp.iloc[-1], unit="s", tz="UTC"
                    ).isoformat(),
                    "leverage_wrapper": FAMILY[name] == "leverage-tier",
                    "training_ablations": trials,
                    "suppressed": "|".join(blocked),
                    "base_net_pct": original,
                    "filtered_net_pct": filtered,
                    "delta_pp": filtered - original,
                    "base_drawdown_pct": base_dd,
                    "filtered_drawdown_pct": dd,
                    "base_fills": len(base.trades),
                    "filtered_fills": len(gated.trades),
                }
            )
    return pd.DataFrame(rows)


if __name__ == "__main__":
    evaluate(pd.read_csv(SOURCE)).to_csv(sys.stdout, index=False, float_format="%.8f")
