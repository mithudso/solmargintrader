"""Mechanical half of the /dso statistical-honesty passes, run over the CPCV result CSVs.

    python3 research/scripts/dso_audit.py                 # audit the cpcv_all25 exports
    python3 research/scripts/dso_audit.py --floor 30      # raise the evidence floor

This script implements four statistical checks from the deep-strategy optimizer:

    S2  multiple-testing burden  — how many configurations were searched, and does the
                                   best of them beat the expected maximum of that many
                                   trials rather than beating zero? Applies a Deflated
                                   Sharpe haircut (backtester.core.deflated_sharpe),
                                   discounting the proven bb_reversion/zscore duplicate.
    S3  evidence floor           — a result standing on too few trades is not evidence.
                                   Near-zero lower-quartile Sharpe describes weak path
                                   performance; it does not identify no-trade paths.
    S4  degeneracy               — nominally different strategies whose published results
                                   coincide are usually one strategy wearing several names,
                                   because some constraint binds on every bar. It compares
                                   outputs, never parameters. Note it screens on the CSVs'
                                   summary scalars rather than full equity curves, so a hit
                                   is a lead to confirm, not a verdict.
    S5  attribution              — compare ranks against the same eligible peers on every
                                   dataset. A swing calls for a transferability check.

**This flags, it does not fix.** Every hit is a claim to re-examine, and a few are
expected to be benign: two strategies can legitimately post the same rounded Sharpe. The
value is that a run cannot silently ship the ones that are not benign.

Findings never change the exit code: this is a report, not a gate. Turning it into a gate
would create an incentive to delete inconvenient strategies, which is the survivorship
bias the skill's own guardrails forbid. Exit 1 is reserved for not being able to read the
inputs at all.
"""

from __future__ import annotations

import argparse
import math
import re
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

# Same convention as research/scripts/sweep.py and research/perturb.py: running a script puts
# the script's own directory on sys.path, not the repo root.
REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from research.sweep import HORIZONS

from backtester.core.deflated_sharpe import (
    DeflatedSharpeError,
    deannualise,
    deflated_sharpe_ratio,
    effective_trials,
    expected_max_sharpe,
    trial_sharpe_variance,
)
from backtester.core.types import INTERVAL_SECONDS, periods_per_year

RESULTS = Path(__file__).resolve().parents[1] / "results"

# A near-zero first quartile describes performance; it does not identify how
# many paths traded. The tolerance accounts for CSV rounding only.
FLAT_TOL = 5e-4

# Columns whose agreement across strategies constitutes a degenerate twin. Deliberately
# the OUTPUTS, at the precision the CSV publishes.
RESULT_KEYS = ("median_sharpe", "median_return", "total_trades")


class AuditError(RuntimeError):
    """Raised when a result file cannot be read or lacks the columns to audit."""


def load(path: Path) -> pd.DataFrame:
    try:
        df = pd.read_csv(path)
    except (OSError, ValueError, pd.errors.ParserError) as exc:
        raise AuditError(f"could not read {path.name}: {exc}") from exc
    if "strategy" not in df.columns:
        raise AuditError(f"{path.name} has no 'strategy' column; nothing to audit")
    if df.empty:
        raise AuditError(f"{path.name} contains no trial rows")
    for key in ("strategy", "asset"):
        if key in df:
            labels = df[key].astype("string").str.strip()
            if labels.isna().any() or labels.eq("").any():
                raise AuditError(f"{path.name} contains an empty {key} identifier")
            df[key] = labels
    df["_file"] = str(path.relative_to(RESULTS)) if path.is_relative_to(RESULTS) else path.name
    return df


# `bb_reversion` is `zscore` up to a ddof convention: identical exposure on all 1,875
# BTC daily bars. Two names, one hypothesis, so the raw config count overstates the
# independent trials. See backtester/tests/test_strategy_duplication.py.
KNOWN_PAIR = ("bb_reversion", "zscore")
DEFAULT_FLOOR = 30

# The engine concatenates the returns from each choice of k usable blocks.
DEFAULT_GROUPS, DEFAULT_K = 8, 2

# Older single-market exports omit the asset. Use an explicitly labelled
# scenario for duration until a result carries a verified source binding.
DEFAULT_ASSET = "SOL"
DEFAULT_BARS = 1875


def bars_for(asset: str, interval: str, fallback: int) -> tuple[int, str]:
    """The current price cache cannot establish the sample in a past export."""
    return fallback, f"assumed --bars for {asset} {interval}, historical length unverified"


def _datasets(frames: dict[str, pd.DataFrame]):
    """Separate horizon presets even when they share the same bar interval."""
    for name, frame in frames.items():
        tokens = {t for t in Path(name).stem.lower().split("_") if re.fullmatch(r"[0-9]+[mhdw]", t)}
        fields = [key for key in ("horizon", "interval") if key in frame]
        if fields:
            frame = frame.assign(**{key: frame[key].astype("string").str.strip().str.lower() for key in fields})
        parts = frame.groupby(fields, dropna=False, sort=False) if fields else [((), frame)]
        for _, part in parts:
            labels = {key: str(part[key].iloc[0]) for key in fields}
            key = name + "".join(f" [{field}={value}]" for field, value in labels.items())
            intervals = set(tokens)
            if "horizon" in labels:
                intervals.add(HORIZONS.get(labels["horizon"], {}).get("interval"))
            if "interval" in labels:
                intervals.add(labels["interval"])
            # The legacy daily assumption applies only when no cadence was
            # supplied. Conflicting or unknown declarations cannot be ranked.
            if not intervals:
                yield key, "1d", part
            elif len(intervals) == 1 and intervals <= INTERVAL_SECONDS.keys():
                yield key, intervals.pop(), part
            else:
                yield key, None, part


def _path_capacity(bars: int, groups: int, k: int) -> tuple[int, int]:
    """Return possible blocks and the fewest elapsed returns in a k-block path."""
    size, remainder = divmod(bars, groups)
    # The engine needs three levels per block. Only the first remainder
    # blocks get an extra level. Each block loses one level to differencing.
    if size < 3:
        return (remainder, 2 * k) if size == 2 else (0, 0)
    return groups, k * (size - 1) + max(0, k - (groups - remainder))


def _measurements(frame: pd.DataFrame, *columns: str) -> pd.DataFrame:
    """Keep every trial, marking unusable measurements missing in a local copy."""
    cleaned = {}
    for key in columns:
        if key not in frame:
            continue
        values = pd.to_numeric(frame[key], errors="coerce")
        valid = np.isfinite(values) & ~frame[key].map(lambda x: isinstance(x, (bool, np.bool_)))
        if key in ("total_trades", "n_paths", "usable_blocks"):
            valid &= (values >= 0) & (values.mod(1) == 0)
        cleaned[key] = values.where(valid)
    return frame.assign(**cleaned)


def _blocks_for_paths(paths: float, groups: int, k: int) -> int | None:
    """Find the unique usable-block count for this many CPCV combinations."""
    if pd.isna(paths) or paths < 1:
        return None
    # C(n,k) increases strictly for n >= k. Older CSVs omit the block count.
    count = int(paths)
    low, high = k, min(groups, k + count - 1)
    while low <= high:
        n = (low + high) // 2
        # C(n,k) >= 2**min(k,n-k). Avoid constructing huge coefficients
        # when a malformed export or CLI argument already rules out a match.
        possible = count + 1 if min(k, n - k) >= count.bit_length() else math.comb(n, k)
        if possible > count:
            high = n - 1
        elif possible < count:
            low = n + 1
        else:
            return n
    return None


def _scores(frame: pd.DataFrame, groups: int, k: int, bars: int | None = None) -> pd.DataFrame:
    """A legacy export may omit counts. Supplied counts must agree."""
    df = _measurements(frame, "median_sharpe", "total_trades", "n_paths", "usable_blocks",
                       "n_groups", "k_test")
    if "median_sharpe" in df:
        for field, expected in (("n_groups", groups), ("k_test", k)):
            if field in df:
                df["median_sharpe"] = df["median_sharpe"].where(df[field].eq(expected))
        if "insufficient" in df:
            flag = df["insufficient"].astype("string").str.strip().str.lower()
            df["median_sharpe"] = df["median_sharpe"].where(flag.isin(["false", "0", "0.0"]))
        capacity = groups if bars is None else _path_capacity(bars, groups, k)[0]
        if capacity < k:
            df["median_sharpe"] = np.nan
        if "n_paths" in df:
            inferred = df["n_paths"].map(lambda n: _blocks_for_paths(n, groups, k))
            if "usable_blocks" not in df:
                df["usable_blocks"] = inferred
            df["median_sharpe"] = df["median_sharpe"].where(df["usable_blocks"].eq(inferred))
        if "usable_blocks" in df:
            df["median_sharpe"] = df["median_sharpe"].where(df["usable_blocks"].between(k, capacity))
    return df


def _eligible(df: pd.DataFrame, floor: int) -> pd.DataFrame:
    """Require an unambiguous, measured result for the verdict and rank screens."""
    if "total_trades" not in df or "median_sharpe" not in df:
        return df.iloc[:0]
    keys = ["asset", "strategy"] if "asset" in df else ["strategy"]
    unique = ~df.duplicated(keys, keep=False)
    return df[unique & df["total_trades"].ge(floor) & df["median_sharpe"].notna()]


def _confirmed_pair(name: str, df: pd.DataFrame) -> bool:
    """The exposure comparison covered daily BTC only. Check this export too."""
    if "1d" not in Path(name).stem.split("_") or "asset" not in df or not set(RESULT_KEYS) <= set(df):
        return False
    pair = df[(df["asset"] == "BTC") & df["strategy"].isin(KNOWN_PAIR)]
    if len(pair) != 2 or pair["strategy"].nunique() != 2:
        return False
    extras = ("n_paths", "usable_blocks", "q1_sharpe", "q3_sharpe", "frac_paths_positive")
    fields = (*RESULT_KEYS, *(key for key in extras if key in pair))
    clean = _measurements(pair, *fields)
    return all(clean[key].notna().all() and clean[key].nunique() == 1 for key in fields)


def s2_burden(
    frames: dict[str, pd.DataFrame], bars: int, groups: int, k: int, top: int,
    floor: int = DEFAULT_FLOOR,
) -> list[str]:
    """Size the search, then deflate the leaders' Sharpes by the expected maximum."""
    out = [
        "  Benchmarks and DSR estimates are conditional on the supplied trials and settings.",
        f"  Assume {bars} bars per history (default {DEFAULT_BARS}), groups={groups} and k={k}.",
        "  Duration is unverified. Changing --bars changes confidence and can change eligibility.",
        "  The audit ignores mutable price caches. Block combinations share observations.",
        "  Interval follows the file, horizon or export. Missing interval and asset default to 1d and SOL.",
    ]
    total = sum(len(df) for df in frames.values())
    seen = set()
    overlaps = 0
    measured = {}
    pairs = 0
    trial_scores = []
    capacity, n_obs = _path_capacity(bars, groups, k)
    if capacity < k:
        out.append(f"  insufficient observations for {k} of {groups} groups from {bars} assumed bars")
    for name, interval, frame in _datasets(frames):
        out.append(f"  {name}: {len(frame)} configurations")
        if interval is None:
            out.append(f"  [{name}] Unknown or conflicting interval or horizon. Scores withheld.")
            continue
        df = _scores(frame, groups, k, bars)
        measured[name] = (interval, df)
        assets = df["asset"] if "asset" in df else [DEFAULT_ASSET] * len(df)
        keys = {
            (asset, interval, strategy)
            for asset, strategy in zip(assets, df["strategy"], strict=True)
        }
        overlaps += len(seen & keys)
        seen.update(keys)
        if _confirmed_pair(name, df):
            pairs += 1
            df = df[~((df["asset"] == "BTC") & (df["strategy"] == "zscore"))]
        if "median_sharpe" in df:
            trial_scores.extend(df["median_sharpe"].dropna())
    if overlaps:
        out.append(
            f"  {overlaps} repeated asset/interval/strategy keys across exports or horizons. "
            "Their provenance and independence are unknown. Retaining repeats can raise "
            "or lower the benchmark."
        )
    eff = effective_trials(total, (2,) * pairs)
    out.append(
        f"  TOTAL {total} configurations across {len(frames)} files. "
        f"{eff:.0f} after collapsing matching BTC daily bb_reversion/zscore pairs ({pairs}). "
        "Other datasets and conflicting or incomplete outputs count separately."
    )
    out.append(
        f"  The benchmark uses {len(trial_scores)} finite annualised scores across all files. "
        "Missing measurements still count toward the number of trials."
    )
    try:
        var_annual = trial_sharpe_variance(trial_scores)
    except DeflatedSharpeError as exc:
        return [*out, f"  Cannot estimate the search benchmark: {exc}"]
    out.append(
        f"\n  T estimates the shortest path under the assumed history (k={k}, groups={groups}).\n"
        "  Each block contributes one fewer return than bars. Paths reuse blocks.\n"
        "  The result CSVs lack higher moments. Estimates assume skew 0 and kurtosis 3."
    )

    for name, (interval, df) in measured.items():
        eligible = _eligible(df, floor)
        withheld = len(df) - len(eligible)
        if withheld:
            out.append(
                f"  [{name}] Withheld {withheld} verdict{'s' if withheld != 1 else ''}. Each needs a unique "
                f"strategy per asset, sufficient evidence, feasible blocks, a finite score and at least {floor} trades."
            )
        if eligible.empty:
            continue
        ppy = periods_per_year(interval)
        # Convert the common variance to this leader's per-bar units.
        var = var_annual / ppy
        try:
            sr0 = expected_max_sharpe(eff, var)
        except DeflatedSharpeError as exc:
            out.append(f"  [{name}] cannot deflate: {exc}")
            continue
        out.append(
            f"\n  [{name}] interval {interval}, trial Sharpe sd "
            f"{var_annual ** 0.5:+.3f} annualised\n"
            f"      benchmark SR_0 = {sr0 * (ppy ** 0.5):+.3f} annualised "
            f"({sr0:+.5f} per bar) — conditional comparison"
        )
        ordered = eligible.sort_values("median_sharpe", ascending=False).head(top)
        for _, r in ordered.iterrows():
            asset = str(r.get("asset", DEFAULT_ASSET)) or DEFAULT_ASSET
            label = f"{asset} {r['strategy']}".strip()
            n_bars, provenance = bars_for(asset, interval, bars)
            try:
                res = deflated_sharpe_ratio(
                    deannualise(float(r["median_sharpe"]), ppy), n_obs, eff, var,
                )
            except DeflatedSharpeError as exc:
                out.append(f"      {label}: cannot deflate ({exc})")
                continue
            verdict = "beats the benchmark" if res.survives else "DOES NOT beat it"
            out.append(
                f"      {label:<24} Sharpe {r['median_sharpe']:+.3f}  T={n_obs:<5} "
                f"DSR {res.deflated_sharpe:.3f}  {verdict}"
            )
            out.append(f"          T from {n_bars} bars, {provenance}")
    return out


def s3_evidence_floor(df: pd.DataFrame, floor: int) -> list[str]:
    """Rows resting on too few trades, or whose Q1 path Sharpe is flat at zero."""
    out = []
    fields = ("total_trades", "q1_sharpe", "median_sharpe")
    df = _measurements(df, *fields)
    source = df["_file"].iloc[0] if "_file" in df and not df.empty else "unknown"
    for name in fields:
        if name not in df:
            out.append(f"  [{source}] {name} unavailable (missing column)")
            continue
        for _, row in df[df[name].isna()].iterrows():
            label = f"{row.get('asset', '')} {row['strategy']}".strip()
            out.append(f"  [{source}] {label}: {name} unavailable")
    if "total_trades" in df:
        thin = df[df["total_trades"] < floor]
        for _, r in thin.iterrows():
            score = r.get("median_sharpe")
            detail = (
                f"median Sharpe {score:+.3f} is not evidence"
                if pd.notna(score) else "median Sharpe unavailable"
            )
            out.append(
                f"  [{source}] {r.get('asset', '')} {r['strategy']}: "
                f"{int(r['total_trades'])} trades (floor {floor}) — {detail}"
            )
    if "q1_sharpe" in df:
        flat = df[df["q1_sharpe"].abs() < FLAT_TOL]
        for _, r in flat.iterrows():
            out.append(
                f"  [{source}] {r.get('asset', '')} {r['strategy']}: "
                f"q1_sharpe = {r['q1_sharpe']:.3f} — lower-quartile performance is near zero; "
                "path trade counts are required to identify no-trade paths"
            )
    return out


def s4_degeneracy(df: pd.DataFrame) -> list[str]:
    """Strategies whose published summary scalars coincide.

    **This is a collision screen, not proof of a twin.** The CSVs carry summary
    statistics, not equity curves, so two genuinely different curves can share a
    rounded median Sharpe, median return and trade count. A hit is strong evidence
    worth chasing, not a verdict; confirming a true twin means comparing per-bar
    exposure or equity, which means re-running the backtest.
    """
    source = df["_file"].iloc[0] if "_file" in df and not df.empty else "unknown"
    missing = set(RESULT_KEYS) - set(df.columns)
    if missing:
        return [f"  [{source}] collision screen unavailable (missing {', '.join(sorted(missing))})"]
    complete = _measurements(df, *RESULT_KEYS).dropna(subset=list(RESULT_KEYS))
    groups: dict[tuple, list[str]] = defaultdict(list)
    for _, r in complete.iterrows():
        sig = tuple(round(float(r[k]), 6) for k in RESULT_KEYS)
        label = f"{r.get('asset', '')} {r['strategy']}".strip()
        groups[sig].append(label)
    out = []
    if len(complete) < len(df):
        out.append(f"  [{source}] {len(df) - len(complete)} incomplete rows excluded from collision screen")
    for sig, members in groups.items():
        if len(members) > 1:
            shown = ", ".join(f"{k}={v}" for k, v in zip(RESULT_KEYS, sig, strict=True))
            out.append(
                f"  [{source}] {' == '.join(sorted(members))}\n"
                f"      identical on {shown}\n"
                "      Compare per-bar exposures before treating these as duplicate trials."
            )
    return out


def s5_attribution(
    frames: dict[str, pd.DataFrame], swing: int, floor: int = DEFAULT_FLOOR,
    *, groups: int = DEFAULT_GROUPS, k: int = DEFAULT_K, bars: int | None = None,
    include_coverage: bool = False,
) -> list[str]:
    """Rank the same eligible strategies everywhere so missing peers cannot move a rank."""
    scores = {}
    for name, interval, frame in _datasets(frames):
        if interval is None:
            continue
        df = _scores(frame, groups, k, bars)
        for asset, sub in (
            df.groupby("asset") if "asset" in df else [(name, df)]
        ):
            key = f"{name}:{asset}" if "asset" in df else name
            eligible = _eligible(sub, floor)
            scores[key] = (eligible.set_index("strategy")["median_sharpe"]
                           if not eligible.empty else pd.Series(dtype=float))
    if not scores:
        return ["  Insufficient comparable results. No datasets have a usable interval."] if include_coverage else []
    common = pd.concat(scores, axis=1, join="inner")
    out = []
    if include_coverage:
        out.append(
            f"  {len(common)} strategies have one finite score and at least {floor} trades "
            f"in each of {len(scores)} datasets. Ranks use only these shared peers."
        )
    if len(common) < 2 or len(scores) < 2:
        return [*out, "  Insufficient comparable results."] if include_coverage else []
    ranks = common.rank(method="min", ascending=False).astype(int)
    for strategy, row in ranks.sort_index().iterrows():
        per = row.to_dict()
        best_ds, best = min(per.items(), key=lambda kv: kv[1])
        worst_ds, worst = max(per.items(), key=lambda kv: kv[1])
        if worst - best >= swing:
            spread = ", ".join(f"{k} #{v}" for k, v in sorted(per.items(), key=lambda kv: kv[1]))
            out.append(
                f"  {strategy}: #{best} on {best_ds} but #{worst} on {worst_ds}\n"
                f"      {spread}\n"
                "      The ranking varies by dataset. Check transferability separately."
            )
    return out


def section(title: str, rows: list[str]) -> None:
    print(f"\n{title}")
    print("-" * len(title))
    if rows:
        print("\n".join(rows))
    else:
        print("  no findings")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="python3 research/scripts/dso_audit.py",
        description=(
            "Run the arithmetic /dso statistical-honesty passes (S2, S3, S4, S5) over the "
            "CPCV result CSVs. Reports; never gates. NOT investment advice."
        ),
    )
    ap.add_argument("--floor", type=int, default=DEFAULT_FLOOR, help="minimum trades to count as evidence")
    ap.add_argument("--swing", type=int, default=10, help="rank change that triggers S5")
    ap.add_argument("--glob", default="cpcv_all25*.csv", help="which result files to audit")
    ap.add_argument("--bars", type=int, default=DEFAULT_BARS,
                    help="assumed bars per history for sensitivity checks (default 1875)")
    ap.add_argument("--groups", type=int, default=DEFAULT_GROUPS, help="CPCV blocks used")
    ap.add_argument("--k", type=int, default=DEFAULT_K, help="blocks per CPCV path")
    ap.add_argument("--top", type=int, default=5, help="leaders to deflate per file")
    args = ap.parse_args(list(sys.argv[1:] if argv is None else argv))

    if args.floor < 1 or args.swing < 1:
        print("error: --floor and --swing must both be >= 1", file=sys.stderr)
        return 2
    if args.bars < 2 or args.groups < 2 or args.k < 1 or args.k >= args.groups:
        print("error: need --bars >= 2, --groups >= 2, and 1 <= --k < --groups", file=sys.stderr)
        return 2
    if args.top < 1:
        print("error: --top must be >= 1", file=sys.stderr)
        return 2

    paths = sorted(RESULTS.glob(args.glob))
    if not paths:
        print(f"error: no result files matched {args.glob} in {RESULTS}", file=sys.stderr)
        return 1

    try:
        frames = {str(p.relative_to(RESULTS)): load(p) for p in paths}
    except AuditError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print("/dso mechanical audit — passes S2, S3, S4, S5")
    print(f"files: {', '.join(frames)}")

    section(
        "S2 — multiple-testing burden and the Deflated Sharpe haircut",
        s2_burden(frames, args.bars, args.groups, args.k, args.top, args.floor),
    )

    floor_rows: list[str] = []
    degen_rows: list[str] = []
    for df in frames.values():
        floor_rows += s3_evidence_floor(df, args.floor)
        degen_rows += s4_degeneracy(df)
    section(f"S3 — evidence floor (< {args.floor} trades, or flat Q1)", floor_rows)
    section("S4 — degenerate twins (identical result vectors)", degen_rows)
    section(f"S5 — attribution (rank swing >= {args.swing})",
            s5_attribution(frames, args.swing, args.floor, groups=args.groups, k=args.k,
                           bars=args.bars, include_coverage=True))

    print(
        "\nFlags are claims to re-examine, not defects. Some coincidences are benign.\n"
        "Historical simulation only, NOT investment advice."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
