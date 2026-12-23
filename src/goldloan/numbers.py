"""Finds numbers in rule values and in quotes, so a build can check one against the other."""

import re
from collections.abc import Iterator
from decimal import Decimal
from typing import cast

from pydantic import JsonValue

# Duty tables write "Nil" for 0.
_WORDS = "nil one two three four five six seven eight nine ten eleven twelve".split()  # noqa: SIM905
_SCALES = {"lakh": 100_000, "crore": 10_000_000, "kilogram": 1_000, "kilograms": 1_000}
_NUMBER = re.compile(
    rf"(?<![\w.])(\d[\d,]*(?:\.\d+)?|{'|'.join(_WORDS)})\b(?:\s+({'|'.join(_SCALES)})\b)?",
    re.IGNORECASE,
)


def in_text(text: str) -> set[Decimal]:
    """Numbers written in a quote, in the units our values use.

    "seven" is 7, "Nil" is 0, "₹2.5 lakh" is 250000 and "1 kilogram" is 1000 (grams).
    """
    found: set[Decimal] = set()
    for digits, scale in _NUMBER.findall(text):
        word = digits.lower()
        number = _WORDS.index(word) if word in _WORDS else digits.replace(",", "")
        found.add(Decimal(number) * _SCALES.get(scale.lower(), 1))
    return found


def in_value(value: JsonValue) -> Iterator[Decimal]:
    """Numbers in a rule's value. Raises ValueError for a digit hidden in text or a name."""
    if isinstance(value, bool) or value is None:
        return
    if isinstance(value, int | float):
        yield Decimal(str(value))
    elif isinstance(value, str):
        if re.search(r"\d", value):
            raise ValueError(f'value: "{value}" hides a number in text; store it as a number')
    elif isinstance(value, list):
        for item in value:
            yield from in_value(item)
    else:
        for name, item in cast(dict[str, JsonValue], value).items():
            yield from in_value(name)
            yield from in_value(item)
