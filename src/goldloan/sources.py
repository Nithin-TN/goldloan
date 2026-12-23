"""Checks that each fact's quote still stands in the paragraph it cites."""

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


def quote_stands(fact: Fact, lines: list[str]) -> bool:
    """Whether the quote is in the cited paragraph.

    A citation that starts with a number, such as "2(i)", is looked up in paragraph 2.
    Any other, such as a heading in a news story, is looked up in the whole page.
    """
    if fact.quote is None:
        return True
    cited = re.match(r"\d+[A-Z]*", fact.source_paragraph)
    inside = cited is None
    kept: list[str] = []
    for line in lines:
        if cited and (number := _NUMBER.match(line)):
            inside = number[1] == cited[0]
        if inside:
            kept.append(line)
    # The RBI spaces its tables unevenly ("≤₹2.5" and "≤ ₹2.5"), so spaces are ignored.
    return "".join(fact.quote.split()) in "".join("".join(kept).split())


def fetch(url: str) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read().decode("utf-8", errors="replace")


def check(facts: Iterable[Fact], get: Callable[[str], str] = fetch) -> list[str]:
    """Open every source and describe each quote that could not be confirmed."""
    by_url: dict[str, list[Fact]] = {}
    for fact in facts:
        by_url.setdefault(str(fact.source_url), []).append(fact)

    def check_page(url: str) -> list[str]:
        try:
            lines = page_lines(get(url))
        except OSError as error:
            return [f"{url}: could not be opened ({error}); {len(by_url[url])} facts unchecked"]
        return [
            f"{fact.id}: quote not found in paragraph {fact.source_paragraph} of {url}"
            for fact in by_url[url]
            if not quote_stands(fact, lines)
        ]

    # A few at a time, to go easy on the RBI's servers.
    with ThreadPoolExecutor(max_workers=6) as pool:
        return [problem for page in pool.map(check_page, by_url) for problem in page]
