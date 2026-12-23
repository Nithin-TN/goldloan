"""The Fact model, and the loader that checks facts/*.yaml."""

import warnings
from collections.abc import Hashable
from datetime import date
from enum import StrEnum
from itertools import pairwise
from pathlib import Path
from typing import Annotated, Any, Self, cast

import yaml
from pydantic import (
    BaseModel,
    ConfigDict,
    HttpUrl,
    JsonValue,
    StringConstraints,
    ValidationError,
    model_validator,
)

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
FactId = Annotated[str, StringConstraints(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$")]


class FactError(Exception):
    """The facts are not fit to build from. The message lists every problem found."""


class OverdueFactWarning(UserWarning):
    """A fact has passed its recheck date. It is still used, but someone should look."""


class Confidence(StrEnum):
    VERIFIED = "verified"  # read at source_url on as_of
    REPORTED = "reported"  # taken from a secondary source
    UNVERIFIED = "unverified"  # not confirmed; must not be shown as settled


class Fact(BaseModel):
    """One sourced statement.

    A rule that changes keeps its id and gains a new version, so (id, effective_from)
    identifies a version. The old version stays in the file with effective_to set.
    """

    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)

    id: FactId
    topic: Text
    statement: Text
    value: JsonValue
    unit: Text | None
    source_url: HttpUrl
    source_paragraph: Text
    as_of: date
    effective_from: date | None  # None: not known
    effective_to: date | None = None  # last day in force; None: still in force
    confidence: Confidence
    recheck_by: date
    supersedes: FactId | None = None  # its own id when replacing an earlier version

    @model_validator(mode="after")
    def _dates_in_order(self) -> Self:
        if self.effective_from and self.effective_to and self.effective_to < self.effective_from:
            raise ValueError("effective_to is before effective_from")
        if self.recheck_by < self.as_of:
            raise ValueError("recheck_by is before as_of")
        return self

    @property
    def starts(self) -> date:
        return self.effective_from or date.min

    @property
    def ends(self) -> date:
        return self.effective_to or date.max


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
    facts: list[Fact] = []
    problems: list[str] = [
        f"{path.name}: rename to .yaml, or it would be ignored" for path in directory.glob("*.yml")
    ]
    for path in sorted(directory.glob("*.yaml")):
        found, bad = _read_file(path)
        facts += found
        problems += bad
    if not facts and not problems:
        problems.append(f"no facts found in {directory}")
    # Cross-checks on a partial set would report problems that are not there.
    if not problems:
        problems = _check_versions(facts)
    if problems:
        raise FactError("\n".join(problems))

    today = today or date.today()
    for fact in facts:
        if fact.effective_to is None and fact.recheck_by < today:
            warnings.warn(
                f"{fact.id}: recheck was due {fact.recheck_by}", OverdueFactWarning, stacklevel=2
            )
    return sorted(facts, key=lambda f: (f.id, f.starts))


def _read_file(path: Path) -> tuple[list[Fact], list[str]]:
    try:
        # _StrictLoader is a SafeLoader, so this cannot construct arbitrary objects.
        content: object = yaml.load(path.read_text(encoding="utf-8"), Loader=_StrictLoader)
    except (yaml.YAMLError, UnicodeDecodeError) as error:
        return [], [f"{path.name}: not valid YAML: {error}"]
    if not isinstance(content, list):
        return [], [f"{path.name}: expected a list of facts"]

    facts: list[Fact] = []
    problems: list[str] = []
    for number, entry in enumerate(cast(list[object], content), start=1):
        name = f"fact {number}"
        if isinstance(entry, dict) and "id" in entry:
            name = str(cast(dict[str, object], entry)["id"])
        try:
            facts.append(Fact.model_validate(entry))
        except ValidationError as error:
            for detail in error.errors():
                field = ".".join(str(part) for part in detail["loc"])
                where = f"{field}: " if field else ""
                problems.append(f"{path.name}: {name}: {where}{detail['msg']}")
    return facts, problems


def _check_versions(facts: list[Fact]) -> list[str]:
    problems: list[str] = []
    versions: dict[str, list[Fact]] = {}
    for fact in sorted(facts, key=lambda f: f.starts):
        versions.setdefault(fact.id, []).append(fact)

    for fact_id, history in versions.items():
        for older, newer in pairwise(history):
            if newer.starts <= older.ends:
                problems.append(f"{fact_id}: two versions are active on {newer.starts}")

    for fact in facts:
        if fact.supersedes is None:
            continue
        # A different id may overlap: lenders moved to new rules on different dates.
        if not any(old.starts < fact.starts for old in versions.get(fact.supersedes, [])):
            problems.append(f"{fact.id}: supersedes {fact.supersedes}, but no earlier one exists")
    return problems
