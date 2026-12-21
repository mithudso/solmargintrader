"""TradingView signal, executor dispatch and replay tests. No browser or real wallet."""

import json
import time
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import Mock

import pytest
from conftest import token_account

from executor.errors import Refused
from executor.registry import Context
from executor.tokens import ETH_MINT, USDC_MINT


def alert(buy=True, **extra):
    return json.dumps(
        {
            "strategy": "ethusd-jupiter-spot-v1.6.2",
            "symbol": "KRAKEN:ETHUSD",
            "interval": "1D",
            "price": "1500",
            "timestamp": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "event": "open_long" if buy else "close_long",
            "side": "buy" if buy else "sell",
            "from": "flat" if buy else "long",
            "to": "long" if buy else "flat",
            "id": "Long" if buy else "Long bracket",
            **extra,
        }
    )


@pytest.fixture
def receiver(monkeypatch, tmp_path, cfg):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2]))
    import jupiter_daily as app

    engine = Mock(root=tmp_path)
    cfg.mode = "live"
    ctx = Context(cfg, engine)
    monkeypatch.setattr(app, "OWNER_SOLANA", cfg.owner)
    monkeypatch.setattr(app, "load_config", lambda **kw: cfg)
    for name in ("soak_status", "research_status"):
        monkeypatch.setattr(app.gates, name, lambda *args: (True, "synthetic only"))
    journal = engine.authority.journal
    journal.corrupt_lines.return_value = 0
    journal.unresolved.return_value = []
    journal.states.return_value = {}
    engine.rpc.accounts.return_value = [token_account(ETH_MINT, cfg.owner, 1000)]
    return app, ctx


def test_roundtrip(receiver, monkeypatch):
    app, ctx = receiver
    engine = ctx.engine
    start = time.time() - 60
    journal = engine.authority.journal
    buys = []

    def swap(frm, to, size, **kw):
        assert kw["strategy"] == "tv-eth-daily" and kw["live"] is True
        sell = kw["exit_only"]
        if sell:
            assert (frm, to, size) == ("ETH", "USDC", "0.00600000")
        else:
            assert (frm, to, size) == ("USDC", "ETH", "9")
            buys.append(size)
        kw["admission"]()
        intent = {
            "side": "sell" if sell else "buy",
            "strategy": app.FAMILY,
            "caller_request_id": kw["request_id"],
            "base_mint": ETH_MINT,
        }
        journal.unresolved.return_value = [{"state": "sending", "intent": intent}]
        kw["admission"]()
        journal.unresolved.return_value = []
        journal.states.return_value[str(sell)] = {
            "intent": intent,
            "outcome": {"status": "confirmed", "base_raw": 600000, "quote_usd": "9", "ts": int(sell) + 1},
        }
        engine.rpc.accounts.return_value = [token_account(ETH_MINT, ctx.cfg.owner, 1000 if sell else 601000)]
        return {
            "request_id": kw["request_id"],
            "signature": "test",
            "strategy": app.FAMILY,
            "post_verify_ok": True,
            "sent": True,
            "out_raw": 600000,
            "in_raw": 600000 if sell else 9000000,
        }

    engine.swap.side_effect = swap
    for side, expected in [
        (False, "ignored"),
        (True, "holding"),
        (True, "ignored"),
        (False, "closed"),
        (True, "reserved"),
    ]:
        raw = alert(side)
        monkeypatch.setattr(app, "messages", lambda _layout, message=raw: [message])
        assert app.trade(ctx, "fixture", raw, started=start) == expected
    assert buys == ["9"]
    assert engine.swap.call_count == 2


def test_read_only_signal_separation_and_safety(receiver, monkeypatch):
    app, ctx = receiver
    wrong = [
        alert(strategy="ethusd-spot-once-v1.6.1"),
        alert(side="sell"),
        alert(event="close_short"),
        alert(symbol="JUPITER:ETHUSD"),
        alert(amount="50"),
    ]
    assert app.candidate(wrong, time.time(), strategy=app.SIGNAL) is None
    assert app.candidate([alert()], time.time()) is None
    assert app.trade(ctx, "test", alert(), started=time.time() + 10) == "ignored"
    ctx.cfg.mode = "dry-run"
    with pytest.raises(Refused):
        app.ready(ctx)
    ctx.cfg.mode = "live"
    monkeypatch.setattr(app.gates, "research_status", lambda *args: (False, "missing"))
    with pytest.raises(Refused):
        app.ready(ctx)
    app.ready(ctx, exit_only=True)
    ctx.engine.swap.assert_not_called()
    ctx.engine.swap.return_value = {"mode": "dry-run", "would_send": True, "sent": False}
    assert app.simulate(ctx) == "simulated"
    ctx.engine.swap.assert_called_once_with("USDC", "ETH", "9", strategy=app.FAMILY, live=False)


def test_wrong_inventory_or_unresolved(receiver):
    app, ctx = receiver
    ctx.engine.rpc.accounts.return_value = [token_account(USDC_MINT, ctx.cfg.owner, 10)]
    with pytest.raises(Refused):
        app.balance(ctx.engine, ctx.cfg.owner)
    ctx.engine.authority.journal.unresolved.return_value = [{"state": "unknown"}]
    with pytest.raises(Refused):
        app.inventory(ctx.engine, "req")


def test_ambiguous_submission_cannot_repeat(receiver):
    app, ctx = receiver
    ctx.engine.swap.side_effect = TimeoutError
    with pytest.raises(TimeoutError):
        app.trade(ctx, "test", alert(), started=time.time() - 30)
    assert app.trade(ctx, "test", alert(), started=time.time() - 30) == "reserved"
    assert ctx.engine.swap.call_count == 1


@pytest.mark.parametrize("gate", ["soak_hours", "min_dry_runs"])
def test_disabled_soak_never_reserves_entry(receiver, gate):
    app, ctx = receiver
    setattr(ctx.cfg.gates, gate, 0)
    with pytest.raises(Refused, match="soak"):
        app.trade(ctx, "test", alert(), started=time.time() - 30)
    assert not (ctx.engine.root / "tv-eth-daily.buy").exists()
    ctx.engine.swap.assert_not_called()


def test_observer_recovers_from_missing_tab_without_wallet(receiver, monkeypatch, capsys):
    app, ctx = receiver
    raw = alert()
    monkeypatch.setattr(app, "messages", Mock(side_effect=[ValueError(), [], [raw], [raw]]))
    monkeypatch.setattr(app.time, "sleep", Mock(side_effect=[None, None, None, KeyboardInterrupt]))
    monkeypatch.setattr(app.Context, "load", Mock(side_effect=AssertionError))
    monkeypatch.setattr(app.sys, "argv", ["jupiter_daily", "observe", "--layout", "fixture"])
    with pytest.raises(KeyboardInterrupt):
        app.main()
    out = capsys.readouterr().out
    assert "Chart unavailable" in out and "Chart available again" in out
    assert out.count('"buy"') == 1 and "Trading disabled" in out
    app.Context.load.assert_not_called()
    ctx.engine.swap.assert_not_called()


def test_scheduled_simulation_stops_and_never_promotes(receiver, monkeypatch):
    app, ctx = receiver
    ctx.cfg.rails.allowed_mints = ["ETH", "USDC"]
    with pytest.raises(Refused):
        app.soak_tick(ctx)
    ctx.cfg.mode = "dry-run"
    assert app.soak_tick(ctx) is None  # configured soak complete
    ctx.engine.swap.assert_not_called()
    monkeypatch.setattr(app.gates, "soak_status", lambda *args: (False, "pending"))
    ctx.engine.swap.return_value = {"mode": "dry-run", "would_send": True, "sent": False}
    assert app.soak_tick(ctx) == "simulated"
    ctx.engine.swap.assert_called_once_with("USDC", "ETH", "9", strategy=app.FAMILY, live=False)
    (ctx.engine.root / "tv-eth-daily.buy").touch()
    with pytest.raises(Refused):
        app.soak_tick(ctx)
    assert ctx.engine.swap.call_count == 1
