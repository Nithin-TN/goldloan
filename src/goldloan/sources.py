"""Checks that each fact's quotes still stand in the paragraph it cites."""

import re
import urllib.request
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser

from goldloan.facts import Fact

_USER_AGENT = "goldloan-source-check/0.1"
_NUMBER = re.compile(r"(\d+[A-Z]*)\.(?!\d)")


class _PageText(HTMLParser):
    """Collects a page's visible text, one line per block element."""

    _BLOCKS = frozenset({"p", "div", "tr", "li", "br", "table", "h1", "h2", "h3", "h4", "h5", "h6"})
    _HIDDEN = frozenset({"script", "style", "sup"})  # sup holds footnote markers

    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self._hidden = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._hidden += tag in self._HIDDEN
        self.parts.append("\n" if tag in self._BLOCKS else " " if tag == "td" else "")

    def handle_endtag(self, tag: str) -> None:
        if tag in self._HIDDEN and self._hidden:
            self._hidden -= 1
        if tag in self._BLOCKS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._hidden:
            self.parts.append(re.sub(r"\s+", " ", data))


def page_lines(html: str) -> list[str]:
    parser = _PageText()
    parser.feed(html)
    parser.close()
    lines = (" ".join(line.split()) for line in "".join(parser.parts).split("\n"))
    return [line for line in lines if line]


def missing_quotes(fact: Fact, lines: list[str]) -> list[str]:
    """The fact's quotes that are not in the cited paragraph.

    "2(i)" is looked up in paragraph 2, and "13, 16 and 17" in those three. A citation that
    does not start with a number, such as "opening section", means the whole page.
    """
    cited: set[str] = set()
    if fact.source_paragraph[0].isdigit():
        parts = re.split(r",\s*|\s+and\s+", fact.source_paragraph)
        cited = {number[0] for part in parts if (number := re.match(r"\d+[A-Z]*", part))}
    inside = not cited
    kept: list[str] = []
    for line in lines:
        if cited and (number := _NUMBER.match(line)):
            inside = number[1] in cited
        if inside:
            kept.append(line)
    # The RBI spaces its tables unevenly ("≤₹2.5" and "≤ ₹2.5"), so spaces are ignored.
    text = "".join("".join(kept).split())
    return [quote for quote in fact.quote if "".join(quote.split()) not in text]


def fetch(url: str) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read().decode("utf-8", errors="replace")


def check(facts: Iterable[Fact], get: Callable[[str], str] = fetch) -> list[str]:
    """Open every source and describe each quote that could not be confirmed.

    Pass only facts whose sources can be read here: not those marked checked_by_hand.
    """
    by_url: dict[str, list[Fact]] = {}
    for fact in facts:
        by_url.setdefault(str(fact.source_url), []).append(fact)

    def check_page(url: str) -> list[str]:
        try:
            lines = page_lines(get(url))
        except OSError as error:
            return [f"{url}: could not be opened ({error}); {len(by_url[url])} facts unchecked"]
        return [
            f'{fact.id}: not found in paragraph {fact.source_paragraph} of {url}: "{quote}"'
            for fact in by_url[url]
            for quote in missing_quotes(fact, lines)
        ]

    # A few at a time, to go easy on the RBI's servers.
    with ThreadPoolExecutor(max_workers=6) as pool:
        return [problem for page in pool.map(check_page, by_url) for problem in page]
