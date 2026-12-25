"""The Fact model, and the loader that checks the YAML in facts/.

A rule is written once and cites a paragraph in each document that states it. The loader
turns it into one Fact per citation, so every fact has exactly one source.
"""

import warnings
from collections.abc import Hashable
from datetime import date
from decimal import Decimal
from enum import StrEnum
from itertools import pairwise
from pathlib import Path
from typing import Annotated, Any, Literal, Self, cast

import yaml
from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    HttpUrl,
    JsonValue,
    StringConstraints,
    ValidationError,
    model_validator,
)

from goldloan import numbers

DOCUMENTS_FILE = "documents.yaml"

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Slug = Annotated[str, StringConstraints(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$")]


def _as_list(quote: object) -> object:
    """YAML may give one quote, several, or none."""
    return [] if quote is None else [quote] if isinstance(quote, str) else quote


Country = Annotated[str, StringConstraints(pattern=r"^[A-Z]{2}$")]  # ISO 3166, such as IN
Quotes = Annotated[tuple[Text, ...], BeforeValidator(_as_list)]


class FactError(Exception):
    """The facts are not fit to build from. The message lists every problem found."""


class OverdueFactWarning(UserWarning):
    """A fact has passed its recheck date. It is still used, but someone should look."""


class Confidence(StrEnum):
    VERIFIED = "verified"  # read in the rule itself, at source_url, on as_of
    REPORTED = "reported"  # taken from a secondary source
    UNVERIFIED = "unverified"  # not confirmed; must not be shown as settled


class Lender(StrEnum):
    """RBI writes separate directions for each of these."""

    COMMERCIAL_BANK = "commercial-bank"
    SMALL_FINANCE_BANK = "small-finance-bank"
    LOCAL_AREA_BANK = "local-area-bank"
    REGIONAL_RURAL_BANK = "regional-rural-bank"
    URBAN_COOPERATIVE_BANK = "urban-cooperative-bank"
    RURAL_COOPERATIVE_BANK = "rural-cooperative-bank"
    NBFC = "nbfc"


class Kind(StrEnum):
    """What sort of document a source is. Only law and guidance come from an authority."""

    LAW = "law"  # directions, circulars, notifications
    GUIDANCE = "guidance"  # FAQs, memoranda, press releases, official letters
    LENDER_POLICY = "lender-policy"  # a lender's own page
    REPORT = "report"  # news and rating agencies


NOT_OFFICIAL = {Kind.LENDER_POLICY, Kind.REPORT}


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)


class Document(_Strict):
    """Something a fact can cite."""

    key: Slug
    title: Text
    url: HttpUrl
    lender: Lender | Literal["all"] | None  # None: not a rule for any type of lender
    country: Country
    kind: Kind
    checked_by_hand: date | None = None  # set when check-sources cannot read it, e.g. a PDF


class _Statement(_Strict):
    id: Slug
    topic: Text
    statement: Text
    quote: Quotes = ()  # one or more exact extracts, so the claim can be rechecked
    value: JsonValue
    unquoted_numbers: dict[Decimal, Text] = {}  # in value but not in a quote, and why
    unit: Text | None
    as_of: date
    effective_from: date | None  # None: not known
    effective_to: date | None = None  # last day in force; None: still in force
    confidence: Confidence
    recheck_by: date
    supersedes: Slug | None = None  # its own id when replacing an earlier version

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if self.effective_from and self.effective_to and self.effective_to < self.effective_from:
            raise ValueError("effective_to is before effective_from")
        if self.recheck_by < self.as_of:
            raise ValueError("recheck_by is before as_of")
        if not self.quote and self.confidence is not Confidence.UNVERIFIED:
            raise ValueError(f"a {self.confidence} fact needs a quote from its source")
        self._check_numbers()
        return self

    def _check_numbers(self) -> None:
        """Every number in the value must be in a quote, or be explained."""
        # This cannot see two numbers swapped; tests/test_critical_values.py covers that.
        missing = set(numbers.in_value(self.value)) - numbers.in_text(" | ".join(self.quote))
        if unexplained := missing - set(self.unquoted_numbers):
            listed = ", ".join(str(number) for number in sorted(unexplained))
            raise ValueError(f"value has {listed}, which no quote contains")
        if set(self.unquoted_numbers) - missing:
            raise ValueError("unquoted_numbers lists a number that needs no exception")

    @property
    def starts(self) -> date:
        return self.effective_from or date.min

    @property
    def ends(self) -> date:
        return self.effective_to or date.max


class Rule(_Statement):
    """A statement as written in YAML: cite maps a document key to a paragraph."""

    cite: Annotated[dict[Slug, Text], Field(min_length=1)]


class Fact(_Statement):
    """One statement from one source.

    A rule that changes keeps its id and gains a new version, so (id, lender,
    effective_from) identifies a version. The old one stays, with effective_to set.
    """

    lender: Lender | None
    country: Country
    kind: Kind
    document: Slug  # its key in documents.yaml
    source_title: Text
    source_url: HttpUrl
    source_paragraph: Text
    checked_by_hand: date | None


class _StrictLoader(yaml.SafeLoader):
    """SafeLoader that rejects repeated keys, which YAML otherwise resolves silently."""

    def construct_mapping(self, node: yaml.MappingNode, deep: bool = False) -> dict[Hashable, Any]:
        construct = cast(Any, self).construct_object  # untyped in the PyYAML stubs
        keys: list[Hashable] = [construct(key, deep=True) for key, _ in node.value]
        repeated = {str(k) for k in keys if keys.count(k) > 1}
        if repeated:
            raise yaml.constructor.ConstructorError(
                None, None, f"repeated key: {', '.join(sorted(repeated))}", node.start_mark
            )
        return super().construct_mapping(node, deep=deep)


def load_facts(directory: Path, *, today: date | None = None) -> list[Fact]:
    """Load and check every fact, or raise FactError listing all the problems.

    Overdue facts only warn: an old rule with a date beats no rule at all.
    """
    problems = [f"{path.name}: rename to .yaml, or it would be ignored"
                for path in directory.glob("*.yml")]  # fmt: skip
    documents, bad = read_entries(directory / DOCUMENTS_FILE, Document)
    problems += bad
    by_key = {document.key: document for document in documents}
    if len(by_key) < len(documents):
        problems.append(f"{DOCUMENTS_FILE}: two documents share a key")

    rules: list[Rule] = []
    for path in sorted(directory.glob("*.yaml")):
        if path.name != DOCUMENTS_FILE:
            found, bad = read_entries(path, Rule)
            rules += found
            problems += bad
    if not rules and not problems:
        problems.append(f"no facts found in {directory}")

    facts: list[Fact] = []
    for rule in rules:
        shared = rule.model_dump(exclude={"cite"})
        for key, paragraph in rule.cite.items():
            if key not in by_key:
                problems.append(f"{rule.id}: cites {key}, which is not in {DOCUMENTS_FILE}")
                continue
            source = by_key[key]
            if source.kind in NOT_OFFICIAL and rule.confidence is Confidence.VERIFIED:
                problems.append(f"{rule.id}: cites {key}, a {source.kind}, so it is not verified")
            for lender in Lender if source.lender == "all" else [source.lender]:
                facts.append(
                    Fact(
                        **shared,
                        lender=lender,
                        country=source.country,
                        kind=source.kind,
                        document=source.key,
                        source_title=source.title,
                        source_url=source.url,
                        source_paragraph=paragraph,
                        checked_by_hand=source.checked_by_hand,
                    )
                )
    # Cross-checks on a partial set would report problems that are not there.
    if not problems:
        problems = _check_versions(facts)
    if problems:
        raise FactError("\n".join(problems))

    today = today or date.today()
    for rule in rules:
        if rule.effective_to is None and rule.recheck_by < today:
            warnings.warn(
                f"{rule.id}: recheck was due {rule.recheck_by}", OverdueFactWarning, stacklevel=2
            )
    return sorted(facts, key=lambda f: (f.id, f.lender or "", f.starts))


def read_entries[T: BaseModel](path: Path, model: type[T]) -> tuple[list[T], list[str]]:
    """The entries of a YAML list that fit the model, and what is wrong with the others."""
    try:
        # _StrictLoader is a SafeLoader, so this cannot construct arbitrary objects.
        content: object = yaml.load(path.read_text(encoding="utf-8"), Loader=_StrictLoader)
    except FileNotFoundError:
        return [], [f"{path.name}: missing"]
    except (yaml.YAMLError, UnicodeDecodeError) as error:
        return [], [f"{path.name}: not valid YAML: {error}"]
    if not isinstance(content, list):
        return [], [f"{path.name}: expected a list"]

    entries: list[T] = []
    problems: list[str] = []
    for number, entry in enumerate(cast(list[object], content), start=1):
        name = f"entry {number}"
        if isinstance(entry, dict):
            fields = cast(dict[str, object], entry)
            name = str(fields.get("id") or fields.get("key") or name)
        try:
            entries.append(model.model_validate(entry))
        except ValidationError as error:
            for detail in error.errors():
                field = ".".join(str(part) for part in detail["loc"])
                where = f"{field}: " if field else ""
                problems.append(f"{path.name}: {name}: {where}{detail['msg']}")
    return entries, problems


def _check_versions(facts: list[Fact]) -> list[str]:
    problems: list[str] = []
    versions: dict[tuple[str, Lender | None], list[Fact]] = {}
    for fact in sorted(facts, key=lambda f: f.starts):
        versions.setdefault((fact.id, fact.lender), []).append(fact)

    for (fact_id, lender), history in versions.items():
        for older, newer in pairwise(history):
            if newer.starts <= older.ends:
                whom = f" for {lender}" if lender else ""
                problems.append(f"{fact_id}: two versions are active on {newer.starts}{whom}")

    first_seen: dict[str, date] = {}
    for fact in facts:
        first_seen[fact.id] = min(fact.starts, first_seen.get(fact.id, date.max))
    for fact in facts:
        # The two may overlap: lenders moved to new rules on different dates.
        if fact.supersedes and not first_seen.get(fact.supersedes, date.max) < fact.starts:
            problems.append(f"{fact.id}: supersedes {fact.supersedes}, but no earlier one exists")
    return list(dict.fromkeys(problems))
