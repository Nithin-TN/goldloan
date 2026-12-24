from datetime import date

import pytest

from goldloan.facts import Confidence, Fact, Lender
from goldloan.sources import check, missing_quotes, page_lines

PAGE = """
<style>.a { color: red }</style><script>var x = "44. hidden";</script>
<p>44. The limit is 75 per
   cent<sup>3</sup> of the value.</p><p>(1) for <b>gold</b>, and</p><p>(2) for silver.</p>
<p>45. The limit is kept at 2.5 lakh throughout.</p>
"""


def fact(
    quote: str | list[str] | None, paragraph: str = "44", url: str = "https://example.org/a"
) -> Fact:
    return Fact.model_validate(
        {
            "id": "example-rule",
            "topic": "Example",
            "statement": "An example rule.",
            "quote": quote,
            "value": None,
            "unit": None,
            "as_of": date(2026, 12, 1),
            "effective_from": None,
            "confidence": Confidence.VERIFIED if quote else Confidence.UNVERIFIED,
            "recheck_by": date(2027, 6, 1),
            "lender": Lender.NBFC,
            "country": "IN",
            "kind": "law",
            "document": "example",
            "source_title": "Example",
            "source_url": url,
            "source_paragraph": paragraph,
            "checked_by_hand": None,
        }
    )


@pytest.mark.parametrize(
    ("quote", "paragraph", "stands"),
    [
        ("The limit is 75 per cent of the value.", "44", True),
        ("for gold, and (2) for silver.", "44", True),
        ("for silver.", "44(2)", True),
        ("(1)for gold", "44", True),
        ("kept at 2.5 lakh throughout", "45", True),
        ("kept at 2.5 lakh throughout", "44", False),
        ("The limit is 80 per cent of the value.", "44", False),
        ("The limit is 75 per cent of the value.", "4", False),
        ("kept at 2.5 lakh throughout", "opening section", True),
        ("hidden", "opening section", False),
        ("kept at 2.5 lakh throughout", "44 and 45", True),
        ("kept at 2.5 lakh throughout", "43, 44(1) and 46", False),
        (None, "99", True),
    ],
)
def test_quote_must_stand_in_its_own_paragraph(
    quote: str | None, paragraph: str, stands: bool
) -> None:
    assert (missing_quotes(fact(quote, paragraph), page_lines(PAGE)) == []) is stands


def test_every_quote_in_a_list_must_stand() -> None:
    several = fact(["for silver.", "for bronze.", "for gold"])
    assert missing_quotes(several, page_lines(PAGE)) == ["for bronze."]


def test_check_reports_changed_quotes_and_unreachable_pages() -> None:
    def get(url: str) -> str:
        if url.endswith("down"):
            raise TimeoutError("timed out")
        return PAGE

    good, changed = fact("for silver."), fact("for bronze.")
    down = fact("for silver.", url="https://example.org/down")
    assert check([good], get) == []
    problems = check([good, changed, down], get)
    assert len(problems) == 2
    assert "not found in paragraph 44" in problems[0] and "for bronze." in problems[0]
    assert "could not be opened (timed out); 1 facts unchecked" in problems[1]
