"""Verify the study's gap-preserving 1-minute Kraken OHLCVT inputs.

Only --fetch may contact Kraken. The ten compressed ranges total 473,803,818
bytes. Every published CSV must both match its pinned digest and roll back up to
the previously archived hourly market. No bar is fabricated for a missing trade.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
from pathlib import Path
from typing import NamedTuple
from zipfile import ZipFile

import numpy as np
import pandas as pd

from . import kraken_data
from .kraken_grid_plan import ARCHIVE_SHA

START = 1640995200  # 2022-01-01 UTC
STOP = 1790812800  # 2026-10-01 UTC, exclusive
BASE = "https://assets.kraken.com/marketing/institutions/Kraken_OHLCVT_Full.zip.part"


class Member(NamedTuple):
    part: int
    start: int
    length: int
    size: int
    compressed_sha256: str
    sha256: str
    study_sha256: str


# Raw DEFLATE offsets derived from the 2026 Q3 ZIP64 central directory,
# checked against the member names, local sizes and central CRC32 checksums.
MEMBERS = {
    "ADA": Member(
        0,
        249122177,
        45605884,
        149321217,
        "830144eba615b820bc5fdb870268c1828471bd2a46dffdc7b06620c4bf290fff",
        "251edbaf74462304c15801724d404d5a0459ffc427ecbe2b8c903d484d4404b6",
        "350b882188214b91806c05c0ac525084b890d7aa990ff2bdc4a9d3d0c82e47ce",
    ),
    "BCH": Member(
        0,
        1107363209,
        27226476,
        98251918,
        "b604dc78b9c621ba637d9068a6661e0eb5c0cdc1397b685657815ed814487809",
        "b6b887420686733f8e8cb95b6d9be61212f9d5ec795eb6c1e0e2a10e3b0bc643",
        "c57aaee366410d6931118e21246dc396e5a1b6741af181a16641b6b1055c18a0",
    ),
    "DOT": Member(
        0,
        1869477808,
        35449908,
        121276220,
        "9a08fbb7cc1e5768cdf877a9cb7ca03e09d7df8ff7758cde8a9494df841fb5e3",
        "55fc017af970ec87a7ec9d4ae4dfac394784a82dd47c7d190c1f33b5aa4b9bda",
        "c50d484536793c8852d48bb778b58efb867bdacff5d6524fd8f03942fff57068",
    ),
    "ETH": Member(
        1,
        460955893,
        78691894,
        257445376,
        "ce033e7fec6f133acfaac884c71643d0598cfc2e1f1b12b8ed49a70ef26a517d",
        "32c972ca99523a18cccbe55b55b6d9e41097eba13e05b12dfe406c6c5b7b9ae2",
        "b4cae461688da4aeb9a9183d1b56ddd06226f6175264eac5fefd9624972c3a1b",
    ),
    "LINK": Member(
        1,
        1998252472,
        35760818,
        118437717,
        "026f8cfbd2c4d91892df1cd1ed5d1e3daa7b0b4bf970d861c95982ed405cde18",
        "bad54980a627929a953c624b34e06f53619eec76d04139613355c544c6d39e37",
        "f65416115a0b39bf25042ecbb0de28eccde92e33c4dea4c91fd08bef183ce985",
    ),
    "LTC": Member(
        2,
        218597718,
        44875533,
        156914933,
        "00d37b155a9800382576e28a888b4420a97a38f0800c4cfc9e49a846f00b28a4",
        "682c9e09fe968e6fb6c2e6537f06a083eaa10408fa0e7d1cddfcf49ef8253aff",
        "a1ba39cceae0444da86ffd0e0fa86cd8299db6c14f20005225885041c54fa9fe",
    ),
    "SOL": Member(
        3,
        54960937,
        37796716,
        124273855,
        "7a3ed0aff7c97528ec4e3a1a5087628ba780d63ac3e2cd96be81c64420322726",
        "7cef00168f73f5b57ad5f8255a4e3b083381bbff7131289c1f5a92f093d94cd4",
        "211db47c092d208e768b0a6f689ccd446c02478ea7a50157268937a85993bf11",
    ),
    "BTC": Member(
        3,
        1990834867,
        89586345,
        298604224,
        "0246ef2df367ea5174bbf50a5139a911bd5cf27c7eef8293301957d951813f8a",
        "4e4f3fea9de2655e8da4751efbbf72c4c319447c337adf079c1bcd70a0c91e17",
        "26771d814dbac823859634c6e5d1dd3b4de8985c02faa0dab86120a2e1b49913",
    ),
    "XRP": Member(
        4,
        746824394,
        59219615,
        193545420,
        "8ddedb2ba630f0fa9b9e4bb81d5c4a291eab59ba10d44856daf57bc2c76a56f6",
        "3eb453bcab3d12a42e2fe22826ed8e50fca587e1a8f18614217ae73f9cab661e",
        "11e9c382b9af2e17148dd992f21c61ab2dc4ca71e34399335cb787519bc4d5ed",
    ),
    "ZEC": Member(
        4,
        1046726910,
        19590629,
        66757129,
        "2897579786223d18c60440d4c5dc2aa61c4c086d5ea44d97918f87cd5df22f8b",
        "ccd561e754d304b401aa1e9dcdddf9df49afe587e015552df859f5040edfb75f",
        "e4e140604119daddcbcf1db30ee54e2ffb7fd729f9bd36b6e21a16e11cbe60f4",
    ),
}


def source(coin: str) -> dict:
    pin = MEMBERS[coin]
    market = "XBT" if coin == "BTC" else coin
    return {
        **pin._asdict(),
        "url": f"{BASE}{pin.part:02d}",
        "name": f"{market}USD_1.csv",
    }


def clip(raw: bytes) -> bytes:
    """Keep exact source bytes from the first observation in the study onward."""
    # Every pinned pair printed a trade in the opening hour. The archive ends
    # at the study cutoff. Validation rejects late observations.
    for stamp in range(START, START + 3600, 60):
        marker = f"{stamp},".encode()
        if raw.startswith(marker):
            return raw
        start = raw.find(b"\n" + marker)
        if start >= 0:
            return raw[start + 1 :]
    raise ValueError("missing start of study")


def reconcile(csv: bytes, reference: bytes) -> dict:
    bars = pd.read_csv(io.BytesIO(csv), header=None)
    hourly = pd.read_csv(io.BytesIO(reference), header=None)
    if bars.shape[1] != 7 or hourly.shape[1] != 7:
        raise ValueError("expected OHLCVT")
    t = bars[0]
    if (
        t.dtype.kind not in "iu"
        or bars[6].dtype.kind not in "iu"
        or not t.is_monotonic_increasing
        or not t.is_unique
        or (t % 60).any()
        or not t.between(START, STOP - 1).all()
        or not np.isfinite(bars.to_numpy()).all()
        or (bars <= 0).any().any()
        or (bars[3] > np.minimum(bars[1], bars[4])).any()
        or (bars[2] < np.maximum(bars[1], bars[4])).any()
    ):
        raise ValueError("invalid Kraken minutes or study boundary")
    actual = bars.groupby(t // 3600 * 3600).agg(
        {1: "first", 2: "max", 3: "min", 4: "last", 5: "sum", 6: "sum"}
    )
    expected = hourly[hourly[0].between(START, STOP - 1)].set_index(0)
    compare = [1, 2, 3, 4, 6]
    if not actual.index.equals(expected.index) or not np.array_equal(
        actual[compare].to_numpy(), expected[compare].to_numpy()
    ):
        raise ValueError("hourly timestamps, prices or trade counts differ")
    # Published floating-point volume sums can differ with grouping order.
    if not np.allclose(actual[5], expected[5], rtol=1e-11, atol=1e-8):
        raise ValueError("hourly volume mismatch")
    return {
        "rows": len(bars),
        "first": int(t.iloc[0]),
        "last": int(t.iloc[-1]),
        "missing_minutes": (STOP - START) // 60 - len(bars),
        "matched_hours": len(expected),
        "trades": int(bars[6].sum()),
    }


def prepare(
    folder: Path, archive: ZipFile, coin: str, pins: dict, *, fetch: bool
) -> dict:
    record = source(coin)
    name = record["name"].removesuffix("_1.csv") + "_60.csv"
    reference = kraken_data.checked(archive.read("kraken-2026q3/" + name), pins[name])
    path = folder / f"{coin}.csv"
    acquire = fetch and not path.exists()
    data = clip(kraken_data.download(record)) if acquire else path.read_bytes()
    if hashlib.sha256(data).hexdigest() != record["study_sha256"]:
        raise ValueError(f"changed Kraken minute study bytes for {coin}")
    receipt = {
        **record,
        "hourly_sha256": pins[name]["sha256"],
        **reconcile(data, reference),
    }
    if acquire:
        with path.open("xb") as stream:
            stream.write(data)
    return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("hourly_archive", type=Path)
    parser.add_argument("directory", type=Path)
    parser.add_argument(
        "--fetch", action="store_true", help="download missing members only"
    )
    args = parser.parse_args()
    with args.hourly_archive.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != ARCHIVE_SHA:
            raise ValueError("unexpected Kraken hourly archive")
    manifest = kraken_data.SOURCES
    pins = {
        **json.loads(manifest.read_bytes()),
        **json.loads(manifest.with_name("btc_filter_sources.json").read_bytes()),
    }
    if args.fetch:
        args.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    with ZipFile(args.hourly_archive) as archive:
        markets = {
            coin: prepare(args.directory, archive, coin, pins, fetch=args.fetch)
            for coin in MEMBERS
        }
    result = {
        "hourly_archive_sha256": ARCHIVE_SHA,
        "window_utc_seconds": [START, STOP],
        "end_exclusive": True,
        "markets": markets,
    }
    receipt = args.directory / "manifest.json"
    if args.fetch and not receipt.exists():
        with receipt.open("x") as out:
            print(json.dumps(result, indent=2, sort_keys=True), file=out)
    if json.loads(receipt.read_bytes()) != result:
        raise ValueError("changed minute input receipt")
    print(
        "Verified",
        len(markets),
        "markets,",
        sum(v["rows"] for v in markets.values()),
        "minutes,",
        sum(v["matched_hours"] for v in markets.values()),
        "matching hours",
    )


if __name__ == "__main__":
    main()
