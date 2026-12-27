// Backtest runs: manifests, per-strategy metrics, equity curves, fills.
//
//   mongosh solmargintrader mongo/queries/05-backtests.js
//
// Three collections, split by cardinality rather than by topic:
//
//   backtest_runs   one document per run. The manifest is embedded because it is
//                   always read with the run, and the per-strategy metrics table is
//                   bounded by the strategies that ran.
//   equity_points   a time series collection. A curve is ~1,875 points per
//                   strategy; embedding four of them would be the unbounded-array
//                   antipattern and would make the curve unaggregatable.
//   trades          one document per fill.
//
// The manifest is what makes a number reproducible: costs, fill delay, seed,
// data checksum, library versions. Read it before trusting a Sharpe.

print("=== the runs on record ===");
printjson(
  db.backtest_runs
    .find({}, { _id: 1, asset: 1, interval: 1, mode: 1, "manifest.start": 1, "manifest.end": 1 })
    .toArray(),
);

print("\n=== what reproduces the run: the cost and execution settings ===");
const run = db.backtest_runs.findOne();
if (!run) {
  print("No backtest run is loaded; selected-run reports unavailable.");
  print("first and last few fills: unavailable without a selected run");
} else {
if (!db.equity_points.findOne({ "curve.run_id": run._id })) {
  print("No equity points match the selected run; curve report unavailable.");
}
// The first recorded value can already include entry costs. Only legacy
// exports without capital use the observed curve as a point-to-point report.
const capital = run.manifest.initial_capital;
const legacy = capital === undefined;
const initial = Number.isFinite(capital) && capital > 0 ? capital : null;
const basis = legacy ? "$first" : initial;
printjson({
  run: run._id,
  equityBasis: legacy ? "First observation" : initial === null ? "Invalid initial capital" : initial,
  bars: run.manifest.bar_count,
  fill_delay: run.manifest.fill_delay,
  leverage: run.manifest.leverage,
  costs: run.manifest.costs,
  data_checksum: run.manifest.data_checksum,
  periods_per_year: run.manifest.periods_per_year,
  sharpe_convention: run.manifest.sharpe_convention,
});

print("\n=== per-strategy results, buy-and-hold included on purpose ===");
// A strategy that cannot beat buy-and-hold has not earned anything, so the
// baseline stays in the table rather than being filtered out of the comparison.
printjson(run.results);

print("\n=== equity: start, end and worst drawdown per curve ===");
// $setWindowFields with an unbounded preceding window gives the running peak,
// which is what a drawdown is measured against.
printjson(
  db.equity_points
    .aggregate([
      { $match: { "curve.run_id": run._id } },
      {
        $setWindowFields: {
          partitionBy: "$curve.strategy",
          sortBy: { ts: 1 },
          output: {
            peak: { $max: "$equity", window: { documents: ["unbounded", "current"] } },
          },
        },
      },
      ...(!legacy ? [{ $addFields: {
        peak: initial === null ? null : { $max: ["$peak", initial] },
      } }] : []),
      // A zero peak has no percentage drawdown. Falling to zero from a
      // positive peak is still a complete loss.
      { $addFields: { drawdown: { $cond: [
        { $gt: ["$peak", 0] },
        { $divide: [{ $subtract: ["$equity", "$peak"] }, "$peak"] },
        null,
      ] } } },
      // Window calculations use ts internally but do not promise output order.
      { $sort: { ts: 1 } },
      {
        $group: {
          _id: "$curve.strategy",
          points: { $sum: 1 },
          first: { $first: "$equity" },
          last: { $last: "$equity" },
          maxDrawdownPct: { $min: { $multiply: ["$drawdown", 100] } },
        },
      },
      {
        $addFields: {
          totalReturnPct: {
            $cond: [
              { $gt: [basis, 0] },
              { $multiply: [{ $subtract: [{ $divide: ["$last", basis] }, 1] }, 100] },
              null,
            ],
          },
        },
      },
      { $sort: { totalReturnPct: -1 } },
    ])
    .toArray(),
);

print("\n=== fills per strategy, and what they cost ===");
const fillTotals = db.trades
    .aggregate([
      { $match: { run_id: run._id } },
      {
        $group: {
          _id: "$strategy",
          fills: { $sum: 1 },
          fees: { $sum: "$fee" },
          slippage: { $sum: "$slippage" },
          realised: { $sum: "$realized_pnl" },
        },
      },
      { $sort: { fills: -1, _id: 1 } },
    ])
    .toArray();
printjson(fillTotals);

print("\n=== why a fill happened: the reason field ===");
// `liquidation` and `final` are not signals. A run with liquidations is telling
// you something the Sharpe alone will not.
printjson(
  db.trades
    .aggregate([
      { $match: { run_id: run._id } },
      { $group: { _id: { strategy: "$strategy", reason: "$reason" }, n: { $sum: 1 } } },
      { $sort: { n: -1 } },
    ])
    .toArray(),
);

print("\n=== the first and last few fills of one strategy ===");
if (fillTotals.length) {
  // The CSV ordinal preserves execution order for same-time fills.
  const filter = { run_id: run._id, strategy: fillTotals[0]._id };
  const fields = { _id: 0, source_path: 0, source_sha256: 0, loaded_at: 0 };
  const sample = (direction) => db.trades.find(filter, fields)
    .sort({ ts: direction, source_row: direction }).limit(3).toArray();
  printjson({ strategy: filter.strategy, first: sample(1), last: sample(-1).reverse() });
} else {
  print("No trade rows match the selected run; fill reports unavailable.");
}

}
