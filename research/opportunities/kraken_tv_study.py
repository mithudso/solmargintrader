"""Offline evaluation of a bounded TradingView collection on Kraken daily candles."""

from __future__ import annotations

import argparse
import ast
import csv
import hashlib
import json
import os
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from zipfile import ZipFile

import numpy as np

from . import kraken_grid_plan as plan
from . import kraken_turnover as fees
from .kraken_tv_batch import available, check, records, retryable
from .kraken_tv_data import SPLIT, START, prepare
from .kraken_tv_everget import ROOT as AUTHOR_ROOT
from .kraken_tv_everget import sources as author_sources
from .kraken_tv_fees import simulate
from .kraken_tv_pyne import RETRY_SECONDS

CATALOG = Path(__file__).resolve().parents[1] / "json"
MODELS = ("taker", "maker", "stress", "app")
CONTROL = {"hold": "Buy and hold", "cash": "Cash only"}
NAMES = (
    "id",
    "coin",
    "kind",
    "title",
    "basis",
    "rule",
    "url",
    "reason",
    "flag",
    "refs",
    "sha256",
    "signal_sha256",
)
DAYS = 1734


def fee_audit(archive):
    # hash, all tier/asset thresholds, Kraken+ allowance and app terms
    fees.history(archive)
    with ZipFile(archive) as z:
        source = z.read("pro-fees.html").decode()
    entries, _ = json.JSONDecoder().raw_decode(source.split('"discountedPairs":', 1)[1])
    if {row["pair"]["value"] for row in entries} & {
        c + "/USD" for c in [*plan.TERMS, "XBT"]
    }:
        raise ValueError("Pair requires a different fee schedule")


def validate(rec):
    target = rec.get("target", "")
    if bool(target) == bool(rec.get("reason")):
        raise ValueError("need one signal or exclusion")
    if target and (len(target) != DAYS or set(target) - set("01")):
        raise ValueError("invalid target")
    if target and (not rec.get("rule") or rec["coin"] not in plan.TERMS):
        raise ValueError("missing rule or coin")
    return rec


def description(script):
    """Inspect decorators without importing downloaded modules."""
    tree = ast.parse(script.read_bytes())
    title = script.stem.partition("_")[2][:-9].replace("_", " ")
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == "main":
            for d in node.decorator_list:
                if isinstance(d, ast.Call):
                    named = {x.arg: x.value for x in d.keywords}
                    t = d.args[0] if d.args else named.get("title")
                    if isinstance(t, ast.Constant) and isinstance(t.value, str):
                        title = t.value.strip() or title
    flags = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Name, ast.Attribute)):
            key = node.id if isinstance(node, ast.Name) else node.attr
            if key in {
                "lookahead_on",
                "last_bar_index",
                "last_bar_time",
                "timenow",
                "islast",
                "islastconfirmedhistory",
            }:
                flags.add(key)
        if (
            isinstance(node, ast.keyword)
            and node.arg == "calc_on_order_fills"
            and getattr(node.value, "value", False)
        ):
            flags.add(node.arg)
    return title, sorted(flags)


def chart_rows(root, name, size, coins):
    rows = {}
    for suffix in ("", "_secondary", "_minutes", "_retry"):
        seen = set()
        for (file, coin, count), r in records(root / (name + suffix)):
            if count != size or coin not in coins:
                raise ValueError("misaligned series")
            key = (file, coin)
            if key in seen:
                raise ValueError(f"repeated {suffix} chart {key}")
            seen.add(key)
            if suffix == "_retry":
                if key not in rows or not retryable(key, rows[key]):
                    raise ValueError(f"ineligible retry {key}")
            elif (not suffix and key in rows) or (
                suffix and "No OHLCV data" not in rows[key].get("reason", "")
            ):
                raise ValueError(f"unexpected replacement {key}")
            if r.get("target") and len(r["target"]) != size:
                raise ValueError("truncated chart")
            rows[key] = r
    return rows


def exclusion(message):
    if message == "Isolated worker exited with status 14":
        return f"Minute replay reached its {RETRY_SECONDS}-second retry limit. No partial result used."
    if "misaligned output" in message:
        return (
            "Script emitted a different number or timing of bars than the daily series."
        )
    return message.split(". Provide data via")[0]


def check_finished(root):
    for name in ("prefix", "signals"):
        before = dict(records(root / name))
        for minutes, suffix in ((False, "_secondary"), (True, "_minutes")):
            needed = {k for k, r in before.items() if available(k, r, minutes)}
            actual = dict(records(root / (name + suffix)))
            if needed != set(actual):
                raise ValueError(
                    f"{name}{suffix} incomplete or unexpected supplemental jobs"
                )
            before.update(actual)
        retry = {k for k, r in actual.items() if retryable(k, r)}
        if retry != set(dict(records(root / (name + "_retry")))):
            raise ValueError(f"{name} incomplete or unexpected retry jobs")


def community(root):
    corpus = root / "pynecore-strategies"
    check(corpus)
    full = chart_rows(root, "signals", DAYS, plan.TERMS)
    prefix = chart_rows(root, "prefix", SPLIT, ["BTC"])
    source_ids = set()
    for kind in ("strategy", "indicator"):
        for src in sorted((corpus / "assets" / kind).glob("*/*.pine")):
            id_ = src.stem[-8:]
            if id_ in source_ids:
                raise ValueError("duplicate TradingView id")
            source_ids.add(id_)
            file = kind + "_" + src.stem + ".py"
            title, flags = description(corpus / "scripts" / file)
            short = prefix.pop((file, "BTC")).get("target")
            long = full[file, "BTC"].get("target")
            if not short or not long:
                flags.append("BTC prefix unavailable")
            elif long[:SPLIT] != short:
                flags.append("BTC prefix changed")
            for coin in plan.TERMS:
                obj = full.pop((file, coin))
                yield validate(
                    {
                        "id": id_,
                        "kind": kind,
                        "coin": coin,
                        "title": title,
                        "basis": "community",
                        "url": f"https://www.tradingview.com/script/{id_}/",
                        "rule": obj.get("rule", ""),
                        "reason": exclusion(obj.get("reason", "")),
                        "flag": ", ".join(flags),
                        "sha256": hashlib.sha256(src.read_bytes()).hexdigest(),
                        "target": obj.get("target", ""),
                    }
                )
    if full or prefix or len(source_ids) != 920:
        raise ValueError("chart census mismatch")


def builtins(data):
    from .kraken_tv_builtins import signals

    seen = set()
    result = {}
    for coin, bars in data.items():
        for row in signals(coin, bars, START, peers=data):
            target = row.pop("target")
            if not np.isin(target, [0, 1]).all():
                raise ValueError("nonbinary built-in")
            seen.update(row.pop("studies"))
            row["refs"] = ",".join(row["refs"])
            key = (row["id"], coin)
            if key in result:
                raise ValueError("duplicate study")
            result[key] = dict(row, coin=coin, target="".join(map(str, target)))
    return list(result.values()), seen


def inventory(root, data):
    rows = list(community(root))
    titles = {r["id"] for r in rows}
    extra = [
        json.loads(line) for line in (root / "everget.jsonl").read_text().splitlines()
    ]
    if len(extra) != 2100:
        raise ValueError("author collection incomplete")
    scripts = author_sources(root / "everget")
    for row in extra:
        key = row["url"].removeprefix(AUTHOR_ROOT + "/")
        if row["id"] != "everget_" + key[:-5].replace("/", "_"):
            raise ValueError("indicator id differs from source")
        pin = hashlib.sha256(scripts[key].encode()).hexdigest()
        rows.append(validate(dict(row, basis="everget", sha256=pin)))
    local, studies = builtins(data)
    rows.extend(local)
    for id_, title in CONTROL.items():
        for coin in data:
            rows.append(
                {
                    "id": id_,
                    "kind": "control",
                    "title": title,
                    "basis": "benchmark",
                    "coin": coin,
                    "target": ("1" if id_ == "hold" else "0") * DAYS,
                    "rule": "Target long throughout, subject to the same execution rules."
                    if id_ == "hold"
                    else "Remain in USD at zero interest.",
                }
            )
    if any(n != len(data) for n in Counter(r["id"] for r in rows).values()):
        raise ValueError("incomplete market panel")
    for f in sorted(
        (root / "pynecore-strategies" / "assets").glob("*/*/unavailable.txt")
    ):
        for line in f.read_text().splitlines():
            if not line.strip():
                continue
            url, _, _, name = line.split("\t", 3)
            id_ = url.rstrip("/").split("/")[-1]
            if id_ not in titles:
                rows.append(
                    {
                        "id": id_,
                        "title": name,
                        "url": url,
                        "kind": f.parents[1].name,
                        "basis": "removed",
                        "reason": "Removed before the source distribution was assembled",
                    }
                )
                titles.add(id_)
    info = {
        r["publication_id"]: r
        for r in json.loads(
            (CATALOG / "tradingview-script-understanding.json").read_text()
        )["publications"]
    }
    ledger = json.loads((CATALOG / "tradingview-card-coverage.json").read_text())[
        "rows"
    ]
    for row in ledger:
        if row["kind"] == "script" and row["publication_id"] not in titles:
            key = row["publication_id"]
            item = info.get(key, {})
            kind = {"study": "indicator", "strategy": "strategy"}.get(
                item.get("native_type"), "other"
            )
            rows.append(
                {
                    "id": key,
                    "kind": kind,
                    "title": row["name"],
                    "url": row["url"],
                    "basis": "archive",
                    "reason": "No runnable source in the local publication archive. "
                    + item.get("classification", "Unclassified"),
                }
            )
        if row["kind"] == "builtin" and row["name"] not in studies:
            rows.append(
                {
                    "id": "chart_" + row["name"].replace(" ", "_"),
                    "kind": "indicator",
                    "title": row["name"],
                    "url": row["source_url"],
                    "basis": "archive",
                    "reason": "Needs intraday, volume profile or visual context",
                }
            )
    if len({(r["id"], r.get("coin", "")) for r in rows}) != len(rows):
        raise ValueError("duplicate ledger key")
    for row in rows:
        validate(row)
        if row.get("target"):
            row["signal_sha256"] = hashlib.sha256(row["target"].encode()).hexdigest()
    return rows


def evaluate(task):
    coin, bars, rows = task
    results = []
    for window, lo, hi in (("development", 0, SPLIT), ("evaluation", SPLIT, DAYS)):
        start = START + lo * 86400
        prices = bars[lo:hi]
        for model in MODELS:
            cache = {}
            hold = simulate(coin, prices, np.ones(len(prices)), start, model)["ret_pct"]
            for row in rows:
                target = row["target"][lo:hi]
                if target not in cache:
                    x = np.frombuffer(target.encode(), dtype=np.uint8) - 48
                    net = simulate(coin, prices, x, start, model)
                    free = simulate(
                        coin, prices, x, start, model, waive_explicit_fees=True
                    )
                    repriced = (
                        simulate(
                            coin, prices, x, start, model, charge_taker_on_limits=True
                        )["ret_pct"]
                        if model in ("maker", "stress")
                        else None
                    )
                    cache[target] = dict(
                        **net,
                        limit_at_taker_pct=repriced,
                        nofee_pct=free["ret_pct"],
                        hold_pct=hold,
                        drag_pp=free["ret_pct"] - net["ret_pct"],
                    )
                stats = cache[target]
                eligible = (
                    row["kind"] != "control"
                    and not row.get("flag")
                    and stats["sells"] >= 5
                )
                results.append(
                    dict(
                        id=row["id"],
                        coin=coin,
                        window=window,
                        model=model,
                        eligible=int(eligible),
                        **stats,
                    )
                )
    return results


def save(path, rows, fields):
    """Write one literal CSV cell per value. Shield spreadsheet formula prefixes."""
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            cells = {k: row.get(k, "") for k in fields}
            for k, v in cells.items():
                if isinstance(v, str) and v.lstrip().startswith(("=", "+", "-", "@")):
                    cells[k] = "'" + v
            writer.writerow(cells)


def replay(folder, archive, terms, workers):
    fee_audit(terms)
    from tempfile import TemporaryDirectory

    with TemporaryDirectory() as tmp:
        expected = Path(tmp) / "recheck.json"
        prepare(archive, expected)
        if expected.read_bytes() != (folder / "daily.json").read_bytes():
            raise ValueError("price input differs from pinned source")
    data = {
        k: np.array(rows)[:, 1:]
        for k, rows in json.loads((folder / "daily.json").read_text()).items()
    }
    ledger = inventory(folder, data)
    active = [r for r in ledger if r.get("target")]
    save(folder / "coverage.csv", ledger, NAMES)
    jobs = [
        (coin, data[coin], [r for r in active if r["coin"] == coin])
        for coin in sorted(data)
    ]
    accounts = []
    print(len(active), "daily runs including cash and hold", flush=True)
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for result in pool.map(evaluate, jobs):
            accounts.extend(result)
    if len(accounts) != len(active) * len(MODELS) * 2:
        raise ValueError("incomplete account census")
    save(folder / "accounts.csv", accounts, list(accounts[0]))
    print(len(accounts), "fee-aware accounts, each with a paired replay", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("archive", type=Path)
    parser.add_argument("terms", type=Path)
    parser.add_argument("--workers", type=int, default=5)
    args = parser.parse_args()
    check_finished(args.folder)
    replay(args.folder, args.archive, args.terms, args.workers)
    from .kraken_tv_report import build
    from .kraken_tv_summary import summarize

    print(summarize(args.folder))
    print(build(args.folder))


if __name__ == "__main__":
    os.umask(0o077)
    main()
