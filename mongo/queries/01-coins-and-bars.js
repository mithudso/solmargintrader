// Coins and price history.
//
//   mongosh solmargintrader mongo/queries/01-coins-and-bars.js
//
// `bars` is a native time series collection: `ts` is the time field and `series`
// the metaField. The same asset can have different venues, quotes and snapshots.
// Use the full checksum for grouping even when an output only displays a prefix.
const barSeriesKey = {
  asset: "$series.asset", interval: "$series.interval",
  source: "$series.source", pair: "$series.pair",
  frame_checksum: "$series.frame_checksum", path: "$series.source_path",
};

print("=== which series are loaded, and how stale is each ===");
// Group by the metaField. `$max: "$ts"` on a time series collection is the cheap
// direction -- the bucket catalogue already knows each bucket's time range.
printjson(
  db.bars
    .aggregate([
      {
        $group: {
          _id: barSeriesKey,
          bars: { $sum: 1 },
          first: { $min: "$ts" },
          last: { $max: "$ts" },
        },
      },
      { $sort: { _id: 1 } },
    ])
    .toArray(),
);

print("\n=== the latest 5 SOL daily bars across sources ===");
const asOf = new Date();
// Filtering the metaField first, then sorting on time, is the access pattern time
// series collections are built for.
printjson(
  db.bars
    .find(
      { "series.asset": "SOL", "series.interval": "1d", ts: { $lte: asOf } },
      { _id: 0, ts: 1, open: 1, high: 1, low: 1, close: 1, volume: 1,
        "series.source": 1, "series.pair": 1, "series.frame_checksum": 1 },
    )
    .sort({ ts: -1 })
    .limit(5)
    .toArray(),
);

print("\n=== return and realised range per series in the last 30 days ===");
const cutoff = new Date(asOf.getTime() - 30 * 24 * 3600 * 1000);
printjson(
  db.bars
    .aggregate([
      { $match: { "series.interval": "1d", ts: { $gte: cutoff, $lte: asOf } } },
      { $sort: { ts: 1 } },
      {
        $group: {
          _id: barSeriesKey,
          bars: { $sum: 1 },
          firstTs: { $first: "$ts" },
          lastTs: { $last: "$ts" },
          firstClose: { $first: "$close" },
          lastClose: { $last: "$close" },
          lowest: { $min: "$low" },
          highest: { $max: "$high" },
        },
      },
      {
        $addFields: {
          returnPct: { $cond: [
            { $and: [{ $gt: ["$lastTs", "$firstTs"] }, { $gt: ["$firstClose", 0] }] },
            { $multiply: [{ $subtract: [{ $divide: ["$lastClose", "$firstClose"] }, 1] }, 100] },
            null,
          ] },
          rangePct: { $cond: [
            { $gt: ["$lowest", 0] },
            { $multiply: [{ $divide: [{ $subtract: ["$highest", "$lowest"] }, "$lowest"] }, 100] },
            null,
          ] },
        },
      },
      { $sort: { returnPct: -1, _id: 1 } },
    ])
    .toArray(),
);

print("\n=== biggest single-day drops, all coins ===");
// $setWindowFields is how you reach the previous bar without pulling the series
// into the client. Partition by the series, order by time.
printjson(
  db.bars
    .aggregate([
      { $match: { "series.interval": "1d", ts: { $lte: asOf } } },
      {
        $setWindowFields: {
          partitionBy: barSeriesKey,
          sortBy: { ts: 1 },
          output: {
            prevClose: { $shift: { output: "$close", by: -1, default: null } },
            prevTs: { $shift: { output: "$ts", by: -1, default: null } },
          },
        },
      },
      { $match: { prevClose: { $gt: 0 }, $expr: { $eq: [{ $subtract: ["$ts", "$prevTs"] }, 86400000] } } },
      {
        $addFields: {
          changePct: {
            $multiply: [{ $subtract: [{ $divide: ["$close", "$prevClose"] }, 1] }, 100],
          },
        },
      },
      { $match: { changePct: { $lt: 0 } } },
      { $sort: { changePct: 1 } },
      { $limit: 5 },
      { $project: { _id: 0, asset: "$series.asset", source: "$series.source", pair: "$series.pair",
        frame_checksum: "$series.frame_checksum", ts: 1, prevClose: 1, close: 1, changePct: 1 } },
    ])
    .toArray(),
);

print("\n=== the JLP spot snapshot, which is NOT a bar series ===");
// Deliberately a separate collection: different columns, no OHLCV, irregular.
// `research/scripts/decide.py` refuses to read it as bars; see docs/known-issues.md.
printjson(db.spot_prices.find({}, { _id: 0, loaded_at: 0 }).toArray());
