"""One study: generate, discover, shortlist, validate (one bit), open the holdout once, judge.

Data split, chronological: discovery 60%, validation 20%, holdout 20% (the plan's
selection split). Discovery runs CPCV (8 blocks, k=2) at base and stress cost and is
the only data selection may read. Validation returns one bit per shortlisted
candidate. The holdout is opened once, by receipt, for the single finalist.

Verdicts: `promoted to paper-forward` (never to money), `no promotion (evidence
against)`, `undecidable (...)`, or `no promotion (nothing survived discovery)`.
"""
from __future__ import annotations

import itertools
import json
import math
from pathlib import Path
from typing import Any

import numpy as np

from backtester.core.cpcv import pbo_cscv
from backtester.core.data import CsvLoader, checksum_frame, frame_to_arrays
from backtester.core.deflated_sharpe import (
    DeflatedSharpeError,
    deflated_sharpe_ratio,
    probabilistic_sharpe_ratio,
    trial_sharpe_variance,
)
from backtester.core.types import INTERVAL_SECONDS, periods_per_year

from . import evaluate as ev
from .global_ledger import global_stats, mirror, open_global
from .ledger import LedgerError, TrialLedger, spent_holdouts
from .space import SPACE, complexity, describe, make, sample, spec_id

DISCLAIMER = "Research output, not investment advice; simulation only. Leverage can lose more than the stake."

PASS_RULE = {
    "cost": "stress",
    "min_exits": 30,
    "trade_lower_bound": "one-sided 95% bootstrap lower bound on mean net return per round trip > 0",
    "beats": ["cash", "buy_and_hold"],
    "min_dsr": 0.95,
    "max_pbo": 0.5,
    "min_random_entry_percentile": 0.95,
    "source": "research/RESEARCH-PLAN.json standard_test_protocol (default_pass_rule_proposed), frozen per study",
}


def load(path: str | Path, asset: str, interval: str, start: str | None = None,
         end: str | None = None, run: str = "longest") -> tuple[dict[str, np.ndarray], str]:
    """Bars as engine arrays, restricted to one gap-free stretch.

    The engine refuses gapped bars rather than guess across a hole (DI-12), and
    filling a gap would invent prices. A study uses the longest gap-free stretch;
    the forward tester uses the latest one, because it must reach the newest bar.
    The checksum covers exactly the bars used.
    """
    frame = CsvLoader(path, allow_gaps=True).load(asset, start, end, interval)
    step = INTERVAL_SECONDS[interval]
    ts = frame["timestamp"].to_numpy(dtype="int64")
    breaks = np.flatnonzero(np.diff(ts) != step) + 1
    edges = np.concatenate([[0], breaks, [ts.size]])
    runs = list(itertools.pairwise(edges))
    lo, hi = runs[-1] if run == "latest" else max(runs, key=lambda r: r[1] - r[0])
    frame = frame.iloc[int(lo):int(hi)].reset_index(drop=True)
    return frame_to_arrays(frame), checksum_frame(frame)


def splits(n: int, shares: tuple[float, float, float] = (0.6, 0.2, 0.2)) -> tuple[int, int]:
    d = int(n * shares[0])
    v = int(n * (shares[0] + shares[1]))
    return d, v


def build_contract(args: dict[str, Any], arrays: dict[str, np.ndarray], checksum: str) -> dict[str, Any]:
    n = len(arrays["close"])
    d, v = splits(n)
    if args["stress_bps"] < args["fee_bps"] + args["slippage_bps"]:
        raise ValueError("stress cost per fill must be at least the base fee plus slippage")
    return {
        "asset": args["asset"], "interval": args["interval"], "data": Path(args["data"]).name,
        "data_checksum": checksum, "bars": n, "first_ts": int(arrays["ts"][0]), "last_ts": int(arrays["ts"][-1]),
        "discovery": [0, d], "validation": [d, v], "holdout": [v, n],
        "holdout_ts": [int(arrays["ts"][v]), int(arrays["ts"][-1])],
        "costs": {"base": [args["fee_bps"], args["slippage_bps"]], "stress": [args["stress_bps"], 0.0]},
        "cpcv": {"n_groups": 8, "k_test": 2, "min_trades": 10},
        "budget": args["budget"], "seed": args["seed"], "families": list(args["families"]),
        "gate_share": args["gate_share"], "shortlist": 3, "pass_rule": PASS_RULE,
        "generator": "uniform random search over research.lab.space.SPACE",
    }


def _clean(d: dict[str, Any]) -> dict[str, Any]:
    return {k: (None if isinstance(v, float) and not math.isfinite(v) else v)
            for k, v in d.items() if not k.startswith("_")}


def run_study(args: dict[str, Any]) -> dict[str, Any]:
    arrays, checksum = load(args["data"], args["asset"], args["interval"], args.get("start"), args.get("end"))
    contract = build_contract(args, arrays, checksum)
    ledger = TrialLedger(args["out"])
    if not ledger.events:
        root = args.get("ledger_root") or str(Path(args["out"]).parent)
        for spent in spent_holdouts(root, contract["asset"], contract["interval"]):
            if contract["first_ts"] <= spent[1] and spent[0] <= contract["last_ts"]:
                raise LedgerError(
                    f"bars {spent[0]}..{spent[1]} are a spent holdout of an earlier {contract['asset']} "
                    f"{contract['interval']} study; a new study must use data outside it (--start/--end)")
    digest = ledger.open(contract)
    closed = [e for e in ledger.events if e["event"] in ("holdout_result", "study_closed")]
    if ledger.holdout_opened() or closed:
        # A rerun would repeat validation looks or try to reopen the holdout; both
        # are selection on data the study already used.
        return {"status": "closed", "contract": digest,
                "note": "this study is closed; start a new study (new --out) on new data",
                "verdict": (closed[-1].get("verdict") if closed else "holdout opened without a result")}

    base = ev.config(args["interval"], *contract["costs"]["base"])
    stress = ev.config(args["interval"], *contract["costs"]["stress"])
    d_end, v_end = contract["discovery"][1], contract["validation"][1]
    cp = contract["cpcv"]

    # 1. Generate and admit. Every candidate enters the ledger before it is scored.
    rng = np.random.default_rng(args["seed"])
    families = tuple(args["families"])
    specs: dict[str, dict[str, Any]] = {}
    attempts = 0
    while len(ledger.admitted()) < args["budget"] and attempts < args["budget"] * 20:
        attempts += 1
        spec = sample(rng, families, args["gate_share"])
        tid = spec_id(spec)
        if ledger.admit(tid, spec, args["budget"]):
            specs[tid] = spec
    for event in ledger.events:   # resume: score admitted specs not yet recorded
        if event["event"] == "admit":
            specs.setdefault(event["id"], event["spec"])

    # 2. Discovery: CPCV at base and stress cost.
    done = {t["id"]: t for t in ledger.trials()}
    blocks: dict[str, dict[int, np.ndarray]] = {}
    for tid, spec in specs.items():
        if tid in done:
            continue
        b = ev.discovery(make(spec), tid, arrays, d_end, base, cp["n_groups"], cp["k_test"], cp["min_trades"])
        s = ev.discovery(make(spec), tid, arrays, d_end, stress, cp["n_groups"], cp["k_test"], cp["min_trades"])
        if s["_blocks"]:
            blocks[tid] = s["_blocks"]
        record = {"spec": spec, "label": describe(spec), "complexity": complexity(spec),
                  "base": _clean(b), "stress": _clean(s)}
        ledger.record(tid, record)
        done[tid] = {"id": tid, **record}

    trials = list(done.values())
    # 3. Shortlist on discovery only: lower tail of block Sharpes at STRESS cost,
    #    ties to the simpler candidate. At most three (OP-09).
    eligible = [t for t in trials if not t["stress"]["insufficient"]
                and (t["stress"]["lower_tail"] or float("-inf")) > 0
                and (t["stress"]["median_sharpe"] or float("-inf")) > 0]
    eligible.sort(key=lambda t: (-t["stress"]["lower_tail"], t["complexity"]))
    shortlist = eligible[:contract["shortlist"]]

    stats_common = _search_stats(trials, blocks, args, contract)
    if not shortlist:
        result = {"verdict": "no promotion (nothing survived discovery)", "finalist": None,
                  "search": stats_common}
        return _finish(ledger, digest, contract, trials, result, args)

    # 4. Validation: one bit per shortlisted candidate (OP-07).
    finalist = None
    for t in shortlist:
        seg = ev.run_segment(make(t["spec"]), arrays, d_end, v_end, stress)
        bh = ev.buy_and_hold(arrays, d_end, v_end, stress)
        bit = bool(seg.usable and seg.exits >= 1 and np.mean(seg.episodes) > 0
                   and seg.total_return > max(0.0, bh.total_return))
        ledger.look(t["id"], "validation", bit)
        if bit and finalist is None:
            finalist = t
    if finalist is None:
        result = {"verdict": "no promotion (no shortlisted candidate passed validation)",
                  "finalist": None, "search": stats_common, "shortlist": [t["label"] for t in shortlist]}
        return _finish(ledger, digest, contract, trials, result, args)

    # 5. Holdout: receipt first, then one evaluation.
    ledger.open_holdout(finalist["id"])
    holdout = judge(finalist, arrays, contract, stress, base, trials, args, stats_common)
    holdout["shortlist"] = [t["label"] for t in shortlist]
    return _finish(ledger, digest, contract, trials, holdout, args)


def _search_stats(trials, blocks, args, contract) -> dict[str, Any]:
    pbo = {"pbo": float("nan")}
    members: dict[str, list[np.ndarray]] = {}
    # After a crash and resume only newly scored trials have blocks in memory; a PBO
    # over that subset would misdescribe the search, so it is withheld.
    if len(blocks) >= 2 and len(blocks) == len(trials):
        # Blocks shared by most candidates; candidates missing one are left out of PBO
        # (they still count as trials). PBO needs at least four shared blocks.
        counts: dict[int, int] = {}
        for per in blocks.values():
            for idx in per:
                counts[idx] = counts.get(idx, 0) + 1
        common = sorted(i for i, c in counts.items() if c >= 0.8 * len(blocks))
        members = {tid: [per[i] for i in common] for tid, per in blocks.items() if all(i in per for i in common)}
        if len(common) >= 4 and len(members) >= 2:
            pbo = pbo_cscv(members)
        else:
            members = {}
    root = args.get("ledger_root") or str(Path(args["out"]).parent)
    # N and the trial-Sharpe variance come from the one core trial ledger, so the two
    # numbers the Deflated Sharpe needs describe the same set of trials. This study's own
    # trials are in it once the study closes; until then `max` keeps N from dipping.
    core = open_global(root, contract["asset"], contract["interval"])
    for t in trials:        # this study's own trials belong in the pool it is deflated against
        mirror(core, contract, t["id"], t["spec"], t)
    pool = global_stats(root, contract["asset"], contract["interval"])
    n_global = max(pool["n_total"], len(trials))
    per_period = [t["stress"]["per_period_median"] for t in trials]
    finite = [x for x in per_period if x is not None and math.isfinite(x)]
    study_variance = trial_sharpe_variance(finite) if len(finite) >= 2 else float("nan")
    return {
        "trials_study": len(trials),
        "trials_global": n_global,
        "trials_global_source": pool["path"],
        "trials_global_head_hash": pool["head_hash"],
        "trials_global_entries": pool["n_entries"],
        "pbo": float(pbo.get("pbo", float("nan"))),
        "pbo_members": sorted(members),
        "trial_variance": pool["variance"] if pool["scored"] >= 2 and math.isfinite(pool["variance"])
        else study_variance,
        "trial_variance_study": study_variance,
        "per_period_sharpes": finite,
        "positive_stress_median": sum(1 for x in finite if x > 0),
    }


def judge(finalist, arrays, contract, stress, base, trials, args, search) -> dict[str, Any]:
    """The pass rule at stress cost on the holdout, with the OP-05/OP-10 companions."""
    h0, h1 = contract["holdout"]
    make_f = make(finalist["spec"])
    seg = ev.run_segment(make_f, arrays, h0, h1, stress)
    seg_base = ev.run_segment(make_f, arrays, h0, h1, base)
    bh = ev.buy_and_hold(arrays, h0, h1, stress)
    warm = int(make_f().warmup_bars())
    null = ev.random_entry_null(arrays, seg, warm, stress, draws=args.get("null_draws", 200), seed=args["seed"])
    pct = float(np.mean(null < seg.total_return)) if null.size else float("nan")
    lb = ev.bootstrap_mean_lower(seg.episodes, seed=args["seed"])
    block = max(5, round(np.mean(seg.lengths))) if seg.lengths else 5
    paired = ev.paired_difference(seg.returns, bh.returns, block=block, seed=args["seed"])

    n_obs = int(seg.returns.size)
    sr = ev.per_period_sharpe(seg.returns)
    r = seg.returns
    skew = float(((r - r.mean()) ** 3).mean() / (r.std() ** 3)) if r.std() > 0 else 0.0
    kurt = float(((r - r.mean()) ** 4).mean() / (r.std() ** 4)) if r.std() > 0 else 3.0
    try:
        dsr = deflated_sharpe_ratio(sr, n_obs, float(max(2, search["trials_global"])),
                                    float(search["trial_variance"]), skew=skew, kurtosis=kurt).deflated_sharpe
    except (DeflatedSharpeError, ValueError):
        dsr = float("nan")
    try:
        psr = probabilistic_sharpe_ratio(sr, n_obs, skew=skew, kurtosis=kurt) if math.isfinite(sr) else float("nan")
    except (DeflatedSharpeError, ValueError):
        # The holdout is already spent; a statistic that cannot be computed is recorded
        # as missing rather than aborting before the result is written.
        psr = float("nan")
    cp = contract["cpcv"]
    path_bars = contract["discovery"][1] * cp["k_test"] // cp["n_groups"]
    shrunk = ev.james_stein(np.array(search["per_period_sharpes"]), finalist["stress"]["per_period_median"], path_bars)
    ppy = periods_per_year(contract["interval"])

    checks = {
        "exits": seg.exits >= PASS_RULE["min_exits"],
        "trade_lower_bound": math.isfinite(lb) and lb > 0,
        "beats_cash": seg.total_return > 0,
        "beats_buy_and_hold": seg.total_return > bh.total_return,
        "dsr": math.isfinite(dsr) and dsr >= PASS_RULE["min_dsr"],
        # A PBO that left the finalist out does not describe the choice that was made.
        "pbo": math.isfinite(search["pbo"]) and search["pbo"] < PASS_RULE["max_pbo"]
        and finalist["id"] in search.get("pbo_members", []),
        "random_entry": math.isfinite(pct) and pct >= PASS_RULE["min_random_entry_percentile"],
    }
    if all(checks.values()):
        verdict = "promoted to paper-forward"
    elif not checks["exits"]:
        failing = [k for k, ok in checks.items() if not ok and k != "exits"]
        verdict = (f"undecidable (only {seg.exits} exits; the rule needs {PASS_RULE['min_exits']})"
                   + (f"; point estimates also fail: {', '.join(failing)}" if failing else ""))
    elif math.isfinite(paired["mde"]) and abs(paired["mean"]) < paired["mde"] and paired["lo"] < 0 < paired["hi"] \
            and checks["trade_lower_bound"]:
        verdict = "undecidable (underpowered: MDE > observed gap to buy-and-hold)"
    else:
        verdict = "no promotion (evidence against: " + ", ".join(k for k, ok in checks.items() if not ok) + ")"
    return {
        "verdict": verdict,
        "finalist": {"id": finalist["id"], "label": finalist["label"], "spec": finalist["spec"],
                     "complexity": finalist["complexity"]},
        "checks": checks,
        "holdout": {
            "bars": n_obs, "exits": seg.exits, "return_stress": seg.total_return,
            "return_base": seg_base.total_return, "buy_and_hold_stress": bh.total_return,
            "mean_trade": float(np.mean(seg.episodes)) if seg.episodes else float("nan"),
            "mean_trade_lower95": lb, "sharpe_annual": sr * math.sqrt(ppy) if math.isfinite(sr) else float("nan"),
            "psr": psr, "dsr": dsr, "random_entry_percentile": pct, "random_entry_draws": int(null.size),
            "paired_vs_buy_and_hold": paired, "mean_bars_held": float(np.mean(seg.lengths)) if seg.lengths else float("nan"),
        },
        "discovery": {"stress": finalist["stress"], "base": finalist["base"],
                      "shrunk_per_period_sharpe": shrunk},
        "search": {k: v for k, v in search.items() if k != "per_period_sharpes"},
    }


def _finish(ledger, digest, contract, trials, result, args) -> dict[str, Any]:
    summary = {"contract": digest, "asset": contract["asset"], "interval": contract["interval"],
               "disclaimer": DISCLAIMER, **result}
    if "search" in summary:
        summary["search"] = {k: v for k, v in summary["search"].items() if k != "per_period_sharpes"}
    summary["validation_looks"] = ledger.looks()
    ledger._append({"event": "holdout_result" if ledger.holdout_opened() else "study_closed", **_jsonable(summary)})
    out = Path(args["out"])
    (out / "summary.json").write_text(json.dumps(_jsonable(summary), indent=2, sort_keys=True) + "\n")
    (out / "report.md").write_text(render(summary, contract, trials))
    return summary


def _jsonable(value):
    if isinstance(value, dict):
        return {k: _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    if isinstance(value, (np.floating, float)):
        v = float(value)
        return v if math.isfinite(v) else None
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, np.bool_):
        return bool(value)
    return value


def _fmt(x, pct=False, digits=3):
    if x is None or (isinstance(x, float) and not math.isfinite(x)):
        return "n/a"
    return f"{x * 100:+.2f}%" if pct else f"{x:.{digits}f}"


def render(summary: dict[str, Any], contract: dict[str, Any], trials: list[dict[str, Any]]) -> str:
    s = summary.get("search", {})
    lines = [
        f"# Strategy lab study: {contract['asset']} {contract['interval']}",
        "",
        f"> {DISCLAIMER}",
        "",
        (f"**Verdict: {summary['verdict']}.** Evidence level: out-of-sample (one sealed holdout). "
        "A promotion here means the rule may start a frozen paper-forward test; it is not evidence for money."),
        "",
        (f"- Contract `{summary['contract'][:16]}`; data `{contract['data']}` checksum `{contract['data_checksum'][:16]}`, "
        f"{contract['bars']} bars; discovery/validation/holdout bars {contract['discovery']}, {contract['validation']}, {contract['holdout']}."),
        (f"- Costs per fill: base {contract['costs']['base'][0]} bps fee + {contract['costs']['base'][1]} bps slippage; "
        f"stress {contract['costs']['stress'][0]} bps. The pass rule is judged at stress cost."),
        (f"- Trials: {s.get('trials_study')} in this study, {s.get('trials_global')} across all lab studies on this asset and interval "
        f"(the deflated Sharpe uses the larger). Positive stress-cost CPCV median: {s.get('positive_stress_median')}. "
        f"PBO of the search: {_fmt(s.get('pbo'))}. Validation looks: {summary.get('validation_looks')}."),
        "",
    ]
    if summary.get("finalist"):
        f, h = summary["finalist"], summary["holdout"]
        lines += [
            f"## Finalist: `{f['label']}` (complexity {f['complexity']})",
            "",
            "| Check | Value | Pass |",
            "| --- | --- | --- |",
            f"| Exits on holdout (min {PASS_RULE['min_exits']}) | {h['exits']} | {summary['checks']['exits']} |",
            f"| Mean net per round trip, lower 95% | {_fmt(h['mean_trade'], True)}, {_fmt(h['mean_trade_lower95'], True)} | {summary['checks']['trade_lower_bound']} |",
            f"| Holdout return at stress (base) | {_fmt(h['return_stress'], True)} ({_fmt(h['return_base'], True)}) | {summary['checks']['beats_cash']} |",
            f"| Buy-and-hold at stress | {_fmt(h['buy_and_hold_stress'], True)} | {summary['checks']['beats_buy_and_hold']} |",
            f"| Deflated Sharpe (N={s.get('trials_global')}) | {_fmt(h['dsr'])} (PSR {_fmt(h['psr'])}) | {summary['checks']['dsr']} |",
            f"| PBO of the search | {_fmt(s.get('pbo'))} | {summary['checks']['pbo']} |",
            f"| Random-entry percentile ({h['random_entry_draws']} draws) | {_fmt(h['random_entry_percentile'])} | {summary['checks']['random_entry']} |",
            "",
            (f"Paired per-bar gap to buy-and-hold: mean {_fmt(h['paired_vs_buy_and_hold']['mean'], digits=6)}, "
            f"95% interval [{_fmt(h['paired_vs_buy_and_hold']['lo'], digits=6)}, {_fmt(h['paired_vs_buy_and_hold']['hi'], digits=6)}], "
            f"minimum detectable effect {_fmt(h['paired_vs_buy_and_hold']['mde'], digits=6)}."),
            (f"Discovery stress median path Sharpe {_fmt(summary['discovery']['stress']['median_sharpe'])}; "
            f"James-Stein shrunk per-period Sharpe {_fmt(summary['discovery']['shrunk_per_period_sharpe'], digits=4)} "
            f"against raw {_fmt(summary['discovery']['stress']['per_period_median'], digits=4)} (OP-05, single-source method)."),
            "",
        ]
    ranked = sorted(trials, key=lambda t: -(t["stress"]["lower_tail"] if t["stress"]["lower_tail"] is not None else -1e9))
    lines += ["## Every trial (discovery only, stress cost)", "",
              "| Candidate | Trades | Median path Sharpe | Q1 | Lower tail | Insufficient |",
              "| --- | --- | --- | --- | --- | --- |"]
    for t in ranked:
        st = t["stress"]
        lines.append(f"| `{t['label']}` | {st['trades']} | {_fmt(st['median_sharpe'])} | {_fmt(st['q1_sharpe'])} | "
                     f"{_fmt(st['lower_tail'])} | {st['insufficient']} |")
    lines += ["", ("Ranking above is in-sample to discovery and is not a forecast. Re-running this study on the same data "
              "is refused; the holdout is spent once opened."), ""]
    return "\n".join(lines)


DEFAULT_FAMILIES = tuple(SPACE)
