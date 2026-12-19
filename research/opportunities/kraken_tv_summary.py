"""Aggregate completed paired replays, including inactive and flagged accounts."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from .kraken_tv_study import MODELS


def rank_development(paired: pd.DataFrame) -> pd.Series:
    """Rank by the typical market's worse maker outcome, using early returns only."""
    early = paired[(paired.window == "development") & (paired.eligible == 1)]
    returns = early.pivot(
        index=["id", "coin"], columns="model", values="ret_pct"
    ).reindex(columns=["maker", "stress"])
    worst = returns.dropna().min(axis=1)
    stats = worst.groupby(level="id").agg(["size", "median"])
    return stats.loc[stats["size"] == 10, "median"].sort_values(
        ascending=False, kind="stable"
    )


def summarize(folder: Path) -> dict:
    ledger = pd.read_csv(folder / "coverage.csv", keep_default_na=False)
    rows = pd.read_csv(folder / "accounts.csv", keep_default_na=False)
    keys = ["id", "coin"]
    if (
        rows.duplicated(keys + ["window", "model"]).any()
        or ledger.duplicated(keys).any()
    ):
        raise ValueError("nonunique replay key")
    observed = ledger[ledger.reason.eq("")]
    measured = rows.merge(observed, on=keys, validate="many_to_one")
    if (
        len(measured) != len(rows)
        or not rows.model.isin(MODELS).all()
        or not rows.window.isin(["development", "evaluation"]).all()
        or len(rows) != 8 * len(observed)
        or (rows.groupby(keys).size() != 8).any()
    ):
        raise ValueError("incomplete account coverage")
    if not np.allclose(
        measured.equity, measured.cash + measured.inventory, atol=1e-6, rtol=0
    ):
        raise ValueError("equity mismatch")
    if not np.allclose(
        measured.gross_pct - measured.ret_pct, measured.fees / 25, atol=1e-8, rtol=0
    ):
        raise ValueError("fees do not reconcile")
    measured = measured[measured.kind != "control"].copy()
    measured["profitable"] = measured.ret_pct > 0
    measured["beats_both"] = measured.profitable & (
        measured.ret_pct > measured.hold_pct
    )
    measured["fee_flip"] = (measured.nofee_pct > 0) & ~measured.profitable
    measured["qualifies"] = measured.beats_both & (measured.eligible == 1)
    measured["risk_pass"] = measured.qualifies & (measured.max_dd_pct <= 25)
    recent = measured[measured.window == "evaluation"]
    screened = recent[recent.eligible == 1]
    # Keep a constant set when comparing execution methods.
    common = screened.groupby(keys).filter(lambda r: len(r) == len(MODELS))
    stats = []
    for label, panel in (("all", recent), ("screened", screened), ("matched", common)):
        for m in MODELS:
            g = panel[panel.model == m]
            stats.append(
                {
                    "group": label,
                    "model": m,
                    "n": len(g),
                    "traded": int((g.fills > 0).sum()),
                    "positive": int(g.profitable.sum()),
                    "beats_both": int(g.beats_both.sum()),
                    "fee_flip": int(g.fee_flip.sum()),
                    "median_pct": float(g.ret_pct.median()),
                    "median_fees": float(g.fees.median()),
                    "median_drag_pp": float(g.drag_pp.median()),
                    "median_fills": float(g.fills.median()),
                }
            )
    counts = []
    for basis, g in ledger[ledger.kind != "control"].groupby("basis"):
        success = g[g.reason == ""]
        counts.append(
            {
                "basis": basis,
                "records": g.id.nunique(),
                "tested": success.id.nunique(),
                "all_ten": int((success.groupby("id").size() == 10).sum()),
                "markets": len(success),
            }
        )
    paired = measured[measured.model.isin(["maker", "stress"])]
    proof = paired.groupby(keys).agg(
        positive=("profitable", "all"),
        qualifies=("qualifies", "all"),
        risk_pass=("risk_pass", "all"),
        worst_dd=("max_dd_pct", "max"),
        observations=("model", "size"),
    )
    if not (proof.observations == 4).all():
        raise ValueError("maker comparison requires both windows and both models")
    breadth = proof.groupby(level="id").agg(
        coins=("qualifies", "size"),
        positive_markets=("positive", "sum"),
        beat_markets=("qualifies", "sum"),
        risk_markets=("risk_pass", "sum"),
    )
    per = (
        paired.groupby(["id", "window", "model"])
        .ret_pct.median()
        .unstack(["window", "model"])
    )
    per.columns = [f"{w}_{m}_pct" for w, m in per.columns]
    label = measured.drop_duplicates("id").set_index("id")[
        ["kind", "basis", "title", "flag", "url"]
    ]
    table = breadth.join(per).join(label)
    table["distinct_rules"] = paired.groupby("id").rule.nunique()
    comparable = table.index[table.distinct_rules == 1]
    ranking = rank_development(paired[paired.id.isin(comparable)])
    table["early_score_pct"] = ranking
    table["early_rank"] = pd.Series(
        range(1, 1 + len(ranking)), index=ranking.index, dtype="Int64"
    )
    table["screen_pass"] = (
        (table.coins == 10) & (table.risk_markets >= 6) & (table.distinct_rules == 1)
    )
    table = table.sort_values(
        ["screen_pass", "risk_markets", "beat_markets", "evaluation_stress_pct"],
        ascending=False,
    )
    table.to_csv(folder / "breadth.csv")
    maker = common[common.model == "maker"].set_index(keys)
    taker = common[common.model == "taker"].set_index(keys).reindex(maker.index)
    rates = pd.to_numeric(maker.limit_at_taker_pct)
    if len(rates) and not np.isfinite(rates).all():
        raise ValueError("missing maker fee control")
    converted = maker.profitable & ~taker.profitable
    summary = {
        "ranked_on_development": len(ranking),
        "early_pick": ranking.index[0] if len(ranking) else None,
        "matched_rules": common.id.nunique(),
        "maker_positive_taker_not": int(converted.sum()),
        "taker_positive_maker_not": int((taker.profitable & ~maker.profitable).sum()),
        "converted_needing_lower_rate": int((converted & (rates <= 0)).sum()),
        "converted_profitable_at_taker_rate": int((converted & (rates > 0)).sum()),
        "maker_fee_advantage_median_pp": float((maker.ret_pct - rates).median())
        if len(rates)
        else None,
        "accounts": len(rows),
        "benchmarks": len(rows) - len(measured),
        "rules": measured.id.nunique(),
        "strategies": measured[measured.kind == "strategy"].id.nunique(),
        "indicators": measured[measured.kind == "indicator"].id.nunique(),
        "markets": measured.groupby(keys).ngroups,
        "flagged": measured[measured.flag != ""].id.nunique(),
        "no_fills": int((measured.groupby(keys).fills.sum() == 0).sum()),
        "breadth_pass": int(table.screen_pass.sum()),
        "breadth_without_dd": int(
            (
                (table.coins == 10)
                & (table.beat_markets >= 6)
                & (table.distinct_rules == 1)
            ).sum()
        ),
        "coverage": counts,
        "evaluation": stats,
    }
    (folder / "summary.json").write_text(
        json.dumps(summary, indent=2, allow_nan=False) + "\n"
    )
    return summary
