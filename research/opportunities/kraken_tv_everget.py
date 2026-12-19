"""Screen a pinned author distribution locally, with no trading or market connection.

A narrow syntax adapter reads only the audited distribution. It is not a general
Pine converter. A computed line is tested with our own long/flat interpretation.
No source, user state, chart output or downloaded packages belong in the repository.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

REVISION = "2eae480738ebd73983757d7552b2f9b2e19711e6"
CORPUS_SHA = "a4c4583af81a76991d686a6071131c9a733c008f843dd638c7821ca863323495"
ROOT = f"https://github.com/everget/tradingview-pinescript-indicators/blob/{REVISION}"
PINETS = "0.13.1"

# Read-only node process with no network, writes, workers or subprocess permission.
# Candles and script text arrive on stdin. Capture the numeric series, never a
# chart's shifted display coordinate.
RUNNER = """
const { PineTS } = require("pinets");
const { scripts, rows } = JSON.parse(require("node:fs").readFileSync(0, "utf8"));
const candles = rows.map(([t, open, high, low, close, volume]) =>
    ({open, high, low, close, volume, openTime:t*1000, closeTime:t*1000+86399999}));
(async () => {
    const result = {};
    for(const [name, source] of Object.entries(scripts)) {
        try {
            const { plots } = await new PineTS(candles).run(source);
            const ds = plots.screen.data;
            if (ds.length !== rows.length || ds.some((d,i) => d.time !== candles[i].openTime))
                throw Error("plot timeline mismatch");
            result[name] = ds.map(d => Number.isFinite(d.value) ? d.value : null);
        } catch(e) {
            result[name] = String(e.message).split("\\n")[0].slice(0,96);
        }
    }
    process.stdout.write(JSON.stringify(result));
})();
"""


def sources(root: Path) -> dict[str, str]:
    digest = hashlib.sha256()
    scripts = {}
    for path in sorted(root.glob("*/*.pine")):
        name = path.relative_to(root).as_posix()
        body = path.read_bytes()
        digest.update(name.encode() + b"\0" + hashlib.sha256(body).digest())
        scripts[name] = body.decode()
    if digest.hexdigest() != CORPUS_SHA:
        raise ValueError("unexpected Pine corpus")
    return scripts


def exclusion(key: str, src: str) -> str:
    group, name = key.split("/")
    if re.search(r"\b(?:security\(|request\.)", src):
        return "Requires another market, timeframe or financial series"
    if group == "highlighters":
        return "Calendar or candle highlighting without a numeric line"
    if group == "utils":
        return "Developer utility without a trading line"
    if group == "research" and name not in {
        "momentum.pine",
        "rate_of_change.pine",
        "mean_absolute_deviation.pine",
        "percentrank_bug.pine",
    }:
        return "Chart, clock or language demonstration"
    if group == "statistics" and name not in {
        "all_time_high_days.pine",
        "all_time_high_percent_drop.pine",
        "kurtosis_indicator.pine",
        "z_score.pine",
        "ytd_year_to_date_percent_return.pine",
        "roi_return_on_investment.pine",
        "bullish_bearish_candle_series_distribution.pine",
        "close_to_close_percent_change_distribution.pine",
        "linear_regression_all_data.pine",
    }:
        return "Chart-wide or event-specific statistics, no selected causal line"
    return ""


# v3/v4 functions moved into namespaces in v5. Do not rename authored functions.
TA = frozenset(
    [
        "alma",
        "atr",
        "barssince",
        "cci",
        "change",
        "cmo",
        "correlation",
        "cross",
        "crossover",
        "crossunder",
        "cum",
        "dev",
        "ema",
        "falling",
        "highest",
        "highestbars",
        "linreg",
        "lowest",
        "lowestbars",
        "macd",
        "mfi",
        "mom",
        "percentile_nearest_rank",
        "percentrank",
        "rising",
        "rma",
        "roc",
        "rsi",
        "sar",
        "sma",
        "stdev",
        "stoch",
        "swma",
        "tr",
        "tsi",
        "valuewhen",
        "variance",
        "vwma",
        "wma",
    ]
)
MATH = frozenset(
    [
        "abs",
        "acos",
        "asin",
        "atan",
        "avg",
        "ceil",
        "cos",
        "exp",
        "floor",
        "log",
        "log10",
        "max",
        "min",
        "pow",
        "round",
        "sign",
        "sin",
        "sqrt",
        "sum",
    ]
)
COLORS = frozenset(
    [
        "aqua",
        "black",
        "blue",
        "fuchsia",
        "gray",
        "green",
        "lime",
        "maroon",
        "navy",
        "olive",
        "orange",
        "purple",
        "red",
        "silver",
        "teal",
        "white",
        "yellow",
    ]
)


def migrate(text: str) -> str:
    """Bind old input defaults and upgrade names for the pinned legacy subset."""
    custom = set(re.findall(r"^(\w+)\(.*?\)\s*=>", text, re.MULTILINE))

    def namespace(match):
        name = match[0]
        if name in custom:
            return name
        if name in TA:
            return "ta." + name
        if name in MATH:
            return "math." + name
        return {"color": "color.new", "iff": "choose"}.get(name, name)

    def default(match):
        args = match[1]
        value = re.search(r"\bdefval\s*=\s*([^,)]+)", args)
        return (value[1] if value else args.partition(",")[0]).strip()

    text = re.sub(r'\binput\(((?:"[^"]*"|[^()"])*)\)', default, text)
    text = re.sub(r"(?<![.\w])(accdist|pvt)\b", r"ta.\1", text)
    # Old positive display shifts reference previous values at the current bar.
    text = re.sub(r"\boffset\((rma\([^)]+\)), (\d+)\)", r"\1[\2]", text)
    text = re.sub(r"(?<![.\w])\w+(?=\()", namespace, text)
    text = re.sub(r"(?<![.\w])(" + "|".join(sorted(COLORS)) + r")\b", r"color.\1", text)
    if not re.search(r"^n\s*=", text, re.MULTILINE):
        text = re.sub(r"\bn\b", "bar_index", text)
    if "choose(" in text:
        text = "choose(cond, a, b) => cond ? a : b\n" + text
    return text


def adapt(key: str, source: str) -> tuple[str, str, str]:
    """Select the principal line before chart decorations. Preserve stated defaults."""
    path = Path(key)
    group, name = path.parent.name, path.stem
    legacy = bool(re.search(r"//@version=[34]", source))
    body = re.sub(r"//.*", "", source)
    body = re.sub(r"^(?:study|indicator)\(.*$", "", body, flags=re.MULTILINE)
    if name == "linear_regression_all_data":
        # The drawing runs on the last bar. Only retain each date's own endpoint.
        body = body.partition("var line ")[0] + "\nplot(endY)"
    plots = list(
        re.finditer(
            r"^(?:\w+\s*=\s*)?plot\((.*?)(?:,\s*(?:title|style|color|offset)\s*=|\)$)",
            body,
            re.MULTILINE,
        )
    )
    if not plots:
        raise ValueError("No principal output")
    output = plots[0][1]
    if group == "bands_and_channels" and name != "moving_average_channel":
        output = next(p[1] for p in plots if p[1] in ("basis", "median"))
    elif group == "trailing_stops":
        output = {"halftrend": "ht", "nrtr_nick_rypock_trailing_reverse": "trend"}.get(
            name, "dir"
        )
    elif "showHistogram" in output or name in {
        "ehlers_super_passband_filter",
        "percentage_price_oscillator",
    }:
        output = plots[1][1]
    mode = (
        "above"
        if group in {"bands_and_channels", "movings", "trailing_stops"}
        or output == "endY"
        else "trend"
    )
    if output in ("dir", "trend"):
        mode = "positive"
    core = body[: plots[0].start()]
    core = re.sub(
        r"^(?:\w+\s*=\s*)?(?:hline|fill|plotshape|bgcolor|barcolor|alertcondition)\(.*$",
        "",
        core,
        flags=re.MULTILINE,
    )
    code = core + f'\nplot({output}, title="screen")'
    if legacy:
        code = migrate(code)
    return '//@version=6\nindicator("Screen")\n' + code, mode, output


def calculate(runtime: Path, scripts: dict, rows: list) -> dict:
    """Node 26 denies network and subprocess access unless explicitly allowed."""
    runtime = runtime.resolve()
    metadata = json.loads((runtime / "node_modules/pinets/package.json").read_text())
    if metadata["version"] != PINETS:
        raise ValueError("unexpected PineTS version")
    node = shutil.which("node")
    if (
        not node
        or int(
            subprocess.check_output(
                [node, "-p", "process.versions.node.split('.')[0]"], env={}
            )
        )
        < 26
    ):
        raise ValueError("requires Node 26+ permissions")
    p = subprocess.run(
        [node, "--permission", f"--allow-fs-read={runtime}/node_modules", "-e", RUNNER],
        cwd=runtime,
        env={},
        input=json.dumps({"scripts": scripts, "rows": rows}, allow_nan=False),
        capture_output=True,
        text=True,
        timeout=240,
        check=True,
    )
    return json.loads(p.stdout)


def position(values, closes, mode):
    """Binary exposure at each close, with missing or warming signals held flat."""
    line = np.asarray(values, dtype=float)
    if line.shape != closes.shape:
        raise ValueError("wrong length")
    good = np.isfinite(line)
    if mode == "above":
        return good & (closes > line)
    if mode == "positive":
        return good & (line > 0)
    if mode != "trend":
        raise ValueError("unknown screen")
    long = np.zeros(len(line), dtype=bool)
    if len(line) > 20:
        prior = np.lib.stride_tricks.sliding_window_view(line[:-1], 20)
        long[20:] = (
            good[20:]
            & np.isfinite(prior).all(axis=1)
            & (line[20:] > prior.mean(axis=1))
        )
    return long


def validate_lines(values: dict, bars: np.ndarray):
    """Compare representative chart outputs against independent direct formulas."""

    def average(series, n):
        return np.r_[
            np.full(n - 1, np.nan),
            np.lib.stride_tricks.sliding_window_view(series, n).mean(axis=1),
        ]

    midpoint = bars[:, 2:4].mean(axis=1)
    closes = bars[:, 4]
    controls = {
        "movings/simple_moving_average.pine": average(closes, 14),
        "oscillators/awesome_oscillator.pine": average(midpoint, 5)
        - average(midpoint, 34),
        "research/momentum.pine": np.r_[np.full(7, np.nan), closes[7:] - closes[:-7]],
        "volume/volume_accumulation.pine": bars[:, 5],
    }
    for key, expected in controls.items():
        if not np.allclose(
            np.asarray(values[key], float),
            expected,
            rtol=1e-10,
            atol=1e-8,
            equal_nan=True,
        ):
            raise ValueError(f"numeric control failed for {key}")


def screen(runtime: Path, templates: dict, coin: str, rows: list):
    """Check that extending the tape cannot change any development value."""
    bars = np.asarray(rows, dtype=float)
    if (
        bars.shape != (1734, 6)
        or np.any(bars[:, 0] != 1640995200 + 86400 * np.arange(1734))
        or not np.isfinite(bars).all()
    ):
        raise ValueError(f"unexpected daily input for {coin}")
    scripts = {k: v[1] for k, v in templates.items() if v[1]}
    values = calculate(runtime, scripts, rows)
    validate_lines(values, bars)
    cut = 1096
    prefix = calculate(runtime, scripts, rows[:cut])
    for key, (meta, code, mode) in templates.items():
        entry = {**meta, "coin": coin, "target": ""}
        if code:
            a, b = values[key], prefix[key]
            if isinstance(a, str) or isinstance(b, str):
                entry["reason"] = "PineTS could not calculate the selected series"
            elif a[:cut] != b:
                entry["reason"] = (
                    "Historical values changed when extending the price series"
                )
            elif not np.isfinite(np.asarray(a[cut:], float)).any():
                entry["reason"] = (
                    "No finite indicator observations in the evaluation period"
                )
            else:
                targets = position(a, bars[:, 4], mode)
                entry["target"] = "".join("1" if x else "0" for x in targets)
        yield entry


def template(key: str, source: str):
    reason = exclusion(key, source)
    name = Path(key).stem.replace("_", " ").title()
    title = re.search(r"""(?:study|indicator)\((?:title\s*=\s*)?['"]([^'"]+)""", source)
    code = mode = rule = ""
    if not reason:
        code, mode, output = adapt(key, source)
        series = output.partition("(")[0]
        series = {
            "hide2 ? na : serie2": "the cumulative first candle count",
            "100 * p025 / total": "the share of 0 to 0.25% daily gains",
            "endY": "the current regression endpoint",
        }.get(series, series)
        rule = {
            "above": f"close exceeds the selected line ({series})",
            "positive": f"the direction state ({series}) is positive",
            "trend": f"the selected series ({series}) exceeds its mean over the 20 preceding daily bars",
        }[mode]
        rule = f"PineTS line adaptation at defaults. Long when {rule}, otherwise cash."
    meta = {
        "id": "everget_" + key[:-5].replace("/", "_"),
        "kind": "indicator",
        "title": title[1] if title else name,
        "rule": rule,
        "url": f"{ROOT}/{key}",
        "reason": reason,
    }
    return meta, code, mode


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("source", "runtime", "daily", "output"):
        parser.add_argument(field, type=Path)
    args = parser.parse_args()
    templates = {k: template(k, v) for k, v in sources(args.source).items()}
    daily = json.loads(args.daily.read_bytes())
    if set(daily) != {
        "ADA",
        "BCH",
        "BTC",
        "DOT",
        "ETH",
        "LINK",
        "LTC",
        "SOL",
        "XRP",
        "ZEC",
    }:
        raise ValueError("expected all ten markets")

    def one(coin):
        return list(screen(args.runtime, templates, coin, daily[coin]))

    with ThreadPoolExecutor(max_workers=3) as pool:
        accounts = [r for rows in pool.map(one, sorted(daily)) for r in rows]
    with args.output.open("x", encoding="utf-8") as stream:
        for row in accounts:
            print(json.dumps(row, ensure_ascii=False), file=stream)
    print(len(accounts), "rows,", sum(bool(r["target"]) for r in accounts), "targets")


if __name__ == "__main__":
    main()
