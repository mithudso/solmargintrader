"""Offline, paired ZEC paper ledger audit. No capture, trades or interim readouts."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import time
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

HOUR = 3_600_000
DAY = 24 * HOUR
DAYS = 28
STAKE = 10_000_000
LEVERAGE = 1000
CLOSE_PPM = 100
CLOSE_FEE = STAKE * LEVERAGE * CLOSE_PPM // 1_000_000
# Upper multiple of margin and marginal fee in ppm, including the 10x cap.
BRACKETS = ((3, 30_000), (5, 40_000), (7, 50_000), (10, 60_000))
COHORTS = {"primary": "2028-01-01", "replication": "2028-03-01"}
ROLES = {
    "decisions": "slot_ms decision_ms signal forecast issued_ms",
    "costs": "slot_ms arm receipt_sha256 observed_ms fee funding chain other",
    "net": "slot_ms arm receipt_sha256 observed_ms side stake leverage submitted_ms opened_ms resolved_ms status gross net",
}
ARMS = ("A", "veto")
COSTS = ("fee", "funding", "chain", "other")
STATES = (
    "skipped",
    "vetoed",
    "rejected",
    "unresolved",
    "settled",
    "liquidated",
    "force_close",
)
SEED = 20261216


def slots(cohort):
    start = (
        int(datetime.fromisoformat(COHORTS[cohort]).replace(tzinfo=UTC).timestamp())
        * 1000
    )
    return range(start, start + DAYS * DAY, HOUR)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def contract():
    spec = {
        "id": "jupiter-1000x-zec-paired-v1",
        "mode": "Standalone paper episodes only. Never place orders. No promotion.",
        "cohort_start_utc": COHORTS,
        "days_each": DAYS,
        "first_read_utc": "2028-03-30",
        "calendar": "Two four-week panels after the protected 2027 trial. Separate observers and fresh state, with February separating cohorts. Never pool or extend.",
        "control": "ZEC Jupiter 1000x Sniper suite-1 control A, 1000x, strong entry, reversal, showing, cooldown 60 seconds. Reset paper episode hourly.",
        "veto": "Identical except require an active agreeing 30-second forecast. Restart the adaptive learner from the same seed per cohort.",
        "seed_tape_sha256": "a3237899d3f654e944dbb9e7ec9be823515eac4081bf1d957511ccf06b9db59c",
        "forecast_code_sha256": "85a7dc775ab0e2c3c0c01c4dc0e794d5a17c9f3347e20a916662eda33193997d",
        "suite_sha256": "f7038d39bab77f91ca0ce7c79607ec4de9f7ae0bf4dd6850d0a7712c25fde1d2",
        "evaluator_sha256": digest(Path(__file__).read_bytes()),
        "stake_micro_jupusd": STAKE,
        "terms": {
            "as_of": "2026-12-16",
            "fees_document_sha256": "bad3fb99a517e97ddbf1d7bb5cfc19e67665aee621cb244454a9d2ccc3416355",
            "trading_document_sha256": "b4cca93b25d1f6595fa2e9d0c470400091696e313297168c98953e041d0505a9",
            "leverage": LEVERAGE,
            "close_ppm_of_notional": CLOSE_PPM,
            "win_brackets_upper_stakes_and_marginal_ppm": [list(b) for b in BRACKETS],
            "funding_and_open_fee": 0,
            "scope": "Fixed documented schedule only. Changed terms require a new trial. Independently supplied gross already includes the price adjustment and 10x cap. No inference about barrier crossings from gross alone.",
        },
        "schedule": "Every UTC hour, take first strong onset from second 60 inclusive to 300 exclusive. Signal up/down or none. If none, decision_ms, forecast and issued_ms are null. Otherwise forecast up/down/flat or null if inactive. Null forecast has null issued_ms. Times are UTC integer milliseconds.",
        "layout": "Supply inventory.json mapping each listed input to sha256 of the JSON row array, observer_sha256 and source_sha256. Use six distinct observer identifiers and source archives. Hash each identifier and each archive separately. Include contract_sha256 in each inventory record. No account or wallet identifiers.",
        "inputs": [f"{c}-{r}.json" for c in COHORTS for r in ROLES],
        "fields": ROLES,
        "pairing": "Exactly one decision per slot, sorted. For each actual attempt supply one costs row and one net row sharing slot_ms, arm A/veto and unique receipt_sha256. No rows for skips or vetoes. Side equals signal.",
        "ledger": "Integer micro-JupUSD. Stake 10000000 at leverage 1000. Gross before fees. Venue fee is close charge plus progressive win fee on positive adjusted gross rounded down once. Liquidation records gross -9000000 and close fee 1000000 for a full stake loss. Funding must be zero. Chain and other nonnegative. Include zeros explicitly. Net equals gross minus all four costs. Record both ledger observations after resolution and within 24h of decision.",
        "timing": "Submit at or after the decision, strictly before 30 seconds after decision for A and 30 seconds after forecast issue for veto. Supply confirmed opened_ms between submission and resolution for each close. Settled means manual close at least 15 seconds after opening. Record earlier possible keeper resolutions separately as liquidated or force_close.",
        "states": "Settled, liquidated, force_close, rejected or unresolved in lowercase. Rejected and unresolved have zero gross and zero venue fee. Rejected has null opened_ms. Unresolved may have a confirmed opening or null opened_ms, with null resolved_ms and both observations at decision +24h. Record known costs there.",
        "score": "Noncompounded net per scheduled slot and per completion. Skips and vetoes earn zero. Rejections retain charges. Unresolved loses a stake plus known debits and blocks replication.",
        "decision": "Both cohorts separately require 30 completed per arm, 30 vetoes, no unresolved, variable two-day blocks and positive lower bounds for clone net and paired gain. Resample 14 paired two-day blocks 4999 times, seed 20261216. One-sided Bonferroni 5% across four bounds.",
        "limits": "Local consistency checks cannot authenticate external observers, prove timing, reconstruct signal generation, prove offered fills or exclude dependence between cohorts.",
    }
    return {
        **spec,
        "contract_sha256": digest(json.dumps(spec, sort_keys=True).encode()),
    }


def check(ok):
    if not ok:
        raise ValueError("invalid or incomplete transfer evidence")


def integer(x, low=0, high=2**53 - 1):
    check(type(x) is int and low <= x <= high)


def pin(x):
    check(isinstance(x, str) and re.fullmatch("[0-9a-f]{64}", x))


def fields(row, expected):
    check(isinstance(row, dict) and set(row) == set(expected))


def unique(pairs):
    data = dict(pairs)
    check(len(data) == len(pairs))
    return data


def _read_trial(folder):
    spec = contract()
    files = spec["inputs"]
    index = json.loads(
        (folder / "inventory.json").read_bytes(), object_pairs_hook=unique
    )
    fields(index, files)
    used, data = set(), {}
    for key in files:
        record = index[key]
        fields(
            record, ("contract_sha256", "sha256", "observer_sha256", "source_sha256")
        )
        check(record["contract_sha256"] == spec["contract_sha256"])
        for name in ("observer_sha256", "source_sha256"):
            token = record[name]
            pin(token)
            check(token not in used)
            used.add(token)
        raw = (folder / key).read_bytes()
        check(digest(raw) == record["sha256"])
        rows = json.loads(raw, object_pairs_hook=unique)
        check(isinstance(rows, list))
        role = key.split("-")[1].split(".")[0]
        for row in rows:
            fields(row, ROLES[role].split())
            integer(row["slot_ms"])
        data[key] = rows
    return data


def attempts(rows):
    out = {}
    for row in rows:
        check(row["arm"] in ARMS)
        key = row["slot_ms"], row["arm"]
        check(key not in out)
        out[key] = row
    return out


def permitted(event, slot):
    check(event["slot_ms"] == slot)
    signal, forecast = event["signal"], event["forecast"]
    t, issued = event["decision_ms"], event["issued_ms"]
    if signal == "none":
        check(t is None and issued is None and forecast is None)
        return ()
    check(signal in ("up", "down") and forecast in (None, "up", "down", "flat"))
    integer(t, slot + 60_000, slot + 299_999)
    if forecast is None:
        check(issued is None)
    else:
        integer(issued, t - 29_999, t)
    return ARMS if signal == forecast else ("A",)


def venue_fee(gross):
    """Integer micro-JupUSD, matching documentedTerms and winFee in the JS replay."""
    integer(gross, -STAKE, BRACKETS[-1][0] * STAKE)
    weighted = 0
    lower = 0
    for multiple, ppm in BRACKETS:
        upper = multiple * STAKE
        weighted += max(0, min(gross, upper) - lower) * ppm
        lower = upper
    return CLOSE_FEE + weighted // 1_000_000


def reconcile(event, costs, net, receipts):
    token = net["receipt_sha256"]
    pin(token)
    check(token == costs["receipt_sha256"] and token not in receipts)
    receipts.add(token)
    start, status = event["decision_ms"], net["status"]
    end = start + DAY
    check(net["side"] == event["signal"] and status in STATES[2:])
    integer(net["stake"], STAKE, STAKE)
    integer(net["leverage"], LEVERAGE, LEVERAGE)
    origin = event["issued_ms"] if net["arm"] == "veto" else start
    integer(net["submitted_ms"], start, origin + 29_999)
    resolved = net["resolved_ms"]
    if status == "unresolved":
        check(resolved is None)
        resolved = end
    else:
        integer(resolved, net["submitted_ms"], end)
    opened = net["opened_ms"]
    if status == "rejected":
        check(opened is None)
    elif status != "unresolved" or opened is not None:
        integer(opened, net["submitted_ms"], resolved)
        if status == "settled":
            check(resolved - opened >= 15_000)
    for row in (costs, net):
        integer(row["observed_ms"], resolved, end)
    for key in COSTS:
        integer(costs[key])
    check(costs["funding"] == 0)
    gross = net["gross"]
    integer(gross, -STAKE, 10 * STAKE)
    integer(net["net"], -(2**53 - 1))
    check(gross - sum(costs[k] for k in COSTS) == net["net"])
    if status in ("rejected", "unresolved"):
        check(gross == 0 and costs["fee"] == 0)
        if status == "unresolved":
            return net["net"] - STAKE
    else:
        check(costs["fee"] == venue_fee(gross))
        if status == "liquidated":
            check(gross - costs["fee"] == -STAKE)
        else:
            check(gross - costs["fee"] > -STAKE)
    return net["net"]


def _score(cohort, data, receipts):
    decisions, costs, net = [data[f"{cohort}-{r}.json"] for r in ROLES]
    charges, outcomes = attempts(costs), attempts(net)
    counts = {a: Counter() for a in ARMS}
    amounts = {a: [] for a in ARMS}
    complete = {a: [] for a in ARMS}
    delay = {a: [] for a in ARMS}
    for slot, event in zip(slots(cohort), decisions, strict=True):
        allowed = permitted(event, slot)
        for arm in ARMS:
            value = 0
            status = "vetoed" if allowed else "skipped"
            if arm in allowed:
                key = slot, arm
                check(key in charges and key in outcomes)
                row = outcomes.pop(key)
                value = reconcile(event, charges.pop(key), row, receipts)
                delay[arm].append(row["submitted_ms"] - event["decision_ms"])
                status = row["status"]
                if status in ("settled", "liquidated", "force_close"):
                    complete[arm].append(value)
            counts[arm][status] += 1
            amounts[arm].append(value)
    check(not charges and not outcomes)
    scale = 100 / STAKE
    control, clone = [np.array(amounts[a], float) * scale for a in ARMS]
    blocks = np.stack([clone, clone - control]).reshape(2, -1, 48).mean(axis=2)
    rng = np.random.default_rng(SEED)
    draws = rng.integers(blocks.shape[1], size=(4999, blocks.shape[1]))
    lower = np.quantile(blocks[:, draws].mean(axis=2), 0.05 / 4, axis=1)
    flags = {
        "sparse": min(map(len, complete.values())) < 30
        or counts["veto"]["vetoed"] < 30,
        "unresolved": any(c["unresolved"] for c in counts.values()),
        "no_variation": bool((np.ptp(blocks, axis=1) == 0).any()),
        "weak_lower_bound": bool((lower <= 0).any()),
    }
    return {
        "slots": len(decisions),
        "arms": {
            a: {
                "counts": {k: counts[a][k] for k in STATES},
                "cost_pct_per_slot": {
                    c: sum(row[c] for row in costs if row["arm"] == a)
                    * scale
                    / len(decisions)
                    for c in COSTS
                },
                "net_pct_per_slot": float(np.mean(amounts[a]) * scale),
                "net_pct_per_completion": float(np.mean(complete[a]) * scale)
                if complete[a]
                else None,
                "median_submission_delay_ms": float(np.median(delay[a]))
                if delay[a]
                else None,
            }
            for a in ARMS
        },
        "paired_gain_pct_per_slot": float((clone - control).mean()),
        "clone_net_lower_pct": float(lower[0]),
        "paired_gain_lower_pct": float(lower[1]),
        "failed": [k for k, v in flags.items() if v],
    }


def evaluate(folder):
    if time.time() * 1000 < slots("replication").stop + DAY:
        raise ValueError("transfer calendar still open")
    data = _read_trial(folder)
    receipts = set()
    results = {key: _score(key, data, receipts) for key in COHORTS}
    return {
        "contract_sha256": contract()["contract_sha256"],
        "cohorts": results,
        "replicated_paper_screen": all(not r["failed"] for r in results.values()),
        "promotion": False,
        "limits": contract()["limits"],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    options = parser.add_mutually_exclusive_group(required=True)
    options.add_argument("--contract", action="store_true")
    options.add_argument("--evaluate", type=Path, metavar="DIRECTORY")
    args = parser.parse_args()
    try:
        report = contract() if args.contract else evaluate(args.evaluate)
    except (OSError, ValueError, RecursionError):
        parser.error("closed calendar and complete verified paper evidence required")
    print(json.dumps(report, indent=2, allow_nan=False))
