#!/usr/bin/env python3
"""Rewrite the film prices in Markdown files from loopling's public price page.

    python3 scripts/update_prices.py README.md [more.md ...]

Reads the two rates off https://loopling.ai/pricing, where they stand as data (schema.org offers, no key needed), and
rewrites every block between `<!-- prices:start KIND key=value ... -->` and `<!-- prices:end -->`. Text outside the
markers is never touched. A file is written only when a figure changed or a new month began; the date in a block moves
only then, so a second run that day changes nothing.

Kinds:
  table  seconds=15,30,...         What a film of each length costs at each size, a row a length, with the day it was read.
  rates                            Both rates in words: `$0.30 a second at 720p, $0.45 at 1080p`.
  film   seconds=N                 One film at both sizes: `$18 at 720p or $27 at 1080p`.
  json   seconds=N resolution=R    An answer of the API shown as JSON: its words stay, its price is that film's.

Standard library only. Exits non-zero, with nothing written, when the page does not hold both rates.
"""

from __future__ import annotations

import argparse
import datetime as dt
import pathlib
import re
import sys
import urllib.request
from decimal import Decimal

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from script_to_film import SIZES, rates_in  # noqa: E402  (the tool reads the same page the same way)

PRICE_PAGE = "https://loopling.ai/pricing"
USER_AGENT = "loopling-price-tables/1.0 (GitHub Actions; +https://github.com/loopling-ai)"
BLOCK = re.compile(r"<!-- prices:start ([^>]*?) -->(.*?)<!-- prices:end -->", re.S)
DATE_IN_BLOCK = re.compile(r"read on ([A-Z][a-z]+ \d{1,2}, \d{4})")


def fetch(url: str = PRICE_PAGE) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "text/html"})
    with urllib.request.urlopen(request, timeout=30) as answer:
        return answer.read().decode("utf-8")


def usd(amount: Decimal) -> str:
    """$18, $13.50: cents only where there are some."""
    return f"${amount:,.0f}" if amount == amount.to_integral_value() else f"${amount:,.2f}"


def a_second(rate: Decimal) -> str:
    return "$" + f"{rate:.4f}".rstrip("0").ljust(4, "0")


def how_long(seconds: int) -> str:
    return f"{seconds // 60} minutes" if seconds % 60 == 0 and seconds > 60 else f"{seconds} seconds"


def render(spec: str, inner: str, rates: dict[str, Decimal], day: str) -> str:
    kind, *pairs = spec.split()
    given = dict(pair.split("=", 1) for pair in pairs)
    if kind == "table":
        rows = [f"| {how_long(n)} | " + " | ".join(usd(rates[size] * n) for size in SIZES) + " |" for n in map(int, given["seconds"].split(","))]
        note = f"US dollars for the finished film: {a_second(rates['720p'])} a second at 720p, {a_second(rates['1080p'])} at 1080p. From [loopling.ai/pricing]({PRICE_PAGE}), read on {day}."
        return "\n".join(["| Finished film | " + " | ".join(SIZES) + " |", "| --- | " + " | ".join("---:" for _ in SIZES) + " |", *rows, "", note])
    if kind == "rates":
        return f"{a_second(rates['720p'])} a second at 720p, {a_second(rates['1080p'])} at 1080p"
    if kind == "film":
        return " or ".join(f"{usd(rates[size] * int(given['seconds']))} at {size}" for size in SIZES)
    if kind == "json":
        rate = rates[given["resolution"]]
        price = (rate * int(given["seconds"])).normalize()
        text = re.sub(r'("(?:usd|charged_usd|usual_usd)": )[\d.]+', lambda found: f"{found[1]}{price:f}", inner.strip("\n"))
        return re.sub(r"\d+ seconds at \$[\d.]+ a second", f"{given['seconds']} seconds at {a_second(rate)} a second", text)
    raise ValueError(f"unknown kind of price block: {kind}")


def rewrite(text: str, rates: dict[str, Decimal], day: str, keep_dates: bool) -> str:
    def one(match: re.Match) -> str:
        spec, inner = match.groups()
        kept = DATE_IN_BLOCK.search(inner) if keep_dates else None
        body = render(spec, inner, rates, kept[1] if kept else day)
        if inner.startswith("\n"):  # a block on lines of its own
            body = f"\n{body}\n"
        return f"<!-- prices:start {spec} -->{body}<!-- prices:end -->"

    return BLOCK.sub(one, text)


def month_turned(text: str, today: str) -> bool:
    """Whether a block still shows a day of an earlier month than `today` ("January 1, 2027")."""
    shown = [DATE_IN_BLOCK.search(block[2]) for block in BLOCK.finditer(text)]
    return any(day[1].split()[::2] != today.split()[::2] for day in shown if day)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("files", nargs="+")
    parser.add_argument("--page", help="read the price page from this file instead of the live address")
    parser.add_argument("--date", help="the date to stamp, YYYY-MM-DD (today when left out, UTC)")
    asked = parser.parse_args(argv)
    try:
        page = pathlib.Path(asked.page).read_text(encoding="utf-8") if asked.page else fetch()
        rates = rates_in(page)
        if set(SIZES) - set(rates):
            raise ValueError(f"{asked.page or PRICE_PAGE} does not hold a price at both {' and '.join(SIZES)}")
        day = dt.date.fromisoformat(asked.date) if asked.date else dt.datetime.now(dt.timezone.utc).date()
        today = f"{day:%B} {day.day}, {day.year}"
        texts = {path: pathlib.Path(path).read_text(encoding="utf-8") for path in asked.files}
        # Every file is worked out before any is written, so a bad page or a bad block leaves all of them as they were.
        fresh = {path: rewrite(text, rates, today, keep_dates=False) for path, text in texts.items()}
    except (OSError, ValueError, KeyError) as err:
        print(f"Prices left as they were: {err}", file=sys.stderr)
        return 1
    for path, text in texts.items():
        if rewrite(text, rates, today, keep_dates=True) == text and not month_turned(text, today):
            print(f"{path}: " + ("no figure changed" if BLOCK.search(text) else "no price blocks"))
        else:
            pathlib.Path(path).write_text(fresh[path], encoding="utf-8")
            print(f"{path}: prices rewritten, dated {today}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
