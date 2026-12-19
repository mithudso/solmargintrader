"""Check the offline dashboard against a paper ledger without collecting prices."""

import json
import shutil
import subprocess
import unittest

from research.opportunities import kraken_grid_paper as paper
from research.opportunities import kraken_grid_paper_report as dashboard


def waiting():
    study = paper.protocol(1797660000)
    data = {"until": study["start"] - 3600, "tape": {"BCH": [], "LTC": []}}
    return paper.evaluate(study, data, study["registered"])


class Dashboard(unittest.TestCase):
    def test_complete_sheets_including_shared_holds(self):
        report = waiting()
        report["accounts"].reverse()
        for a in report["accounts"]:
            if (
                a["strategy"] == "hold"
                and a["universe"] == "BCH"
                and a["model"] == "base"
            ):
                a.update(equity_usd=2400, return_pct=-4, fills=3)
        page = dashboard.render(report)
        self.assertEqual(page.count("<table>"), 6)
        self.assertEqual(page.count("<caption>"), 6)
        self.assertEqual(page.count('<th scope="row">'), 30)
        self.assertEqual(page.count(">Hold</th>"), 6)
        self.assertEqual(page.count("−4.00%"), 2)
        self.assertIn("Simulated fills<b>3</b>", page)
        self.assertIn("No live orders", page)
        self.assertIn("168 warm-up", page)
        self.assertIn("Decision pending", page)
        self.assertNotIn("Passed both fill models", page)

    def test_terminal_and_inconclusive_states(self):
        report = waiting()
        report.update(status="collecting", hours=2159, passed_both=["BCH-25-81-trend"])
        for p in report["comparisons"]:
            p.update(qualified=["trend"], interaction_pp=0.75)
        interim = dashboard.render(report)
        self.assertIn("+0.75 pp", interim)
        self.assertNotIn("Passed this model", interim)
        self.assertNotIn("BCH-25-81-trend", interim)
        report.update(status="inconclusive", hours=2160)
        self.assertIn("Decision withheld", dashboard.render(report))
        report.update(status="complete")
        page = dashboard.render(report)
        self.assertIn("Passed this model · Trend", page)
        self.assertIn("Passed both fill models", page)
        self.assertIn("BCH-25-81-trend", page)
        report.update(passed_both=[])
        self.assertIn("models</strong> · None", dashboard.render(report))

    def test_unmatched_or_duplicated_panels_are_rejected(self):
        report = waiting()
        report["comparisons"][0]["target_bp"] = 123
        with self.assertRaisesRegex(ValueError, "unmatched"):
            dashboard.render(report)
        report["comparisons"][0] = report["comparisons"][1]
        with self.assertRaisesRegex(ValueError, "duplicate"):
            dashboard.render(report)

    def test_no_external_resources_or_unescaped_data(self):
        report = waiting()
        report["protocol_sha256"] = '</code><img src="bad">'
        page = dashboard.render(report)
        self.assertIn("&lt;img", page)
        self.assertNotIn("<img", page)
        self.assertNotIn(" src=", page.replace("&lt;img src=", ""))
        self.assertIn("default-src 'none'", page)
        self.assertNotIn("fetch(", page)

    @unittest.skipUnless(shutil.which("node"), "JavaScript runtime unavailable")
    def test_age_warning_pause_and_local_reload(self):
        # Simulated wall clock, no browser, timers, filesystem or network required.
        js = (
            """
const assert=require("node:assert/strict");
const timers={},stale={},refresh={};
const setInterval=(f,n)=>{timers[n]=f};
let loads=0;
const location={protocol:"file:",reload:()=>loads++};
const dataset={status:"waiting",start:"2026-12-19T01:00:00Z",updated:"2026-12-19T01:15:00Z",through:"2026-12-18T00:00:00Z"};
const document={body:{dataset},getElementById:id=>({stale,refresh}[id])};
Date.now=()=>Date.parse("2026-12-19T02:00:00Z");
"""
            + dashboard._SCRIPT
            + """
assert(stale.hidden);
Date.now=()=>Date.parse("2026-12-19T03:01:00Z");
timers[60000](); assert(!stale.hidden); assert.match(stale.textContent,/Stale observations/);
Date.now=()=>Date.parse("2026-12-19T04:00:00Z");
timers[60000](); assert.match(stale.textContent,/Stale report/);
refresh.onclick(); timers[300000](); assert.equal(loads,0);
refresh.onclick(); timers[300000](); assert.equal(loads,1);
console.log(JSON.stringify({ok:true}));
"""
        )
        result = subprocess.run(
            ["node", "-e", js], capture_output=True, text=True, check=True, timeout=10
        )
        self.assertTrue(json.loads(result.stdout)["ok"])
