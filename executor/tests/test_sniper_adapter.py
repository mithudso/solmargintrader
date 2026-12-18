"""Exercise the standalone adapter against the real executor with a fake chain and temporary owner."""

from decimal import Decimal
from pathlib import Path

import pytest
from conftest import delta_native, delta_token, jup_http_for, make_engine, tx_json

from executor import config, gates, manager, txverify
from executor.registry import Context
from executor.tokens import USDC_MINT, WSOL_MINT


@pytest.fixture
def bot(monkeypatch, owner, cfg, chain):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2]))
    from sniper_bot.jupiter import Jupiter

    chain.mods[owner] = delta_native(11_100_000 - 10_000)
    chain.mods[txverify.ata_address(owner, USDC_MINT)] = delta_token(-1_000_000, USDC_MINT, owner)
    chain.tx_meta = tx_json(owner, 11_100_000 - 10_000, 10_000, {USDC_MINT: (100_000_000, 99_000_000)})
    http = jup_http_for(owner, USDC_MINT, WSOL_MINT, 1_000_000, out_amount=11_100_000)
    engine = make_engine(cfg, chain, http)
    monkeypatch.setattr(Context, "load", lambda: Context(cfg, engine))
    monkeypatch.setattr(config, "load_config", lambda **kw: cfg)
    return Jupiter


def test_dedicated_family_and_preview(bot, cfg, chain):
    from sniper_bot.engine import Blocked, Scope

    adapter = bot(Scope("jupiter", "SOL", 86400, "preview"))
    assert "sniper-v2" not in manager.capabilities(adapter.ctx.engine)["canonical_strategies"]
    adapter.reconcile(Decimal(0), None)
    request = dict(id="preview", side="buy", size="1", bar=86400)
    assert adapter.send(request, False, lambda: None) is None
    assert not chain.sent
    cfg.mode = "live"
    live = bot(Scope("jupiter", "SOL", 86400, "live"))
    with pytest.raises(Blocked, match="research gate"):
        live.plan(live.scope, "buy", Decimal(1), None)
    assert not chain.sent


def test_request_id_to_verified_owner_fill(bot, cfg, tmp_path, chain):
    from sniper_bot.engine import Blocked, Scope, tick

    cfg.mode = "live"
    scope = Scope("jupiter", "SOL", 86400, "live", Decimal(1))
    adapter = bot(scope)
    root = adapter.ctx.engine.root
    assert root.is_relative_to(tmp_path)
    for offset in range(50):
        gates.record_dry_run(root, cfg, "sniper-v2", now=1_799_900_000 + offset * 1800)
    gates.record_research_result(root, cfg, "sniper-v2", "pass", "synthetic fixture", now=1_799_999_900)
    state = tmp_path / "test-bot"
    state.mkdir(mode=0o700)
    approval = state / "live-jupiter.toml"
    approval.write_text(
        'mode="live"\nvenue="jupiter"\nasset="SOL"\nstep=86400\norder_usd="1"\n'
        f'account="{cfg.owner}"\nstrategy="sniper-v2"\nresearch_approved=true\nvalid_until=1800100000\n'
    )
    approval.chmod(0o600)

    def buy(asset, step):
        return dict(version=2, asset=asset, step=step, as_of=1_800_000_000 // step * step, weight=1, status="long")

    result = tick(state, scope, adapter, read=buy, clock=lambda: 1_800_000_000)
    assert result["action"] == "filled"
    assert Decimal(result["units"]) == Decimal("0.0111")
    assert Decimal(result["realized_less_fees"]) < 0
    assert tick(state, scope, adapter, read=buy, clock=lambda: 1_800_000_001)["action"] == "already-processed"
    with pytest.raises(Blocked, match="inventory"):
        adapter.reconcile(Decimal(0), None)
    assert len(chain.sent) == 1
