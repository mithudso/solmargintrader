"""Offline report contracts. No browser, market access or installed state."""

import base64
import hashlib
import json
import unittest
from html import escape

from eth_perps.study_report import render


def plan(net, entry="New direction alone"):
    metric = {"n": 25, "net": net, "stress": net - 2, "drawdown": 9.2, "wins": 15}
    return {
        "side": "long",
        "entry": entry,
        "stop": 0.03,
        "target": 0.09,
        "days": 12,
        "on_flat": True,
        "history": metric,
        "train": dict(metric, net=net / 2),
        "validation": dict(metric, n=4, wins=3, net=2.5),
        "audit": dict(metric, n=3, wins=2, net=1.4),
    }


def fixture():
    base = {
        "id": "core.ma",
        "title": "SMA",
        "rule": "Long while the fast average is higher.",
        "reason": "Passed paper checks",
        "best": plan(12),
        "selected": plan(10, "All four votes"),
        "approved": True,
        "alias": None,
    }
    rows = [
        base,
        dict(
            base,
            id="core.fast",
            title="Fast",
            reason="Weak training results",
            best=plan(15),
            selected=plan(-10),
            approved=False,
        ),
        dict(base, id="core.copy", title="Same path", alias=base["id"]),
        dict(
            base,
            id="tv.none",
            title="No signal",
            best=None,
            selected=None,
            reason="No completed trade",
            approved=False,
        ),
        dict(
            base,
            id="peer",
            title="Peers",
            best=None,
            selected=None,
            reason="No peer data",
            approved=False,
            unavailable=True,
        ),
    ]
    market = {
        "first": "2025-01-01",
        "last": "2025-10-27",
        "bars": 300,
        "trials": 100,
        "unique": 3,
        "validation_start": "2025-06-30",
        "audit_start": "2025-08-29",
        "strategies": rows,
        "approved": ["core.ma"],
    }
    return {
        "version": "2.0.0",
        "markets": {
            "BTC": dict(market, strategies=rows[-2:], approved=[]),
            "ZEC": market,
        },
    }


class ReportTests(unittest.TestCase):
    def test_original_markets_group_in_mixed_and_focused_reports(self):
        payload = fixture()
        markets = payload["markets"]
        markets["SOL"] = markets["ETH"] = markets["BTC"]

        def embedded():
            raw = render(payload).split('id="data">')[1].split("</script>")[0]
            return json.loads(raw)

        original = ["BTC", "ETH", "SOL"]
        both = embedded()
        self.assertEqual(both["groups"], {"new": ["ZEC"], "original": original})
        self.assertEqual(list(both["markets"]), ["ZEC", *original])
        del markets["ZEC"]
        self.assertEqual(embedded()["groups"], {"original": original})
        payload["markets"] = {"OTHER": markets["BTC"]}
        self.assertEqual(embedded()["groups"], {})
        self.assertIn("OTHER", embedded()["markets"])

    def test_historical_winner_separate_from_paper_eligibility(self):
        report = render(fixture())
        summary = report.split('<tbody id="summary">')[1].split("</tbody>")[0]
        self.assertLess(summary.index("ZEC"), summary.index("BTC"))
        self.assertIn('data-id="core.fast"', summary)
        self.assertIn("+15.00", summary)
        self.assertIn("Ineligible rule", summary)
        self.assertIn("1 eligible", summary)
        self.assertIn("No closed trades", summary)
        self.assertIn("None eligible", summary)
        for key in ("market", "period", "filter", "sort", "search", "detail"):
            self.assertIn(f'id="{key}"', report)

    def test_labels_are_inert_and_data_round_trips(self):
        payload = fixture()
        label = 'One "</script><b> & two'
        payload["markets"]["ZEC"]["strategies"][1].update(
            title=label, id=label, rule=label
        )
        report = render(payload)
        self.assertNotIn(label, report)
        self.assertIn(escape(label), report)
        self.assertNotIn("innerHTML", report)
        self.assertNotIn("<script src=", report)
        self.assertEqual(report.count("</script>"), 2)
        raw = report.split('id="data">')[1].split("</script>")[0]
        self.assertEqual(json.loads(raw)["markets"], payload["markets"])
        script = report.split("<script>")[1].split("</script>")[0]
        digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
        self.assertIn(f"script-src 'sha256-{digest}'", report)

    def test_negative_leader_and_invalid_numbers(self):
        payload = fixture()
        rows = payload["markets"]["ZEC"]["strategies"]
        for row in rows:
            if row["best"]:
                row["best"] = plan(-1)
        self.assertIn("No profitable result", render(payload))
        rows[0]["best"]["train"]["net"] = float("nan")
        with self.assertRaises(ValueError):
            render(payload)
