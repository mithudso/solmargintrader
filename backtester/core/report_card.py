"""The per-strategy report card: six reporting lines, and an honest verdict.

A published audit of 91 LLM-trading papers proposed a six-line reporting minimum, and the
repository's research plan sets a standard test protocol. This module makes both a single
object that cannot be filled in half-way and called a pass:

1. the dated test window and the number of assets;
2. the model used, its training cutoff, and whether the test lies after it (for a rule
   no model touched, `llm_used: false` says so);
3. the cost model **and the breakeven cost at which the result vanishes**;
4. the number of strategies, prompts or configurations searched before this one;
5. a multiplicity-aware statistic at that count (the Deflated Sharpe);
6. a benchmark-relative or composition-matched null (buy-and-hold, cash, random entry).

`build_report_card` computes what it can from the series you give it and records what it
cannot as missing. `ReportCard.missing()` lists the unfilled lines, and `evaluate()` never
returns `pass` while any is empty, nor for an in-sample result. The pass rule is data
(`PassRule`), frozen into the card, so a verdict can be reproduced and a threshold cannot
be quietly relaxed after the result is known.

The default rule is the one proposed in `research/RESEARCH-PLAN.json`, still "proposed":
freeze your own per study, before looking. `evaluate` reports every criterion separately
as `pass`, `fail` or `unknown`; `unknown` is never rounded up to `pass`.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np

from .deflated_sharpe import DeflatedSharpeError, probabilistic_sharpe_ratio
from .leakage import model_cutoff_status
from .random_entry import random_entry_null
from .sharpe_tests import compare_to_hold
from .trial_ledger import EVIDENCE_LEVELS, LedgerError, TrialLedger, canonical_json, sharpe_moments

SCHEMA = "solmargintrader-report-card/v1"


class ReportCardError(ValueError):
    """The inputs cannot produce a meaningful report card."""


@dataclass(frozen=True)
class PassRule:
    """Thresholds a card is judged against. Freeze these before the data is scored.

    Defaults mirror the proposed rule in `research/RESEARCH-PLAN.json`.
    """

    min_exits: int = 30
    min_dsr: float = 0.95
    max_pbo: float = 0.5
    min_evidence_level: str = "out-of-sample"
    require_positive_lower_bound: bool = True
    require_beats_hold_return: bool = True
    require_positive_return: bool = True
    require_sharpe_difference_vs_hold: bool = False   # stricter; off by default
    max_random_entry_p: float | None = None           # e.g. 0.05 to require timing skill
    allow_training_overlap: bool = False              # an LLM test the model may have seen cannot pass

    def __post_init__(self) -> None:
        if self.min_evidence_level not in EVIDENCE_LEVELS:
            raise ReportCardError(f"min_evidence_level must be one of {EVIDENCE_LEVELS}")
        if not (0 < self.min_dsr < 1) or not (0 < self.max_pbo <= 1) or self.min_exits < 1:
            raise ReportCardError("min_dsr in (0,1), max_pbo in (0,1], min_exits >= 1")


def breakeven_cost_bps(gross_trade_returns: Sequence[float] | np.ndarray) -> float:
    """The round-trip cost, in bps, at which mean net return per trade is exactly zero.

    `gross_trade_returns` are fractional per-trade returns **before** costs. A strategy
    whose breakeven is below the venue's realistic round-trip cost has no edge to report:
    this is the number the short-horizon studies kept finding (a 13 bp round trip against
    about 0.6 bp of edge).
    """
    arr = np.asarray(gross_trade_returns, dtype="float64")
    if arr.ndim != 1 or arr.size < 1 or not np.all(np.isfinite(arr)):
        raise ReportCardError("gross_trade_returns must be a non-empty finite 1-D array")
    return float(arr.mean() * 1e4)


def _max_drawdown(returns: np.ndarray) -> float:
    equity = np.cumprod(1.0 + returns)
    peak = np.maximum.accumulate(np.concatenate(([1.0], equity)))[1:]
    return float(np.min(equity / peak - 1.0))


def _mean_lower_bound(values: np.ndarray, level: float, n_boot: int, seed: int) -> float:
    rng = np.random.default_rng(seed)
    draws = rng.choice(values, size=(n_boot, values.size), replace=True).mean(axis=1)
    return float(np.quantile(draws, 1.0 - level))


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass(frozen=True)
class ReportCard:
    strategy_id: str
    study: str
    generated_at: str
    evidence_level: str
    window: Mapping[str, Any]
    model: Mapping[str, Any]
    costs: Mapping[str, Any]
    search: Mapping[str, Any]
    multiplicity: Mapping[str, Any]
    nulls: Mapping[str, Any]
    performance: Mapping[str, Any]
    pass_rule: PassRule

    # ------------------------------------------------------------------ the six lines

    def missing(self) -> list[str]:
        """The reporting lines (1 to 6) that are empty. Empty list means all six are present."""
        gaps: list[str] = []
        w = self.window
        if not (w.get("start") and w.get("end") and w.get("n_assets")):
            gaps.append("1 window: start, end and number of assets")
        m = self.model
        if m.get("llm_used") is None or (
            m.get("llm_used") and not (m.get("name") and m.get("training_cutoff"))
        ):
            gaps.append("2 model: say whether an LLM was used; if so its name and training cutoff")
        elif m.get("llm_used") and m.get("test_vs_cutoff") == "unknown":
            gaps.append("2 model: whether the test lies after the model's training cutoff")
        if self.costs.get("breakeven_cost_bps") is None or not self.costs.get("scenario"):
            gaps.append("3 costs: cost scenario and breakeven cost")
        if self.search.get("n_trials_raw") is None:
            gaps.append("4 search: the number of configurations searched (needs a trial ledger)")
        if self.multiplicity.get("dsr") is None:
            gaps.append("5 multiplicity: a Deflated Sharpe at the searched count")
        if self.nulls.get("hold") is None:
            gaps.append("6 null: a comparison with buy-and-hold on the same bars")
        return gaps

    # ------------------------------------------------------------------ the verdict

    def evaluate(self) -> dict[str, Any]:
        """Judge the card against its frozen pass rule.

        Returns `{"overall", "criteria", "missing"}`. Overall is `describes_only` for an
        in-sample card (it cannot pass whatever its numbers), `incomplete` while a
        reporting line is missing or a criterion is unknown, `fail` if any criterion
        fails, and `pass` only when every criterion passes and nothing is missing.
        """
        rule = self.pass_rule
        crit: dict[str, dict[str, str]] = {}

        def put(name: str, ok: bool | None, detail: str) -> None:
            crit[name] = {"status": "unknown" if ok is None else ("pass" if ok else "fail"),
                          "detail": detail}

        perf, mult, nulls = self.performance, self.multiplicity, self.nulls
        n_exits = perf.get("n_trades")
        put("exits", None if n_exits is None else n_exits >= rule.min_exits,
            f"{n_exits} trades against a floor of {rule.min_exits}")
        if rule.require_positive_lower_bound:
            lb = perf.get("mean_trade_lower_bound_stress")
            put("lower_bound_stress", None if lb is None else lb > 0,
                f"lower {int(perf.get('ci_level', 0.95) * 100)}% bound of mean net return per "
                f"trade at the stress cost = {lb}")
        if rule.require_positive_return:
            tr = perf.get("total_return")
            put("positive_return", None if tr is None else tr > 0, f"total net return {tr}")
        if rule.require_beats_hold_return:
            hold = nulls.get("hold")
            ok = None if hold is None else hold["total_return_strategy"] > hold["total_return_benchmark"]
            put("beats_hold_return", ok, "strategy total return against buy-and-hold on the same bars")
        if rule.require_sharpe_difference_vs_hold:
            hold = nulls.get("hold")
            put("sharpe_vs_hold", None if hold is None else hold["verdict"] == "strategy_better",
                "Ledoit-Wolf test of the Sharpe difference against hold")
        dsr = mult.get("dsr")
        put("deflated_sharpe", None if dsr is None else dsr >= rule.min_dsr,
            f"DSR {dsr} against {rule.min_dsr} at {self.search.get('n_trials_effective')} trials")
        pbo = mult.get("pbo")
        put("pbo", None if pbo is None else pbo < rule.max_pbo, f"PBO {pbo} against {rule.max_pbo}")
        if rule.max_random_entry_p is not None:
            p = (nulls.get("random_entry") or {}).get("p_value")
            put("random_entry", None if p is None else p < rule.max_random_entry_p,
                f"random-entry p {p} against {rule.max_random_entry_p}")
        if self.model.get("llm_used"):
            status = self.model.get("test_vs_cutoff")
            put("model_cutoff", None if status in (None, "unknown")
                else (status == "after_cutoff" or rule.allow_training_overlap),
                f"test window is {status} the model's training cutoff")
        level_ok = EVIDENCE_LEVELS.index(self.evidence_level) >= EVIDENCE_LEVELS.index(
            rule.min_evidence_level)
        put("evidence_level", level_ok, f"{self.evidence_level} against a floor of "
            f"{rule.min_evidence_level}")

        gaps = self.missing()
        statuses = {c["status"] for c in crit.values()}
        if not level_ok:
            overall = "describes_only"
        elif "fail" in statuses:
            overall = "fail"
        elif gaps or "unknown" in statuses:
            overall = "incomplete"
        else:
            overall = "pass"
        return {"overall": overall, "criteria": crit, "missing": gaps}

    # ------------------------------------------------------------------ output

    def to_dict(self) -> dict[str, Any]:
        body: dict[str, Any] = {
            "schema": SCHEMA, "strategy_id": self.strategy_id, "study": self.study,
            "generated_at": self.generated_at, "evidence_level": self.evidence_level,
            "window": dict(self.window), "model": dict(self.model), "costs": dict(self.costs),
            "search": dict(self.search), "multiplicity": dict(self.multiplicity),
            "nulls": dict(self.nulls), "performance": dict(self.performance),
            "pass_rule": asdict(self.pass_rule),
        }
        body["verdict"] = self.evaluate()
        body["card_sha256"] = hashlib.sha256(
            canonical_json({k: v for k, v in body.items() if k != "verdict"}).encode()
        ).hexdigest()
        return body

    def write(self, path: str | Path) -> Path:
        out = Path(path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(self.to_dict(), sort_keys=True, indent=2, allow_nan=False) + "\n",
                       encoding="utf-8")
        return out

    def to_markdown(self) -> str:
        v = self.evaluate()
        w, c, s, m, n, p = (self.window, self.costs, self.search, self.multiplicity,
                            self.nulls, self.performance)
        hold = n.get("hold") or {}
        lines = [
            f"# Report card: {self.strategy_id}",
            "",
            f"Study `{self.study}` · evidence level **{self.evidence_level}** · "
            f"verdict **{v['overall']}** · generated {self.generated_at}",
            "",
            "## The six lines",
            "",
            f"1. **Window.** {w.get('start')} to {w.get('end')}, {w.get('n_assets')} asset(s), "
            f"{w.get('interval', 'interval not stated')}.",
            f"2. **Model.** {self._model_line()}",
            f"3. **Costs.** {c.get('scenario')}. **Breakeven cost: {_fmt(c.get('breakeven_cost_bps'))} bps "
            f"per round trip** (the cost at which mean net return per trade is zero).",
            f"4. **Search.** {_fmt(s.get('n_trials_raw'))} configurations counted, "
            f"{_fmt(s.get('n_trials_effective'))} effective.",
            f"5. **Multiplicity.** Deflated Sharpe {_fmt(m.get('dsr'))} "
            f"(benchmark Sharpe per bar {_fmt(m.get('benchmark_sharpe'))}); PSR against zero "
            f"{_fmt(m.get('psr_vs_zero'))}; PBO {_fmt(m.get('pbo'))}.",
            f"6. **Null.** Against buy-and-hold: {hold.get('verdict', 'not run')} "
            f"(Ledoit-Wolf p {_fmt((hold.get('ledoit_wolf') or {}).get('p_value'))}); strategy "
            f"{_pct(hold.get('total_return_strategy'))} vs hold {_pct(hold.get('total_return_benchmark'))}; "
            f"random-entry p {_fmt((n.get('random_entry') or {}).get('p_value'))}.",
            "",
            "## Performance (net of the modelled costs)",
            "",
            f"- Bars {p.get('n_obs')}; trades {p.get('n_trades')}; total return {_pct(p.get('total_return'))}; "
            f"max drawdown {_pct(p.get('max_drawdown'))}.",
            f"- Sharpe per bar {_fmt(p.get('sharpe_per_bar'))}"
            + (f"; annualised {_fmt(p.get('sharpe_annual'))}." if p.get("sharpe_annual") is not None else "."),
            f"- Lower bound of mean net return per trade at the stress cost: "
            f"{_fmt(p.get('mean_trade_lower_bound_stress'))}.",
            "",
            "## Criteria",
            "",
        ]
        for name, item in v["criteria"].items():
            lines.append(f"- `{name}`: **{item['status']}**, {item['detail']}")
        if v["missing"]:
            lines += ["", "## Missing reporting lines", ""] + [f"- {g}" for g in v["missing"]]
        lines += ["", "Educational research output, not financial advice. A pass here is a statement "
                  "about this sample, not a forecast.", ""]
        return "\n".join(lines)

    def _model_line(self) -> str:
        m = self.model
        if m.get("llm_used") is False:
            return "No language model touched this rule."
        if m.get("llm_used") is None:
            return "Not stated."
        return (f"{m.get('name')}, training cutoff {m.get('training_cutoff')}; test window is "
                f"{m.get('test_vs_cutoff')}.")


def _fmt(x: Any) -> str:
    if x is None:
        return "n/a"
    if isinstance(x, float):
        return f"{x:.4g}"
    return str(x)


def _pct(x: Any) -> str:
    return "n/a" if x is None else f"{x * 100:.2f}%"


def build_report_card(
    *,
    strategy_id: str,
    study: str,
    evidence_level: str,
    window: Mapping[str, Any],
    cost_scenario: str,
    strategy_returns: Sequence[float] | np.ndarray,
    benchmark_returns: Sequence[float] | np.ndarray,
    trade_returns_gross: Sequence[float] | np.ndarray,
    trade_returns_net_stress: Sequence[float] | np.ndarray | None = None,
    positions: Sequence[float] | np.ndarray | None = None,
    asset_returns: Sequence[float] | np.ndarray | None = None,
    cost_per_trade: float = 0.0,
    ledger: TrialLedger | None = None,
    pbo: float | None = None,
    model: Mapping[str, Any] | None = None,
    periods_per_year: float | None = None,
    pass_rule: PassRule | None = None,
    n_boot: int = 2000,
    seed: int = 0,
    ci_level: float = 0.95,
    clock: Any = _now,
) -> ReportCard:
    """Compute a report card from a strategy's per-bar net returns and its benchmark.

    `strategy_returns` and `benchmark_returns` are per-bar simple returns on the same bars,
    the strategy's **net of costs**. `trade_returns_gross` are per-trade returns before
    costs (for the breakeven cost); `trade_returns_net_stress` are per-trade returns after
    the stress cost, for the lower bound. `positions` and `asset_returns` (per-bar position
    held and the asset's bar return) switch on the random-entry null. `model` is `None`
    for a rule no LLM touched, else `{name, training_cutoff, test_start}` (timestamps in
    one unit). `ledger` supplies the search count and the Deflated Sharpe.
    """
    if evidence_level not in EVIDENCE_LEVELS:
        raise ReportCardError(f"evidence_level must be one of {EVIDENCE_LEVELS}")
    strat = np.asarray(strategy_returns, dtype="float64")
    bench = np.asarray(benchmark_returns, dtype="float64")
    gross = np.asarray(trade_returns_gross, dtype="float64")
    if strat.shape != bench.shape or strat.ndim != 1:
        raise ReportCardError("strategy and benchmark returns must be 1-D and the same length")
    if gross.size < 1:
        raise ReportCardError("no trades: a strategy with no trades has no report card")

    assets = window.get("assets")
    n_assets = len(assets) if assets else (1 if window.get("asset") else None)
    win = {**window, "n_assets": window.get("n_assets", n_assets)}

    if model is None:
        model_block: dict[str, Any] = {"llm_used": False}
    else:
        model_block = {"llm_used": True, "name": model.get("name"),
                       "training_cutoff": model.get("training_cutoff"),
                       "test_start": model.get("test_start"),
                       "test_vs_cutoff": (
                           model_cutoff_status(float(model["test_start"]), float(model["training_cutoff"]))
                           if model.get("test_start") is not None
                           and model.get("training_cutoff") is not None else "unknown")}

    net = np.asarray(
        trade_returns_net_stress if trade_returns_net_stress is not None else [], dtype="float64")
    lower = _mean_lower_bound(net, ci_level, n_boot, seed) if net.size >= 2 else None

    mom = sharpe_moments(strat)
    sr = float(mom["sharpe"])
    psr0 = probabilistic_sharpe_ratio(sr, int(mom["n_obs"]), skew=float(mom["skew"]),
                                      kurtosis=float(mom["kurtosis"]))
    search: dict[str, Any] = {"n_trials_raw": None, "n_trials_effective": None, "ledger": None}
    mult: dict[str, Any] = {"psr_vs_zero": psr0, "dsr": None, "benchmark_sharpe": None, "pbo": pbo}
    if ledger is not None:
        summ = ledger.summary()
        search = {"n_trials_raw": summ["raw_trials"], "n_trials_effective": summ["effective_trials"],
                  "ledger": str(ledger.path),
                  "ledger_head_hash": ledger.head_hash, "ledger_entries": ledger.n_entries}
        try:
            dsr = ledger.deflate(sr, int(mom["n_obs"]), skew=float(mom["skew"]),
                                 kurtosis=float(mom["kurtosis"]))
            mult["dsr"] = dsr.deflated_sharpe
            mult["benchmark_sharpe"] = dsr.benchmark_sharpe
        except (DeflatedSharpeError, LedgerError) as exc:
            # Fewer than two counted trials (or all one stream): show the gap with its reason.
            mult["dsr_unavailable"] = str(exc)

    hold = compare_to_hold(strat, bench, periods_per_year=periods_per_year, n_boot=n_boot, seed=seed)
    nulls: dict[str, Any] = {"hold": hold.to_dict(), "random_entry": None,
                             "cash": {"total_return": 0.0}}
    if positions is not None:
        if asset_returns is None:
            raise ReportCardError("positions need asset_returns for the random-entry null")
        nulls["random_entry"] = random_entry_null(
            np.asarray(asset_returns, dtype="float64"), np.asarray(positions, dtype="float64"),
            cost_per_trade=cost_per_trade, n_sim=max(500, min(n_boot, 5000)), seed=seed).to_dict()

    perf = {
        "n_obs": int(strat.size), "n_trades": int(gross.size),
        "total_return": float(np.prod(1.0 + strat) - 1.0),
        "max_drawdown": _max_drawdown(strat), "sharpe_per_bar": sr,
        "sharpe_annual": sr * math.sqrt(periods_per_year) if periods_per_year else None,
        "mean_trade_lower_bound_stress": lower, "ci_level": ci_level,
    }
    return ReportCard(
        strategy_id=strategy_id, study=study, generated_at=clock(), evidence_level=evidence_level,
        window=win, model=model_block,
        costs={"scenario": cost_scenario, "breakeven_cost_bps": breakeven_cost_bps(gross),
               "cost_per_trade": cost_per_trade},
        search=search, multiplicity=mult, nulls=nulls, performance=perf,
        pass_rule=pass_rule or PassRule(),
    )
