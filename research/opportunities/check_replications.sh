#!/usr/bin/env bash
# Full historical verification. Uses the caller's research Python, Node, public
# data services and the two existing local research captures. No trading client.
set -euo pipefail
cd "$(dirname "$0")/../.."
if [[ $# != 1 || $1 != --fetch ]]; then
    echo 'Pass --fetch to verify public histories and replay all archived studies.' >&2
    exit 2
fi
compare() {
    local result=$1
    shift
    echo "Replaying $result"
    "$@" | cmp - "research/results/$result.json"
}
run_study() {
    local module=$1
    shift
    "${PYTHON:-python3}" -m "research.opportunities.$module" "$@"
}
compare frontier_sources run_study market_archive
compare frontier_extra_sources run_study frontier_replication --fetch
for module in timing_replication risk_replication quote_replication perp_repricing; do
    compare "${module}_sources" run_study "$module" --fetch
done
compare funding_sources run_study quote_replication --fetch-funding
for module in timing_replication risk_replication risk_objective quote_replication perp_repricing; do
    compare "$module" run_study "$module"
done
for module in spot_repricing depth_complement cost_validation; do
    run_study "$module" --check
done
compare settlement_validation node research/opportunities/settlement_validation.mjs
echo 'All nine historical reports reproduced. No forward observations evaluated.'
