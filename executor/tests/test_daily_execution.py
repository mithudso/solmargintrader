"""Offline daily ETH/USDC grant tests. All balances, signatures and sends use isolated fixtures."""

from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

import pytest
from conftest import delta_native, delta_token, jup_http_for, make_engine, token_account, tx_json

from executor import gates, txverify
from executor.authority import TV_ETH_STRATEGY
from executor.daily_spot import DailySpot
from executor.errors import Refused
from executor.tokens import ETH_MINT, USDC_MINT, WSOL_MINT, resolve

STAMP = 1_800_000_000
FEE = 10_000
USDC = 9_999_000
ETH = 666_600
SIGNAL = {"signal_time": STAMP, "signal_usd": "1500.00", "event": "open_long"}


def _engine(cfg, owner, chain, *, exit_only=False, mark=1500, usdc_price=1):
    cfg.mode = "live"
    if "ETH" not in cfg.rails.allowed_mints:
        cfg.rails.allowed_mints.append("ETH")
    usdc, eth = (txverify.ata_address(owner, mint) for mint in (USDC_MINT, ETH_MINT))
    # The wallet already has unrelated ETH that no strategy may sell.
    existing = 2_000_000
    usdc_delta = ETH * mark // 100 if exit_only else -USDC
    eth_delta = -ETH if exit_only else ETH
    chain.state[eth] = token_account(ETH_MINT, owner, existing)
    chain.mods[owner] = delta_native(-FEE)
    chain.mods[usdc] = delta_token(usdc_delta, USDC_MINT, owner)
    chain.mods[eth] = delta_token(eth_delta, ETH_MINT, owner)
    chain.tx_meta = tx_json(
        owner,
        -FEE,
        FEE,
        {USDC_MINT: (100_000_000, 100_000_000 + usdc_delta), ETH_MINT: (existing, existing + eth_delta)},
    )
    chain.tx_meta["transaction"]["message"]["accountKeys"] = [owner, usdc, eth]
    for when in ("pre", "post"):
        chain.tx_meta["meta"][when + "Balances"][1:] = [2_039_280] * 2
        chain.tx_meta["meta"][when + "TokenBalances"][1]["accountIndex"] = 2
    if exit_only:
        http = jup_http_for(owner, ETH_MINT, USDC_MINT, ETH, out_amount=usdc_delta)
    else:
        http = jup_http_for(owner, USDC_MINT, ETH_MINT, USDC, out_amount=ETH)
    http.on(
        "/price/v3",
        {
            USDC_MINT: {"usdPrice": usdc_price},
            WSOL_MINT: {"usdPrice": 100},
            ETH_MINT: {"usdPrice": mark},
        },
    )
    return make_engine(cfg, chain, http, clock=lambda: STAMP)


def _eligible(engine):
    cfg = engine.cfg
    cfg.gates.soak_hours = 0.5
    cfg.gates.min_dry_runs = 2
    for stamp in [STAMP - 1800, STAMP]:
        gates.record_dry_run(engine.root, cfg, TV_ETH_STRATEGY, stamp)
    gates.record_research_result(engine.root, cfg, TV_ETH_STRATEGY, "pass", "synthetic test", now=STAMP)


def _swap(engine, **overrides):
    args = dict(
        frm="USDC",
        to="ETH",
        amount="9.999",
        strategy=TV_ETH_STRATEGY,
        live=True,
        reason="synthetic test",
        admission=lambda: None,
        caller_context=SIGNAL,
    )
    return engine.swap(**(args | overrides))


def _exit(engine, **overrides):
    args = dict(
        frm="ETH",
        to="USDC",
        amount="0.006666",
        exit_only=True,
        caller_context={**SIGNAL, "event": "close_long", "signal_usd": "1800"},
    )
    return _swap(engine, **(args | overrides))


def test_single_entry_including_fee_then_owned_exit_only(cfg, owner, chain):
    engine = _engine(cfg, owner, chain)
    _eligible(engine)
    dry = _swap(engine, live=False, caller_context=None, admission=None)
    assert dry["would_send"] and not chain.sent and not engine.journal.states()
    request_id = str(uuid4())
    result = _swap(engine, request_id=request_id)
    assert result["sent"] and result["post_verify_ok"] and result["out_raw"] == ETH
    assert _swap(engine, request_id=request_id)["id"] == result["id"]
    assert len(chain.sent) == 1
    # A new executor using the same wallet must see the original intent.
    engine = _engine(cfg, owner, chain, exit_only=True, mark=1800)
    with pytest.raises(Refused, match="already used"):
        _swap(engine)
    with pytest.raises(Refused, match="tracked open quantity"):
        _exit(engine, amount="0.00666601")
    with pytest.raises(Refused, match="more than 1%"):
        _exit(engine, caller_context={**SIGNAL, "event": "close_long"})
    assert len(chain.sent) == 1
    # An exit worth over $10 must still be able to reduce the entire owned position.
    gates.record_research_result(engine.root, cfg, TV_ETH_STRATEGY, "fail", "synthetic test", now=STAMP + 1)
    result = _exit(engine)
    assert result["sent"] and result["post_verify_ok"] and result["in_raw"] == ETH
    with pytest.raises(Refused, match="already used"):
        _swap(engine)
    with pytest.raises(Refused, match="tracked open quantity"):
        _exit(engine)
    assert len(chain.sent) == 2


@pytest.mark.parametrize("live", [False, True])
@pytest.mark.parametrize(
    "args, expected",
    [
        ({"strategy": None}, "reserved"),
        ({"strategy": "path-validation"}, "reserved"),
        ({"strategy": "grid", "frm": ETH_MINT, "to": "USDC", "exit_only": True}, "reserved"),
        ({"strategy": "sniper-v2"}, "reserved"),
        ({"to": "SOL"}, "reduce-only"),
        ({"frm": "SOL"}, "reduce-only"),
        ({"frm": "ETH", "to": "USDC"}, "reduce-only"),
        ({"exit_only": True}, "reduce-only"),
        ({"exit_only": 0}, "reduce-only"),
    ],
)
def test_strategy_and_pair_boundaries(cfg, owner, chain, args, expected, live):
    engine = _engine(cfg, owner, chain)
    with pytest.raises(Refused, match=expected):
        _swap(engine, live=live, **args)
    assert not engine.http.calls and not chain.sent


@pytest.mark.parametrize(
    "args,expected",
    [
        ({"admission": None}, "direct admission"),
        ({"admission": False}, "direct admission"),
        ({"admission": lambda: False}, "admission denied"),
        ({"caller_context": None}, "signal context"),
        ({"caller_context": {**SIGNAL, "short": True}}, "signal context"),
        ({"caller_context": {**SIGNAL, "event": "close_long"}}, "event"),
        ({"caller_context": {**SIGNAL, "event": "open_short"}}, "event"),
        ({"caller_context": {**SIGNAL, "signal_time": True}}, "epoch seconds"),
        ({"caller_context": {**SIGNAL, "signal_time": float(STAMP)}}, "epoch seconds"),
        ({"caller_context": {**SIGNAL, "signal_time": STAMP + 1}}, "future"),
        ({"caller_context": {**SIGNAL, "signal_time": STAMP - 121}}, "older"),
        ({"caller_context": {**SIGNAL, "signal_usd": 1500}}, "decimal string"),
        ({"caller_context": {**SIGNAL, "signal_usd": "NaN"}}, "decimal string"),
        ({"caller_context": {**SIGNAL, "signal_usd": "1.5e3"}}, "decimal string"),
        ({"caller_context": {**SIGNAL, "signal_usd": "0.00"}}, "signal price"),
    ],
)
def test_no_direct_signal_or_bad_signal(cfg, owner, chain, args, expected):
    engine = _engine(cfg, owner, chain)
    with pytest.raises(Refused, match=expected):
        _swap(engine, **args)
    assert not engine.http.calls and not chain.sent


def test_no_research_or_soak_bypass(cfg, owner, chain):
    engine = _engine(cfg, owner, chain)
    with pytest.raises(Refused, match="no dry-run soak"):
        _swap(engine)
    _eligible(engine)
    gates.record_research_result(engine.root, cfg, TV_ETH_STRATEGY, "fail", "synthetic test", now=STAMP + 1)
    with pytest.raises(Refused, match="research"):
        _swap(engine)
    cfg.gates.allow_failed_research_gate = True
    with pytest.raises(Refused, match="cannot override"):
        _swap(engine)
    cfg.gates.allow_failed_research_gate = False
    cfg.gates.soak_hours = 0
    with pytest.raises(Refused, match="require a dry-run soak"):
        _swap(engine)
    assert not chain.sent


def test_ends_after_journal_if_signal_expires(cfg, owner, chain):
    engine = _engine(cfg, owner, chain)
    _eligible(engine)

    def clock():
        return STAMP + int(bool(engine.journal.states()))

    engine.clock = clock
    with pytest.raises(Refused, match="admission changed"):
        _swap(engine, caller_context={**SIGNAL, "signal_time": STAMP - 120})
    assert next(iter(engine.journal.states().values()))["outcome"]["status"] == "rejected"
    assert not chain.sent
    with pytest.raises(Refused, match="already used"):
        _swap(engine)


@pytest.mark.parametrize("signal", ["1485.14", "1515.16"])
def test_one_percent_in_either_direction(cfg, owner, chain, signal):
    engine = _engine(cfg, owner, chain)
    _eligible(engine)
    with pytest.raises(Refused, match="more than 1%"):
        _swap(engine, caller_context={**SIGNAL, "signal_usd": signal})
    assert chain.simulations == 1 and not chain.sent


@pytest.mark.parametrize("signed", [False, True])
def test_fee_and_new_account_rent_checked_on_both_simulations(cfg, owner, chain, signed):
    engine = _engine(cfg, owner, chain)
    _eligible(engine)

    def admission():
        if not signed or chain.simulations:
            chain.state[txverify.ata_address(owner, ETH_MINT)] = None
            chain.mods[owner] = delta_native(-FEE - 2_039_280)

    with pytest.raises(Refused, match="including network fees and retained rent"):
        _swap(engine, admission=admission)
    assert chain.simulations == (2 if signed else 1)
    assert not chain.sent and not engine.journal.states()


def test_usdc_above_par_and_fee_together_exceed_cap(cfg, owner, chain):
    engine = _engine(cfg, owner, chain, usdc_price="1.00001")
    with pytest.raises(Refused, match="including network fees"):
        _swap(engine, live=False, caller_context=None)
    assert chain.simulations == 1 and not chain.sent


def test_cap_uses_nominal_floor_and_positive_marks_with_complete_evidence():
    guard = DailySpot(False, STAMP, Decimal("1500"))
    report = SimpleNamespace(
        eth_price_usd=Decimal("1515"),
        sol_price_usd=Decimal(100),
        in_usd=Decimal("9.98"),
        quote=SimpleNamespace(in_raw=USDC),
        token_in=resolve("USDC"),
    )
    evidence = {"fee_lamports": FEE, "retained_rent_lamports": 0}
    guard.verify(report, evidence, STAMP + 120)
    with pytest.raises(Refused, match="including network fees"):
        guard.verify(report, {**evidence, "fee_lamports": FEE + 1}, STAMP)
    for field in ("eth_price_usd", "sol_price_usd", "in_usd"):
        for invalid in (None, Decimal(0), Decimal("-1"), Decimal("NaN")):
            with pytest.raises(Refused, match="missing or invalid"):
                guard.verify(SimpleNamespace(**(vars(report) | {field: invalid})), evidence, STAMP)
    for field in evidence:
        for invalid in (None, True, -1, 0.1):
            with pytest.raises(Refused, match="measured network fees"):
                guard.verify(report, {**evidence, field: invalid}, STAMP)


@pytest.mark.parametrize("change", ["quote", "research", "stop", "browser", "override"])
def test_slow_or_failed_last_admission_is_definite_no_send(cfg, owner, chain, change):
    engine = _engine(cfg, owner, chain)
    _eligible(engine)
    now = STAMP
    engine.clock = lambda: now

    def admission():
        nonlocal now
        if not engine.journal.states():
            return
        if change == "quote":
            now += cfg.rails.max_quote_age_s + 1
        elif change == "research":
            gates.record_research_result(engine.root, cfg, TV_ETH_STRATEGY, "fail", "synthetic test", now=STAMP + 1)
        elif change == "stop":
            (engine.root / "KILL").touch()
        elif change == "override":
            cfg.gates.allow_failed_research_gate = True
        elif change == "browser":
            raise TimeoutError

    with pytest.raises(Refused, match="admission changed"):
        _swap(engine, admission=admission)
    assert next(iter(engine.journal.states().values()))["outcome"]["status"] == "rejected"
    assert not chain.sent and not engine.journal.unresolved()
