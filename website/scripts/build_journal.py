"""Compile reviewed journal editions into the Worker bundle, outside public assets."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from urllib.parse import quote
from zoneinfo import ZoneInfo

from website.scripts.build_paper import render_body
from website.scripts.export_research import (
    SENSITIVE,
    has_local_reference,
    title_summary,
)

ROOT = Path(__file__).resolve().parents[2]
PAPERS = ROOT / "papers"
OUTPUT = ROOT / "website/src/journal-data.json"
SCHEDULE = PAPERS / "schedule.json"
EXISTING = {
    "zec-two-bar-reversal": "2026-11-14",
    "hype-strategies-patterns-levels": "2026-11-27",
}
ZONE = ZoneInfo("America/New_York")
CATEGORIES = ("Research", "Strategy", "Intelligence")
SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
PRIVATE = re.compile(
    r"localhost|127\.0\.0\.1|"
    r"\b(?:[A-Za-z0-9_-]*API_KEY|seed phrase|bearer\s+\S+|sk_live_\w+|ghp_\w+)\b|"
    r"0x[\da-f]{40,64}\b|\b[1-9A-HJ-NP-Za-km-z]{43,88}\b",
    re.IGNORECASE,
)


def releases(rows: list[dict]) -> list[datetime]:
    """Reject a skipped day, a second edition that day, or a shuffled archive."""
    previous = None
    result = []
    for row in rows:
        day = date.fromisoformat(row["date"])
        if row["slug"] in EXISTING:
            if EXISTING[row["slug"]] != row["date"] or previous is not None:
                raise ValueError(
                    "Published working papers must retain their original dates"
                )
        else:
            if previous is not None and day != previous + timedelta(days=1):
                raise ValueError(f"Expected one paper per day after {previous}")
            previous = day
        result.append(datetime.combine(day, time(9), ZONE).astimezone(UTC))
    if not previous or result != sorted(result) or len(set(result)) != len(rows):
        raise ValueError(
            "The schedule must be chronological, with at least one new edition"
        )
    return result


def compile_journal() -> str:
    manifest = json.loads(SCHEDULE.read_text(encoding="utf-8"))
    if has_local_reference(json.dumps(manifest, ensure_ascii=False)):
        raise ValueError("Machine location in the editorial manifest")
    rows = manifest["editions"]
    slugs = [row["slug"] for row in rows]
    files = {path.stem for path in PAPERS.glob("*.md") if path.name != "README.md"}
    if (
        len(set(slugs)) != len(rows)
        or files != set(slugs)
        or not EXISTING.keys() <= files
    ):
        raise ValueError(
            "Each paper needs one schedule entry, including both working papers"
        )
    revision = manifest["sourceRevision"]
    if not re.fullmatch("[a-f0-9]{40}", revision):
        raise ValueError("Source links need an immutable Git revision")
    # A newer, cleaned source cannot make an old, immutable URL safe.
    # Keep the review of that snapshot available in shallow checkouts.
    review = manifest["citationReview"]
    if review["revision"] != revision:
        raise ValueError("Review the source links at the new citation revision")
    title_only = set(review["titleOnlySources"])
    if title_only - {source for row in rows for source in row["sources"]}:
        raise ValueError("Unrecognized source in citation review")
    base = f"https://github.com/mithudso/solmargintrader/blob/{revision}/"
    seen = set()
    output = []
    for row, instant in zip(rows, releases(rows), strict=True):
        slug = row["slug"]
        if (
            not SLUG.fullmatch(slug)
            or slug in {"index", "feed"}
            or row["category"] not in CATEGORIES
        ):
            raise ValueError(f"Invalid journal entry {slug}")
        path = PAPERS / f"{slug}.md"
        if path.is_symlink():
            raise ValueError(f"Expected an editorial file for {slug}")
        raw = path.read_bytes()
        if (
            hashlib.sha256(raw).hexdigest() != row["sha256"]
            or not row["review"].strip()
        ):
            raise ValueError(
                f"Review the revised edition and update its digest in the schedule for {slug}"
            )
        md = raw.decode("utf-8").strip()
        if (
            has_local_reference(md)
            or SENSITIVE.search(md)
            or PRIVATE.search(md)
            or re.search(r"\]\((?!https?://)", md)
        ):
            raise ValueError(f"Check for private material or an invalid link in {slug}")
        if not md.startswith("# ") or md.count("\n# ") or "\n## " not in md:
            raise ValueError(f"Expected one title and sections in {slug}")
        title, html = render_body(
            md, source=path.name, slugs={}, figures=[], pdf_route="/unused.pdf"
        )
        if title.casefold() in seen:
            raise ValueError(f"Duplicate journal title in {slug}")
        seen.add(title.casefold())
        # The site CSP permits external stylesheets only.
        html = re.sub(
            r' style="text-align:(left|right|center)"', r' class="align-\1"', html
        )
        summary = " ".join(md.split("\n\n")[1].split())
        summary = re.sub(r"\[([^]]+)\]\([^)]+\)", r"\1", summary).replace("**", "")
        if not summary or summary.startswith("#"):
            raise ValueError(f"Missing opening paragraph in {slug}")
        links = []
        for source in row["sources"]:
            source_path = (ROOT / source).resolve()
            if (
                not source_path.is_relative_to(ROOT)
                or not source_path.is_file()
                or source.startswith("/")
                or source_path != ROOT / source
                or source_path.suffix not in (".md", ".txt")
                or not source.startswith(("docs/", "research/", "backtester/"))
                or "/local/" in source
                or ".." in Path(source).parts
            ):
                raise ValueError(f"Invalid public source for {slug}")
            # Some original records include machine locations. Cite those
            # by public title only. Never direct a reader to a raw copy.
            raw_source = source_path.read_text(encoding="utf-8")
            name, _ = title_summary(source, raw_source)
            name = name.translate(str.maketrans("", "", "[]<>"))
            if (
                has_local_reference(name)
                or PRIVATE.search(name)
                or SENSITIVE.search(name)
            ):
                name = "Original study"
            withheld = (
                source in title_only
                or has_local_reference(raw_source)
                or SENSITIVE.search(raw_source)
            )
            links.append(
                {"name": name, "url": None if withheld else base + quote(source)}
            )
        record = row.get("archiveNote", "")
        if not links and not record:
            raise ValueError(f"Missing evidence for {slug}")
        if bool(record) != bool(row.get("archiveDigests")) or any(
            not re.fullmatch("[a-f0-9]{64}", digest)
            for digest in row.get("archiveDigests", [])
        ):
            raise ValueError(f"Missing archive attribution or digest for {slug}")
        if PRIVATE.search(record) or SENSITIVE.search(record):
            raise ValueError(f"Private archive details in {slug}")
        output.append(
            {
                "slug": slug,
                "at": int(instant.timestamp() * 1000),
                "category": row["category"],
                "title": title,
                "summary": summary,
                "markdown": md,
                "html": html,
                "sources": links,
                "archiveNote": record,
                "pdf": slug in EXISTING,
            }
        )
    compiled = json.dumps(output, ensure_ascii=False, indent=2) + "\n"
    if has_local_reference(compiled):
        raise ValueError("Machine location in the compiled journal")
    return compiled


def catalog(editions: list[dict]) -> str:
    """Group the editorial collection by subject, then by release month."""
    pending = [paper for paper in editions if not paper["pdf"]]
    dates = [
        datetime.fromtimestamp(paper["at"] / 1000, ZONE).date().isoformat()
        for paper in pending
    ]
    lines = [
        "# Oraclebot papers",
        "",
        (
            f"The journal has {len(editions)} reader editions. Two accompany previously published working papers. "
            f"The series of {len(pending)} new papers runs from {dates[0]} through {dates[-1]}, one per day at 9 a.m. New York time."
        ),
        "",
        (
            "Browse by subject below or open the [release calendar and source records](schedule.json). "
            "Each date marks publication on the website. Studies retain their own observation periods. "
            "The public repository includes future editions."
        ),
        "",
        "Read the journal at https://oraclebot.io/research/",
        "",
        "Follow new papers at https://oraclebot.io/research/feed.xml",
        "",
        "## Collection",
        "",
        " · ".join(f"[{name}](#{name.lower()})" for name in CATEGORIES),
        "",
        (
            "The editions bring together research reports, market profiles, strategy cards and study results. "
            "Related specifications and supporting tables appear together when they answer the same question. "
            "Historical simulations retain their assumptions. Unmeasured ideas are proposals for testing."
        ),
        "",
        (
            "The calendar links each edition to its original evidence and editorial review. "
            "Originals stay in place for citations, software and reproducible experiments. "
            "For archived material, the calendar records a digest and the journal explains that the source is unavailable online. "
            "Incomplete profiles, experiment copies, workflow records, private logs and navigation indexes are outside this collection."
        ),
    ]
    for category in CATEGORIES:
        lines.extend(["", f"## {category}"])
        month = None
        for paper in editions:
            if paper["category"] != category:
                continue
            day = datetime.fromtimestamp(paper["at"] / 1000, ZONE).date()
            if day.strftime("%Y-%m") != month:
                month = day.strftime("%Y-%m")
                lines.extend(["", f"### {month}", ""])
            suffix = " · original working paper" if paper["pdf"] else ""
            lines.append(f"- {day} · [{paper['title']}]({paper['slug']}.md){suffix}")
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    data = compile_journal()
    editions = json.loads(data)
    for path, content in ((OUTPUT, data), (PAPERS / "README.md", catalog(editions))):
        if args.check:
            if not path.is_file() or content != path.read_text(encoding="utf-8"):
                raise SystemExit(
                    f"{path} is out of date. Run python3 -m website.scripts.build_journal"
                )
        else:
            path.write_text(content, encoding="utf-8")
    print(f"{len(editions)} reviewed editions, including {len(EXISTING)} existing PDFs")


if __name__ == "__main__":
    main()
