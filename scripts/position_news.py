"""Subscribe to public market feeds and serve bounded news observations to Perps.

No signing code, browser control or order endpoint. All times are UTC epoch seconds.
"""

from __future__ import annotations

import argparse
import contextlib
import email.utils
import fcntl
import hashlib
import html
import http.client
import json
import os
import plistlib
import re
import sqlite3
import struct
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

PROVIDER_ERRORS = (
    OSError,
    http.client.HTTPException,
    ValueError,
    TypeError,
    KeyError,
    ET.ParseError,
    OverflowError,
)
VERSION = "1.0.0"
HOME = Path.home() / ".local/share/solmargintrader/position-news"
LABEL = "io.skaas.solmargintrader.position-news"
HOST = "com.mitchhudson.solmargintrader_news"
INTERVAL = 120
MAX_BYTES = 1_048_576
MAX_AGE = 900
# Subscription IDs, publisher hosts and endpoints are reviewed together.
FEEDS = {
    "coindesk": ("www.coindesk.com", "https://www.coindesk.com/arc/outboundfeeds/rss/"),
    "cointelegraph": ("cointelegraph.com", "https://cointelegraph.com/rss"),
    "decrypt": ("decrypt.co", "https://decrypt.co/feed"),
    "cryptoslate": ("cryptoslate.com", "https://cryptoslate.com/feed/"),
    "cnbc": ("www.cnbc.com", "https://www.cnbc.com/id/100003114/device/rss/rss.html"),
    "marketwatch": (
        "www.marketwatch.com",
        "https://feeds.content.dowjones.io/public/rss/mw_topstories",
    ),
    "fed": (
        "www.federalreserve.gov",
        "https://www.federalreserve.gov/feeds/press_monetary.xml",
    ),
    "sec": ("www.sec.gov", "https://www.sec.gov/news/pressreleases.rss"),
}
# An ambiguous English word alone is never an asset. Unknown tickers require
# a cashtag and stay advisory. Macro events apply to the held coin only.
ASSETS = {
    "BTC": r"bitcoin|BTC",
    "ETH": r"ether(?:eum)?|ETH",
    "SOL": r"solana|SOL",
    "ZEC": r"zcash|ZEC",
    "HYPE": r"hyperliquid|\$HYPE|HYPE token",
    "BNB": r"BNB(?: chain)?|binance coin",
    "NEAR": r"near protocol|\$NEAR|NEAR token",
    "ANT": r"\$ANT|ANT token",
    "XRP": r"XRP",
    "DOGE": r"dogecoin|DOGE",
    "ADA": r"cardano|\$ADA",
    "AVAX": r"avalanche network|AVAX",
    "SUI": r"sui network|\$SUI|SUI token",
    "LINK": r"chainlink|\$LINK",
    "LTC": r"litecoin|LTC",
    "DOT": r"polkadot|\$DOT",
    "TRX": r"tron network|TRX",
}
FILTER = re.compile(
    r"\?|\b(?:if|could|may|might|would|should|rumou?rs?|reports? of|expected|likely|possible|"
    r"predicts?|prediction|forecast|speculation|considering|plans? to|seeks?|proposal|proposed|"
    r"no|not|never|denies|deny|fake|false|hoax|debunked|avoids?|recovery|restored|resolved|"
    r"resumes?|ends?|reverses?|after|since|last year|anniversary|recap|explainer|opinion|"
    r"sponsored|presale|giveaway|price target|price analysis|analysis|here.s why|how to)\b|n['’]t\b",
    re.IGNORECASE,
)
# Require the coin to be the subject of the event. A theft denominated in
# BTC or an app on Solana is not a network breach.
EVENTS = {
    "halt": r"COIN(?: network| blockchain| chain)? (?:halts (?:block production|transactions)|stops producing blocks|suffers (?:a |an )?(?:major )?outage|network goes down)\b",
    "breach": r"COIN(?: network| blockchain| chain| protocol)? (?:hacked|exploited|is hacked|is exploited|suffers (?:a |an )?(?:hack|exploit|breach))\b",
    "delist": r"(?:coinbase|kraken|binance|okx) (?:delists|suspends trading (?:in|of)) COIN\b",
    "etf_rejected": r"(?:SEC rejects (?:a |the )?(?:spot )?COIN ETFs?|(?:spot )?COIN ETF (?:is )?rejected by (?:the )?SEC)\b",
    "etf_approved": r"(?:SEC approves (?:a |the )?(?:spot )?COIN ETFs?|(?:spot )?COIN ETF (?:is )?approved by (?:the )?SEC)\b",
    "list": r"(?:coinbase|kraken|binance|okx) (?:lists|begins trading) COIN\b",
}
FED = re.compile(
    r"\b(?:federal reserve|fed|fomc) (raises|hikes|cuts|lowers) (?:the )?(?:key |interest |benchmark |policy |target )*rates?\b",
    re.IGNORECASE,
)


def classify(title: str) -> tuple[str, str] | None:
    coins = {
        symbol
        for symbol, pattern in ASSETS.items()
        if re.search(r"(?<!\w)(?:" + pattern + r")\b", title, re.IGNORECASE)
    }
    coins.update(re.findall(r"\$([A-Z][A-Z0-9]{1,10})\b", title))
    disputed = re.search(
        r"\b(?:correction|corrected|denies|debunked|false|hoax|resolved|restored|resumes?|reverses?|retracted)\b",
        title,
        re.IGNORECASE,
    )
    if (
        disputed
        and not coins
        and re.search(r"\b(?:federal reserve|fed|fomc)\b", title, re.IGNORECASE)
    ):
        return "*", "disputed"
    if disputed and len(coins) == 1:
        return coins.pop(), "disputed"
    if FILTER.search(title) or disputed:
        return None
    macro = FED.search(title)
    if macro and not coins:
        return "*", "rate_cut" if macro[1].lower() in (
            "cuts",
            "lowers",
        ) else "rate_hike"
    if len(coins) != 1 or macro:
        return None
    symbol = coins.pop()
    if symbol in ASSETS:
        token = r"(?<!\w)(?:" + ASSETS[symbol] + r")"
        hits = [
            key
            for key, expr in EVENTS.items()
            if re.search(r"(?<!\w)" + expr.replace("COIN", token), title, re.IGNORECASE)
        ]
        if len(hits) == 1:
            if hits[0] in ("delist", "list"):
                venue = re.search(
                    r"\b(coinbase|kraken|binance|okx) (?:delists|suspends trading|lists|begins trading)\b",
                    title,
                    re.IGNORECASE,
                )
                return (symbol, hits[0] + "_" + venue[1].lower()) if venue else None
            return symbol, hits[0]
    return symbol, "mention"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def fetch(url: str, headers: dict) -> tuple[bytes | None, str]:
    request = urllib.request.Request(
        url, headers={"User-Agent": "SolMarginTrader-News/1.0 RSS", **headers}
    )
    try:
        with urllib.request.build_opener(NoRedirect).open(
            request, timeout=7
        ) as response:
            data = response.read(MAX_BYTES + 1)
            if (
                response.status != 200
                or response.url != url
                or not data
                or len(data) > MAX_BYTES
            ):
                raise ValueError("unexpected response")
            return data, response.headers.get("ETag", "")[:200]
    except urllib.error.HTTPError as error:
        if error.code == 304 and headers.get("If-None-Match"):
            return None, headers["If-None-Match"]
        raise


def parse(source: str, data: bytes, now: int) -> list[tuple]:
    if (
        len(data) > MAX_BYTES
        or b"\x00" in data
        or re.search(rb"<!\s*(DOCTYPE|ENTITY)", data, re.IGNORECASE)
    ):
        raise ValueError("unsupported feed")
    rows = ET.fromstring(data.decode("utf-8-sig")).findall("./channel/item")
    if not 1 <= len(rows) <= 500:
        raise ValueError("missing or excessive items")
    results = []
    for row in rows:
        try:
            stamp = email.utils.parsedate_to_datetime(row.findtext("pubDate") or "")
            if stamp.tzinfo is None:
                continue
            published = int(stamp.timestamp())
            title = " ".join(html.unescape(row.findtext("title") or "").split())
            url = urllib.parse.urlsplit((row.findtext("link") or "").strip())
            if (
                url.scheme != "https"
                or url.netloc != FEEDS[source][0]
                or len(url.path) > 500
                or len(url.path) < 2
                or not 4 <= len(title) <= 320
                or not 0 < published <= now
            ):
                continue
            link = url._replace(query="", fragment="").geturl()
            # Keep the original publication and first observation even if the
            # feed later rewrites the headline, URL parameters or date.
            identity = re.sub(r"[\W_]", "", title.casefold())
            digest = hashlib.sha256(identity.encode()).hexdigest()[:24]
            symbol, kind = classify(title) or ("", "ignored")
            results.append((source, link, digest, published, now, symbol, kind, title))
        except (ValueError, OverflowError, TypeError, IndexError):
            continue
    if not results:
        raise ValueError("no valid articles")
    return results


def database(home: Path) -> sqlite3.Connection:
    home.mkdir(mode=0o700, parents=True, exist_ok=True)
    if (
        home.is_symlink()
        or home.stat().st_uid != os.getuid()
        or home.stat().st_mode & 0o077
    ):
        raise ValueError("private news directory required")
    db = sqlite3.connect(home / "news.sqlite3", timeout=3)
    db.row_factory = sqlite3.Row
    db.executescript("""
        CREATE TABLE IF NOT EXISTS feeds (
            source TEXT PRIMARY KEY, enabled INTEGER DEFAULT 1, checked INTEGER DEFAULT 0,
            success INTEGER DEFAULT 0, etag TEXT DEFAULT '', errors INTEGER DEFAULT 0,
            count INTEGER DEFAULT 0, issue TEXT DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS articles (
            source TEXT, link TEXT PRIMARY KEY, id TEXT, published INTEGER, seen INTEGER,
            asset TEXT, kind TEXT, title TEXT, UNIQUE(source, id)
        );
        CREATE INDEX IF NOT EXISTS by_time ON articles(published);
        CREATE TABLE IF NOT EXISTS extra (asset TEXT PRIMARY KEY);
        CREATE TABLE IF NOT EXISTS watch (asset TEXT, side TEXT, checked INTEGER);
        CREATE TABLE IF NOT EXISTS matches (
            symbol TEXT, side TEXT, source TEXT, id TEXT, kind TEXT, observed INTEGER,
            PRIMARY KEY(symbol, side, source, id, kind)
        );
        CREATE TABLE IF NOT EXISTS runs (id INTEGER PRIMARY KEY CHECK(id=1), at INTEGER, gum TEXT);
    """)
    with db:
        db.executemany(
            "INSERT OR IGNORE INTO feeds(source) VALUES (?)", [(s,) for s in FEEDS]
        )
    return db


def positions(owner: str, read=fetch) -> list[tuple[str, str]]:
    """Advisory discovery only. Never use a watchlist to identify an order."""

    def get(path: str) -> dict | list:
        data, _ = read(
            "https://api.gum.ag/perps/tradingAccount" + path, {"X-PUBKEY": owner}
        )
        return json.loads(data)

    if not re.fullmatch(r"[1-9A-HJ-NP-Za-km-z]{32,44}", owner):
        raise ValueError("invalid public owner")
    data = get("")
    accounts = data["accounts"]
    if not isinstance(accounts, list) or data["exists"] is not bool(accounts):
        raise ValueError("account list unavailable")
    result = []
    for account in accounts:
        if account["isolated"] is True:
            continue  # The parent includes its isolated holdings.
        address = account["pubkey"]
        if account["isolated"] is not False or not re.fullmatch(
            r"[1-9A-HJ-NP-Za-km-z]{32,44}", address
        ):
            raise ValueError("unexpected account")
        rows = get(f"/{address}/positions")
        if not isinstance(rows, list):
            raise TypeError("positions unavailable")
        for row in rows:
            if not re.fullmatch(r"[A-Z][A-Z0-9]{0,11}", row["symbol"]):
                raise ValueError("unknown asset")
            result.append((row["symbol"], {"Bid": "long", "Ask": "short"}[row["side"]]))
    return result


def poll(
    db: sqlite3.Connection, owner: str | None, read=fetch, clock=time.time
) -> None:
    start = int(clock())
    feeds = [
        dict(r)
        for r in db.execute("SELECT * FROM feeds WHERE enabled=1")
        if start - r["checked"] >= INTERVAL * 2 ** min(4, r["errors"]) - 5
    ]

    def update(feed: dict) -> tuple:
        try:
            etag = feed["etag"]
            data, tag = read(
                FEEDS[feed["source"]][1], {"If-None-Match": etag} if etag else {}
            )
            now = int(clock())
            return (
                now,
                tag,
                parse(feed["source"], data, now) if data is not None else None,
                "",
            )
        except PROVIDER_ERRORS as error:
            issue = (
                f"HTTP {error.code}"
                if isinstance(error, urllib.error.HTTPError)
                else type(error).__name__
            )
            return int(clock()), "", [], issue

    with ThreadPoolExecutor(max_workers=5) as pool:
        holdings = pool.submit(positions, owner, read) if owner else None
        for feed, (at, tag, articles, issue) in zip(
            feeds, pool.map(update, feeds), strict=True
        ):
            with db:
                if issue:
                    db.execute(
                        "UPDATE feeds SET checked=?, errors=errors+1, issue=?, etag='' WHERE source=?",
                        (at, issue, feed["source"]),
                    )
                else:
                    # A correction at the same URL invalidates the old signal.
                    # It cannot restart its observation clock or become a new vote.
                    db.executemany(
                        """INSERT OR IGNORE INTO articles VALUES (?,?,?,?,?,?,?,?)
                        ON CONFLICT(link) DO UPDATE SET kind='disputed'
                        WHERE articles.id != excluded.id AND articles.asset != ''""",
                        articles or [],
                    )
                    count = len(articles) if articles is not None else feed["count"]
                    db.execute(
                        "UPDATE feeds SET checked=?, success=?, errors=0, issue='', etag=?, count=? WHERE source=?",
                        (at, at, tag, count, feed["source"]),
                    )
        watch, gum = [], "off"
        if holdings:
            try:
                watch, gum = holdings.result(), "read"
            except PROVIDER_ERRORS:
                gum = "unavailable"
    now = int(clock())
    with db:
        db.execute("DELETE FROM articles WHERE published < ?", (now - 7 * 86400,))
        db.execute("DELETE FROM watch")
        db.executemany(
            "INSERT INTO watch VALUES (?,?,?)", [(a, s, now) for a, s in watch]
        )
        db.execute("REPLACE INTO runs VALUES (1,?,?)", (now, gum))
        db.execute("DELETE FROM matches WHERE observed < ?", (now - 7 * 86400,))
        # Record even isolated matches for audit. Never treat this advisory
        # inventory as order authority or expose it to an extension caller.
        advisory = watch + [
            (row[0], "watch") for row in db.execute("SELECT asset FROM extra")
        ]
        for item in snapshot(db, now)["reports"]:
            db.executemany(
                "INSERT OR IGNORE INTO matches VALUES (?,?,?,?,?,?)",
                [
                    (asset, side, item["source"], item["id"], item["kind"], now)
                    for asset, side in advisory
                    if item["asset"] in (asset, "*")
                ],
            )


def snapshot(db: sqlite3.Connection, now: int) -> dict:
    run = db.execute("SELECT * FROM runs").fetchone()
    at = run["at"] if run else 0
    sources = [
        r[0]
        for r in db.execute(
            "SELECT source FROM feeds WHERE enabled=1 AND errors=0 AND success BETWEEN ? AND ? ORDER BY source",
            (now - 300, now),
        )
        if r[0] in FEEDS
    ]
    articles = db.execute(
        """SELECT source, id, asset, kind, published, seen FROM articles
           JOIN feeds USING(source) WHERE enabled=1 AND published BETWEEN ? AND ?
           AND kind != 'ignored' ORDER BY published DESC LIMIT 257""",
        (now - MAX_AGE, now),
    )
    rows = [dict(r) for r in articles]
    if len(rows) <= 256:
        rows = [r for r in rows if r["source"] in sources and r["seen"] <= at]
    if len(rows) > 256 or not 0 <= now - at <= 300:
        sources, rows = [], []
    return {"version": VERSION, "at": at, "sources": sources, "reports": rows}


def status(db: sqlite3.Connection, now: int, asset: str | None = None) -> dict:
    data = snapshot(db, now)
    run = db.execute("SELECT * FROM runs").fetchone()
    fresh = 0 <= now - data["at"] <= 300
    watch = (
        [dict(r) for r in db.execute("SELECT asset,side FROM watch")] if fresh else []
    )
    extra = [r[0] for r in db.execute("SELECT asset FROM extra ORDER BY asset")]
    held = {r["asset"] for r in watch} | set(extra)
    data.update(
        {
            "gum": run["gum"] if fresh else "stale",
            "positions": watch,
            "watch_only": extra,
            "subscriptions": [
                dict(r)
                for r in db.execute(
                    "SELECT source,enabled,success,errors,count,issue FROM feeds"
                )
            ],
            "matches": [
                r
                for r in data["reports"]
                if r["asset"] in held or (held and r["asset"] == "*")
            ],
            "recent_matches": [
                dict(r)
                for r in db.execute(
                    "SELECT * FROM matches ORDER BY observed DESC LIMIT 20"
                )
            ],
        }
    )
    if asset:
        data["history"] = [
            dict(r)
            for r in db.execute(
                """SELECT id,asset,kind,source,published,seen,link FROM articles
               WHERE asset IN (?, '*') ORDER BY published DESC LIMIT 50""",
                (asset,),
            )
        ]
    return data


def replace(path: Path, content: bytes, mode: int = 0o600) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write(content)
        tmp.flush()
        os.fsync(tmp.fileno())
        os.fchmod(tmp.fileno(), mode)
    os.replace(tmp.name, path)


def native(home: Path, origin: str, request, response) -> None:
    """One local read. Chrome supplies the caller origin, never a file path."""
    if origin != (home / "origin").read_text():
        raise ValueError("wrong caller")
    (size,) = struct.unpack("<I", request.read(4))
    if not 0 < size <= 100 or json.loads(request.read(size)) != {
        "read": "position-news-v1"
    }:
        raise ValueError("invalid request")
    uri = (home / "news.sqlite3").as_uri() + "?mode=ro"
    with contextlib.closing(sqlite3.connect(uri, uri=True, timeout=0.2)) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        data = json.dumps(snapshot(db, int(time.time())), allow_nan=False).encode()
    response.write(struct.pack("<I", len(data)) + data)
    response.flush()


def service(label: str, plist: Path, enable: bool) -> None:
    domain = f"gui/{os.getuid()}"
    check = subprocess.run(
        ["launchctl", "print", f"{domain}/{label}"], capture_output=True, check=False
    )
    if check.returncode == 0:
        subprocess.run(["launchctl", "bootout", f"{domain}/{label}"], check=True)
    if enable:
        subprocess.run(["launchctl", "bootstrap", domain, str(plist)], check=True)
    elif plist.exists():
        plist.rename(plist.with_suffix(".disabled"))


def install(home: Path, plist: Path, extension: str, browser: str, gum: bool) -> None:
    if not re.fullmatch("[a-p]{32}", extension) or not re.fullmatch(
        r"/\S+", sys.executable
    ):
        raise ValueError("invalid extension or interpreter")
    origin = f"chrome-extension://{extension}/"
    location = (
        Path.home()
        / "Library/Application Support/Google"
        / browser
        / "NativeMessagingHosts"
    )
    manifest = location / f"{HOST}.json"
    if (
        manifest.exists()
        and json.loads(manifest.read_text())["allowed_origins"] != [origin]
    ) or ((home / "origin").exists() and (home / "origin").read_text() != origin):
        raise ValueError("existing registration belongs to a different extension")
    if plist.exists() and plistlib.loads(plist.read_bytes()).get("Label") != LABEL:
        raise ValueError("different service already installed")
    owner = ""
    if gum:
        # Copy only the public watch address. The polling service never loads
        # the trading configuration, order journal or signer.
        policy = json.loads((Path.home() / ".soltui/perps-api/policy.json").read_text())
        if policy["origin"] != origin or not re.fullmatch(
            r"[1-9A-HJ-NP-Za-km-z]{32,44}", policy["owner"]
        ):
            raise ValueError("GUM owner or origin unavailable")
        owner = policy["owner"]
    host = home / "position-news"
    code = Path(__file__).read_bytes()
    if code.startswith(b"#!"):
        code = code.split(b"\n", 1)[1]
    replace(host, f"#!{sys.executable} -I\n".encode() + code, 0o700)
    replace(home / "origin", origin.encode())
    replace(home / "public-owner", owner.encode())
    registration = {
        "name": HOST,
        "type": "stdio",
        "path": str(host),
        "allowed_origins": [origin],
        "description": "Read local public news observations",
    }
    replace(manifest, json.dumps(registration, indent=2).encode())
    replace(
        plist,
        plistlib.dumps(
            {
                "Label": LABEL,
                "ProgramArguments": [str(host), "poll"],
                "StartInterval": INTERVAL,
                "RunAtLoad": True,
                "ProcessType": "Background",
            }
        ),
    )
    service(LABEL, plist, True)


def main() -> None:
    os.umask(0o077)
    if len(sys.argv) > 1 and sys.argv[1].startswith("chrome-extension://"):
        native(HOME, sys.argv[1], sys.stdin.buffer, sys.stdout.buffer)
        return
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for cmd in ("subscribe", "unsubscribe"):
        commands.add_parser(cmd).add_argument(
            "source", choices=sorted(FEEDS), nargs="+"
        )
    for cmd in ("watch", "unwatch"):
        commands.add_parser(cmd).add_argument(
            "symbols", type=str.upper, choices=sorted(ASSETS), nargs="+"
        )
    commands.add_parser("status").add_argument("--asset", type=str.upper)
    commands.add_parser("poll")
    commands.add_parser("stop")
    setup = commands.add_parser("install")
    setup.add_argument("--extension-id", required=True)
    setup.add_argument(
        "--browser", choices=("Chrome", "Chrome Beta"), default="Chrome Beta"
    )
    setup.add_argument(
        "--watch-gum",
        action="store_true",
        help="Read public holdings for the installed Perps owner",
    )
    args = parser.parse_args()
    plist = Path.home() / "Library/LaunchAgents" / f"{LABEL}.plist"
    if args.command == "status":
        uri = (HOME / "news.sqlite3").as_uri() + "?mode=ro"
        with contextlib.closing(sqlite3.connect(uri, uri=True)) as db:
            db.row_factory = sqlite3.Row
            db.execute("BEGIN")
            print(json.dumps(status(db, int(time.time()), args.asset), indent=2))
        return
    with contextlib.closing(database(HOME)) as db:
        if args.command == "install":
            install(HOME, plist, args.extension_id, args.browser, args.watch_gum)
        elif args.command == "stop":
            service(LABEL, plist, False)
            with db:
                db.execute("DELETE FROM runs")
        elif args.command == "poll":
            with (HOME / "poll.lock").open("a") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                path = HOME / "public-owner"
                poll(db, (path.read_text() if path.exists() else "") or None)
            return
        elif args.command in ("watch", "unwatch"):
            with db:
                sql = (
                    "INSERT OR IGNORE INTO extra VALUES (?)"
                    if args.command == "watch"
                    else "DELETE FROM extra WHERE asset=?"
                )
                db.executemany(sql, [(s,) for s in args.symbols])
        elif args.command in ("subscribe", "unsubscribe"):
            enabled = int(args.command == "subscribe")
            with db:
                db.executemany(
                    """UPDATE feeds SET enabled=?, success=0, checked=0, errors=0, etag='', issue=''
                                  WHERE source=? AND enabled<>?""",
                    [(enabled, s, enabled) for s in args.source],
                )
        print(
            json.dumps(
                status(db, int(time.time()), getattr(args, "asset", None)), indent=2
            )
        )


if __name__ == "__main__":
    try:
        main()
    except (
        *PROVIDER_ERRORS,
        sqlite3.Error,
        struct.error,
        subprocess.SubprocessError,
    ) as error:
        # A provider error can contain a private request or unsolicited markup.
        sys.exit(f"Position news unavailable ({type(error).__name__})")
