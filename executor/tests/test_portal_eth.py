"""Offline coverage for the opt-in Portal ETH market and its wallet marks."""

from dataclasses import replace
from decimal import Decimal
from unittest.mock import Mock

import pytest
from conftest import PRICES, ata_create, swap_instructions
from test_authority import buyer, request
from test_quote import jupiter_request
from test_txverify import static

from executor import authority, manager
from executor.config import Config
from executor.errors import Refused
from executor.quote import fetch_report
from executor.tokens import ETH_MINT, USDC_MINT, USDT_MINT, WSOL_MINT, resolve, ui_to_raw


def test_eth_is_pinned_but_not_enabled_by_default():
    token = resolve("ETH")
    assert token.mint == "7vfCXTUXx5WJV5JADk17DUJ4ksgau7utNKj4b963voxs" == ETH_MINT
    assert resolve(ETH_MINT) == token and not token.stable
    assert ui_to_raw("0.00000001", token.decimals) == 1
    cfg = Config()
    assert cfg.mint_allowlist() == {WSOL_MINT, USDC_MINT}
    market = Mock()
    with pytest.raises(Refused, match="ETH not in rails.allowed_mints"):
        fetch_report(cfg, market, resolve("USDC"), token, 1_000_000, 50)
    market.quote.assert_not_called()
    cfg.rails.allowed_mints.append("ETH")
    market.prices.return_value = PRICES
    with pytest.raises(Refused, match="no independent price reference for ETH"):
        fetch_report(cfg, market, resolve("USDC"), token, 1_000_000, 50)


@pytest.mark.parametrize("pair", [(ETH_MINT, USDC_MINT), (USDC_MINT, ETH_MINT)])
def test_eth_direct_v1_uses_only_existing_verifiable_routes(pair, owner):
    jup, http, approved = jupiter_request(*pair)
    params = http.calls[0][2]
    assert params["instructionVersion"] == "V1" and params["onlyDirectRoutes"] == "true"
    assert set(params["dexes"].split(",")) == {"Raydium CLMM", "Whirlpool", "Meteora DLMM"}
    jup.build_swap(approved, owner, 1000)
    slippage = http.calls[1][2]["quoteResponse"]["slippageBps"]
    assert slippage == 49 and approved.slippage_bps == 50
    ixs = swap_instructions(owner, *pair, approved.in_raw, quoted=approved.out_raw, slippage=slippage)
    if pair[1] == ETH_MINT:
        ixs.insert(2, ata_create(owner, ETH_MINT))
    exp = dict(mint_in=pair[0], mint_out=pair[1], amount=approved.in_raw, min_out=approved.min_out_raw)
    (problems, _), _ = static(owner, ixs, **exp)
    assert not problems
    (problems, _), _ = static(owner, [ata_create(owner, USDT_MINT), *ixs], **exp)
    assert problems


def test_daily_strategy_excluded_from_manager(cfg, chain, owner):
    engine = buyer(cfg, chain, owner)
    assert authority.TV_ETH_STRATEGY == "tv-eth-daily"
    assert authority.TV_ETH_STRATEGY in authority.STRATEGIES
    assert manager.capabilities(engine)["canonical_strategies"] == ["dca", "grid", "momentum", "trend"]
    req = request(engine)
    req["scope"]["strategy"] = authority.TV_ETH_STRATEGY
    with pytest.raises(Refused, match="unsupported manager strategy"):
        manager.validate(engine, req)


@pytest.mark.parametrize(("cost", "price"), [("1", "1500"), ("15", "100")])
def test_portal_mark_and_basis_count_on_other_clients_sol_swap(cfg, chain, owner, cost, price):
    engine = buyer(cfg, chain, owner)
    wallet = engine.authority
    wallet.register("16", [{"root": str(wallet.client), "aware": True}], True)
    engine.jup.http.on("/price/v3", {**PRICES, ETH_MINT: {"usdPrice": price}})
    report = fetch_report(cfg, engine.jup, resolve("USDC"), resolve("SOL"), 1_000_000, 50)
    assert ETH_MINT in engine.jup.http.calls[-1][2]["ids"].split(",")
    assert report.eth_price_usd == Decimal(price)
    assert wallet.budget(report, 1_000_000_000, 5000, reserve=False) > 0
    wallet.journal.append("intent", "eth", strategy=authority.TV_ETH_STRATEGY, side="buy", base_mint=ETH_MINT)
    wallet.journal.append("sending", "eth", signature="fixture")
    wallet.journal.append(
        "result",
        "eth",
        status="confirmed",
        signature="fixture",
        base_raw=1_000_000,
        quote_usd=cost,
        fee_usd="0",
        fee_lamports=0,
    )
    wallet.save_anchor()
    # 0.01 ETH is marked at the greater of $15 market value and basis (and vice versa).
    with pytest.raises(Refused, match="portfolio cap"):
        wallet.budget(report, 1_000_000_000, 5000, reserve=False)
    for missing in (None, Decimal("NaN"), Decimal(0)):
        with pytest.raises(Refused, match="ETH position mark"):
            wallet.budget(replace(report, eth_price_usd=missing), 1_000_000_000, 5000, reserve=False)
    assert wallet.budget(report, 1_000_000_000, 5000, exit_only=True, reserve=False) > 0
