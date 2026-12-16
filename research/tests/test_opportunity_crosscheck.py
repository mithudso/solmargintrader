"""Integrity and sign checks for historical opportunity comparisons."""

import io
import json
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

from research.opportunities.flow_check import flow
from research.opportunities.spot_check import fetch, samples


class CrossCheckTests(unittest.TestCase):
    def test_quote_changes(self):
        quotes = np.array(
            [
                [[10, 1], [12, 1]],
                [[10, 2], [12, 1]],
                [[10, 2], [11, 1]],
                [[9, 2], [11, 1]],
                [[9, 2], [12, 1]],
            ]
        )
        np.testing.assert_allclose(flow(quotes), [1 / 5, -1 / 6, -2 / 6, 1 / 6])

    @patch("research.opportunities.spot_check.urlopen")
    def test_duplicate_rejected(self, request):
        index = pd.date_range("2022-01-01", periods=2, tz="UTC")
        row = [1640995200, 1, 2, 1, 2, 10]
        request.return_value = io.BytesIO(json.dumps([row, row]).encode())
        with self.assertRaisesRegex(ValueError, "duplicate"):
            fetch("SOL", index)

    @patch("research.opportunities.spot_check.fetch")
    def test_gap_rejected(self, source):
        def missing(asset, index):
            frame = pd.DataFrame(
                1.0, index=index, columns=["open", "close", "low", "high", "volume"]
            )
            frame.iloc[100] = np.nan
            return frame

        source.side_effect = missing
        with self.assertRaisesRegex(ValueError, "OHLCV"):
            next(samples())
