"""An estimate of the Indian gold price, from the daily prices of nbp.pl (NBP below).

Pure functions: no files, network or clock. `build_book` checks the raw values and works out
an estimate for each day. Checks only flag: no price is changed or smoothed. A price that
cannot be trusted is left out of the results and listed.

Each price has three dates:
- published_on: when NBP published it. Anything that looks back in time may use the price
  only from this day.
- price_date: the day the gold price belongs to. Duty follows this day.
- rate_date: the NBP working day before published_on. The rupee rate is from this day.
"""

import statistics
from bisect import bisect_left
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext
from enum import StrEnum
from itertools import pairwise

from goldloan.duty import DutyTable, Rate
from goldloan.loan import Close, ClosingPrices

# NBP changed its method in November 2025 without a notice that we could find. These two dates
# are our inference from comparing its prices with London's, not NBP's statement.
LAST_OLD_METHOD = date(2025, 11, 5)
FIRST_NEW_METHOD = date(2025, 11, 14)

PURE = Decimal(24)
MAX_RATE_AGE = 7  # days; NBP's longest usual break, at Christmas, is 6
MAX_GAP = 4
BIG_MOVE = Decimal(5)  # per cent
# Per cent between two exchange-rate sources. They are set hours apart, so fast days differ by
# more than 1 without either being wrong. Beyond 5 a data error is likelier.
MAX_DIFFERENCE = Decimal(1)
DATA_ERROR = Decimal(5)
# A gap in one direction for this many checked days running is not timing: the rate is doubtful.
# The stretch then reaches outward, both ways, while the gap stays over DRIFT.
DOUBTFUL_RUN = 5
DRIFT = Decimal("0.5")
OLD_AFTER = 3  # days since publication
SAME_PRICE_RUN = 3
UNIT_JUMP = 5  # a change of 5 times or more looks like a wrong unit, not a market
_GOLD_ROUNDING = Decimal("0.005")  # NBP gives gold to 0.01 zloty and the dollar to 0.0001
_DOLLAR_ROUNDING = Decimal("0.00005")

_HUNDRED = Decimal(100)
_CONTEXT = Context(prec=50)
_LOAN_PLACES = Decimal("0.000001")  # the most that loan.py accepts

NO_PRICE = "No price yet. Type your lender's rate."
NOTES = (
    "This is an estimate of the Indian gold price, for testing and learning. It is not a market"
    " price or a promise.",
    "It leaves out GST and local premiums and discounts.",
    "Customs duty is charged on a value the government resets about twice a month, not on the"
    " day's price. The estimate can be slightly off when gold moves fast.",
    "Indian prices can react when a duty change is announced, before it starts. In July 2024 they"
    " fell a day early.",
    "The gold price and the rupee rate are not always set at the same time of day, so daily moves"
    " carry some timing noise.",
    "The gold price is not cross-checked. Only the exchange rate is.",
)
NEW_METHOD_NOTE = (
    "nbp.pl changed how it sets this price in November 2025. Since then it may differ from London's"
    " afternoon price by 1 to 2 per cent on volatile days. The dates of the change are our"
    " inference, not nbp.pl's."
)
OLDER_CESS_NOTE = (
    "An extra cess on the duty may have applied before 2 February 2018. It is not proven, so it is"
    " left out, and the estimate may be up to about 0.3 per cent low."
)
REPORTED_DUTY_NOTE = (
    "Part of the duty rate was read in a reprint, not in the official notification."
)
UNCERTAIN_DATE_NOTE = "The day some prices belong to is uncertain, because of a Polish holiday."
DISPUTED_NOTE = (
    "The exchange rate is disputed on some days: nbp.pl and the US Federal Reserve differ by more"
    " than 1 per cent. They are set hours apart, so this is common when the rupee moves fast."
)
REPEAT_NOTE = (
    "Some prices may repeat the one before because London was closed. Do not read them as a calm"
    " market."
)


class Series(StrEnum):
    GOLD = "gold"  # zloty per gram of pure gold
    RUPEE = "rupee"  # zloty per rupee
    DOLLAR = "dollar"  # zloty per dollar
    H10 = "h10"  # rupees per dollar, from the US Federal Reserve


# Values outside these look like a wrong unit. From 2013 to 2026 the real ones stayed well inside.
SENSIBLE = {
    Series.GOLD: (Decimal(80), Decimal(1100)),
    Series.RUPEE: (Decimal("0.025"), Decimal("0.2")),
    Series.DOLLAR: (Decimal("1.5"), Decimal(10)),
    Series.H10: (Decimal(40), Decimal(200)),
}


class Method(StrEnum):
    OLD = "before the change"  # London's afternoon price of the day before
    UNCERTAIN = "method uncertain"
    NEW = "after the change"


class Kind(StrEnum):
    DUPLICATE = "duplicate"
    CONFLICT = "conflicting duplicate, not used"
    NOT_POSITIVE = "zero, negative or not a number, not used"
    OUT_OF_RANGE = "outside the sensible range, not used"
    UNIT = "possible unit mistake, not used"
    GAP = "gap"
    MISSING = "missing value"
    SAME_PRICE = "same price"
    REPEAT = "possible repeat"
    SHARED_DATE = "shared price date, not used"
    NO_ESTIMATE = "no estimate"
    MOVE = "big move"
    DUTY_CHANGE = "duty change"
    DISAGREE = "exchange rate disputed"
    DOUBTFUL = "rupee rate doubtful"
    RATE_ERROR = "exchange rates too far apart, not used"
    UNCERTAIN = "uncertain"


@dataclass(frozen=True)
class Value:
    """One raw number, on the day its source gave it."""

    on: date
    amount: Decimal
    obtained_on: date | None = None


@dataclass(frozen=True)
class Flag:
    """Something a person should look at. The text never holds a price."""

    kind: Kind
    series: Series
    on: date
    text: str


@dataclass(frozen=True)
class Dates:
    published_on: date
    price_date: date
    rate_date: date
    method: Method
    price_date_uncertain: bool


@dataclass(frozen=True)
class Estimate:
    dates: Dates
    per_gram: Decimal  # rupees, 24 carat, not rounded
    duty: Rate
    possible_repeat: bool = False
    rate_difference: Decimal | None = None  # per cent, where checked; positive if NBP is higher
    # Set when the rupee rate looks wrong for days on end: the largest gap in that stretch, in per
    # cent. The price is kept. Leave these days out of a backtest and of any daily move.
    doubtful_by: Decimal | None = None
    obtained_on: date | None = None

    @property
    def disputed(self) -> bool:
        return self.rate_difference is not None and abs(self.rate_difference) > MAX_DIFFERENCE

    @property
    def doubtful(self) -> bool:
        return self.doubtful_by is not None

    def at(self, purity: Decimal) -> Decimal:
        with localcontext(_CONTEXT):
            return self.per_gram * purity / PURE


@dataclass(frozen=True)
class Moves:
    """The size of daily moves in one period, with duty changes removed, in per cent.

    Moves that start or end on a doubtful day are left out.
    """

    method: Method
    count: int
    average_size: Decimal
    spread: Decimal  # standard deviation
    largest: Decimal


@dataclass(frozen=True)
class Book:
    """Every estimate, oldest first, and everything found while making them."""

    estimates: tuple[Estimate, ...]
    flags: tuple[Flag, ...]
    moves: tuple[Moves, ...]
    counts: dict[Series, int]
    rate_differences: dict[
        date, Decimal
    ]  # per cent, where both sources have a rate; positive if NBP is higher


@dataclass(frozen=True)
class Latest:
    """The newest good price, or a message saying there is none."""

    message: str | None
    estimate: Estimate | None
    old: bool
    notes: tuple[str, ...]


@dataclass(frozen=True)
class LoanPrices:
    """What loan.py needs, with the notes that must be shown beside its result."""

    prices: ClosingPrices  # each close is dated by its price_date
    notes: tuple[str, ...]
    doubtful: tuple[date, ...] = ()  # the days among them whose rupee rate looks wrong


def rupees_per_gram(gold: Decimal, rupee: Decimal, duty: Decimal) -> Decimal:
    """24 carat, from zloty per gram, zloty per rupee, and the total duty in per cent."""
    with localcontext(_CONTEXT):
        return gold / rupee * (1 + duty / _HUNDRED)


def difference(one: Decimal, other: Decimal) -> Decimal:
    """How far apart two values are, in per cent of the lower one."""
    with localcontext(_CONTEXT):
        low, high = sorted((one, other))
        return (high - low) / low * _HUNDRED


def dates_for(published_on: date, working_days: Sequence[date]) -> Dates | None:
    """The three dates of a price. working_days are NBP's, in order, from its rate tables."""
    place = bisect_left(working_days, published_on)
    if place == 0:
        return None
    rate_date = working_days[place - 1]
    if (published_on - rate_date).days > MAX_RATE_AGE:
        return None
    weekday = published_on - timedelta(days=1)
    while weekday.weekday() > 4:
        weekday -= timedelta(days=1)

    if published_on <= LAST_OLD_METHOD:
        # London's price for the last weekday, even one when Warsaw was closed.
        return Dates(published_on, weekday, rate_date, Method.OLD, False)
    method = Method.UNCERTAIN if published_on < FIRST_NEW_METHOD else Method.NEW
    return Dates(published_on, rate_date, rate_date, method, rate_date != weekday)


# Checking the raw values


def screen(series: Series, values: Iterable[Value]) -> tuple[dict[date, Decimal], list[Flag]]:
    """The values that can be used, by day, and what is wrong with the others."""
    flags: list[Flag] = []

    def flag(kind: Kind, on: date, text: str) -> None:
        flags.append(Flag(kind, series, on, text))

    by_day: dict[date, list[Decimal]] = {}
    for value in values:
        by_day.setdefault(value.on, []).append(value.amount)

    low, high = SENSIBLE[series]
    good: dict[date, Decimal] = {}
    for on, amounts in sorted(by_day.items()):
        if not all(amount.is_finite() and amount > 0 for amount in amounts):
            flag(Kind.NOT_POSITIVE, on, "The value is zero, negative or not a number.")
        elif len(set(amounts)) > 1:
            flag(Kind.CONFLICT, on, f"{len(amounts)} different values for one day.")
        elif not low <= amounts[0] <= high:
            flag(Kind.OUT_OF_RANGE, on, "Check the unit.")
        else:
            good[on] = amounts[0]
            if len(amounts) > 1:
                flag(Kind.DUPLICATE, on, f"The same value {len(amounts)} times. Used once.")

    for on in _wrong_side_of_a_jump(good):
        flag(Kind.UNIT, on, f"Next to a change of {UNIT_JUMP} times or more. Check the source.")
        del good[on]
    return good, flags


def _wrong_side_of_a_jump(good: dict[date, Decimal]) -> list[date]:
    """Days that a sudden change of unit makes unusable.

    If the values come back to where they started, only the odd stretch is wrong. If they do
    not, nothing shows which side is wrong, so neither is used.
    """
    level = 0
    levels: dict[date, int] = {}
    before: Decimal | None = None
    for on, amount in good.items():
        if before is not None:
            if amount >= before * UNIT_JUMP:
                level += 1
            elif before >= amount * UNIT_JUMP:
                level -= 1
        levels[on] = level
        before = amount
    if level != 0:
        return list(levels)
    return [on for on, its_level in levels.items() if its_level != 0]


def _gaps_and_runs(
    series: Series, good: dict[date, Decimal], other_days: Iterable[date]
) -> list[Flag]:
    flags: list[Flag] = []
    days = list(good)
    others = sorted(other_days)
    run = 1
    for before, on in pairwise(days):
        if (length := (on - before).days) > MAX_GAP:
            missing = bisect_left(others, on) - bisect_left(others, before + timedelta(days=1))
            why = (
                f"nbp.pl's other tables have {missing} days in between, so values are missing."
                if missing
                else "nbp.pl's other tables have nothing in between either, so it was closed."
            )
            text = f"{length} days after {before}. {why}"
            flags.append(Flag(Kind.GAP, series, on, text))
        run = run + 1 if good[on] == good[before] else 1
        if run == SAME_PRICE_RUN:
            text = f"The same value {run} times running, or more."
            flags.append(Flag(Kind.SAME_PRICE, series, on, text))
    return flags


# Building the estimates


@dataclass
class _Work:
    flags: list[Flag] = field(default_factory=list[Flag])

    def flag(self, kind: Kind, on: date, text: str, series: Series = Series.GOLD) -> None:
        self.flags.append(Flag(kind, series, on, text))


def build_book(
    raw: Mapping[Series, Sequence[Value]], duty: DutyTable, *, today: date | None = None
) -> Book:
    """Check the raw values and work out every estimate. Never raises on bad values.

    With today given, anything dated later is ignored.
    """
    with localcontext(_CONTEXT):
        return _build(raw, duty, today)


def _build(raw: Mapping[Series, Sequence[Value]], duty: DutyTable, today: date | None) -> Book:
    work = _Work()
    good: dict[Series, dict[date, Decimal]] = {}
    for series in Series:
        values = [v for v in raw.get(series, ()) if today is None or v.on <= today]
        good[series], flags = screen(series, values)
        work.flags += flags
    gold, rupee, dollar, h10 = (good[series] for series in Series)
    # Every day NBP published anything, even a value we do not use.
    seen = {
        s: {v.on for v in raw.get(s, ()) if today is None or v.on <= today}
        for s in (Series.GOLD, Series.RUPEE, Series.DOLLAR)
    }
    working_days = sorted({on for days in seen.values() for on in days})
    work.flags += _gaps_and_runs(Series.GOLD, gold, working_days)
    work.flags += _gaps_and_runs(Series.RUPEE, rupee, seen[Series.GOLD] | seen[Series.DOLLAR])

    for series, days in seen.items():
        for on in working_days:
            if on not in days and on >= min(days, default=date.max):
                text = "nbp.pl published other values this day, but not this one."
                work.flag(Kind.MISSING, on, text, series)

    differences = _check_rates(work, rupee, dollar, h10)
    stretches = doubtful_stretches(differences)
    dated = _date_prices(work, gold, working_days)
    repeats = _find_repeats(work, gold, dated, dollar)

    obtained: dict[tuple[Series, date], date] = {}
    for series in (Series.GOLD, Series.RUPEE):
        for value in raw.get(series, ()):
            if value.obtained_on:
                obtained[series, value.on] = value.obtained_on

    estimates: list[Estimate] = []
    for dates in dated:
        on = dates.published_on
        rate = duty.on(dates.price_date)
        if isinstance(rate, str):
            work.flag(Kind.NO_ESTIMATE, on, rate)
        elif abs(differences.get(dates.rate_date, Decimal(0))) > DATA_ERROR:
            text = f"The rupee rate of {dates.rate_date} is probably a data error."
            work.flag(Kind.NO_ESTIMATE, on, text)
        elif dates.rate_date not in rupee:
            work.flag(Kind.NO_ESTIMATE, on, f"No usable rupee rate for {dates.rate_date}.")
        else:
            price = rupees_per_gram(gold[on], rupee[dates.rate_date], rate.total)
            fetched = [
                day
                for key in ((Series.GOLD, on), (Series.RUPEE, dates.rate_date))
                if (day := obtained.get(key))
            ]
            stretch = next((s for s in stretches if s.first <= dates.rate_date <= s.last), None)
            if stretch:
                text = f"nbp.pl's rate of {dates.rate_date} is in a stretch that looks wrong."
                work.flag(Kind.DOUBTFUL, on, text)
            estimates.append(
                Estimate(
                    dates=dates,
                    per_gram=price,
                    duty=rate,
                    possible_repeat=on in repeats,
                    rate_difference=differences.get(dates.rate_date),
                    doubtful_by=stretch.largest if stretch else None,
                    obtained_on=max(fetched, default=None),
                )
            )

    moves = _check_moves(work, estimates)
    _check_raw_moves(work, gold, {e.dates.published_on for e in estimates})
    return Book(
        estimates=tuple(estimates),
        flags=tuple(sorted(work.flags, key=lambda f: (f.on, f.series, f.kind))),
        moves=moves,
        counts={series: len(good[series]) for series in Series},
        rate_differences=differences,
    )


def _check_rates(
    work: _Work, rupee: dict[date, Decimal], dollar: dict[date, Decimal], h10: dict[date, Decimal]
) -> dict[date, Decimal]:
    """How far NBP's rupees per dollar are from the Federal Reserve's, on days that have both."""
    differences: dict[date, Decimal] = {}
    for on in sorted(rupee.keys() & dollar.keys() & h10.keys()):
        rate = dollar[on] / rupee[on]
        apart = difference(rate, h10[on])
        differences[on] = apart if rate > h10[on] else -apart
        if apart > MAX_DIFFERENCE:
            kind = Kind.RATE_ERROR if apart > DATA_ERROR else Kind.DISAGREE
            text = f"nbp.pl and H.10 are {apart:.2f} per cent apart."
            work.flag(kind, on, text, Series.RUPEE)
    return differences


@dataclass(frozen=True)
class Stretch:
    """Days, both ends included, when NBP's rupee rate looks wrong."""

    first: date
    last: date
    largest: Decimal  # the largest gap, in per cent, without its sign


def doubtful_stretches(differences: Mapping[date, Decimal]) -> list[Stretch]:
    """Where NBP and H.10 differ the same way for too long. Days without H.10 do not break a run."""
    days = sorted(differences)
    stretches: list[Stretch] = []
    for sign in (1, -1):
        gaps = [differences[day] * sign for day in days]
        start = 0
        while start < len(days):
            # A stretch over DRIFT counts if it holds a long enough run over MAX_DIFFERENCE.
            end = start
            run = longest = 0
            while end < len(days) and gaps[end] > DRIFT:
                run = run + 1 if gaps[end] > MAX_DIFFERENCE else 0
                longest = max(longest, run)
                end += 1
            if longest >= DOUBTFUL_RUN:
                stretches.append(Stretch(days[start], days[end - 1], max(gaps[start:end])))
            start = end + 1
    return sorted(stretches, key=lambda s: s.first)


def _date_prices(work: _Work, gold: dict[date, Decimal], working_days: list[date]) -> list[Dates]:
    dated: list[Dates] = []
    for on in gold:
        dates = dates_for(on, working_days)
        if dates is None:
            text = f"No nbp.pl rate table in the {MAX_RATE_AGE} days before it."
            work.flag(Kind.NO_ESTIMATE, on, text)
            continue
        dated.append(dates)
        if dates.method is Method.UNCERTAIN:
            work.flag(Kind.UNCERTAIN, on, "nbp.pl's method may be the old or the new one.")
        if dates.price_date_uncertain:
            text = f"Published after a Polish holiday. price_date {dates.price_date} is uncertain."
            work.flag(Kind.UNCERTAIN, on, text)

    sharing: dict[date, list[Dates]] = {}
    for dates in dated:
        sharing.setdefault(dates.price_date, []).append(dates)
    for price_date, group in sharing.items():
        if len(group) > 1:
            for dates in group:
                text = f"{len(group)} prices belong to {price_date}. None is used."
                work.flag(Kind.SHARED_DATE, dates.published_on, text)
    return [dates for dates in dated if len(sharing[dates.price_date]) == 1]


def _find_repeats(
    work: _Work, gold: dict[date, Decimal], dated: list[Dates], dollar: dict[date, Decimal]
) -> set[date]:
    """Days when the price in dollars did not move, as when London was closed."""
    repeats: set[date] = set()
    before: tuple[Decimal, Decimal] | None = None  # the price in dollars, and its rounding
    for dates in dated:
        price, rate = gold[dates.published_on], dollar.get(dates.rate_date)
        if rate is None:
            before = None
            continue
        now = (price / rate, _GOLD_ROUNDING / price + _DOLLAR_ROUNDING / rate)
        if before and abs(now[0] / before[0] - 1) <= now[1] + before[1]:
            repeats.add(dates.published_on)
            text = (
                f"The dollar price for {dates.price_date} equals the one before. London may have"
                " been closed. Do not read it as a calm market."
            )
            work.flag(Kind.REPEAT, dates.published_on, text)
        before = now
    return repeats


def _check_moves(work: _Work, estimates: list[Estimate]) -> tuple[Moves, ...]:
    """Flag big moves and duty changes, and measure each side of the change of method."""
    sizes: dict[Method, list[Decimal]] = {}
    for before, after in pairwise(estimates):
        on = after.dates.published_on
        move = (after.per_gram / before.per_gram - 1) * _HUNDRED
        without = (
            after.per_gram / after.duty.factor / (before.per_gram / before.duty.factor) - 1
        ) * _HUNDRED
        # A move into or out of a doubtful stretch is partly the bad rate, not the market.
        doubtful = before.doubtful or after.doubtful
        if before.dates.method is after.dates.method and not doubtful:
            sizes.setdefault(after.dates.method, []).append(without)

        days = f"{before.dates.price_date} to {after.dates.price_date}"
        if after.duty.total != before.duty.total:
            text = (
                f"{days}: duty went from {_plain(before.duty.total)} to"
                f" {_plain(after.duty.total)} per cent. The estimate moved {move:+.2f} per cent,"
                f" or {without:+.2f} without the duty change."
            )
            if before.duty.older_cess_unproven and not after.duty.older_cess_unproven:
                text += " This step is possibly not real: gold may have paid an older cess."
            work.flag(Kind.DUTY_CHANGE, on, text)
            if abs(without) > BIG_MOVE:
                text = f"{days}: {without:+.2f} per cent without the duty change."
                work.flag(Kind.MOVE, on, text)
        elif abs(move) > BIG_MOVE:
            text = f"{days}: {move:+.2f} per cent."
            work.flag(Kind.MOVE, on, text + (" The rupee rate is doubtful." if doubtful else ""))
    return tuple(
        Moves(
            method=method,
            count=len(found),
            average_size=sum((abs(m) for m in found), Decimal(0)) / len(found),
            spread=statistics.pstdev(found),
            largest=max(found, key=abs),
        )
        for method in Method
        if (found := sizes.get(method))
    )


def _check_raw_moves(work: _Work, gold: dict[date, Decimal], estimated: set[date]) -> None:
    """Without an estimate on both days, a big move is measured in zloty instead."""
    days = list(gold)
    for before, on in pairwise(days):
        move = (gold[on] / gold[before] - 1) * _HUNDRED
        if abs(move) > BIG_MOVE and not {before, on} <= estimated:
            work.flag(Kind.MOVE, on, f"{before} to {on}: {move:+.2f} per cent in zloty.")


def _plain(number: Decimal) -> str:
    return f"{number.normalize():f}"


# Using the estimates


def latest(book: Book, today: date) -> Latest:
    """The last good price, with its dates. It never raises, and says when it is old."""
    known = [e for e in book.estimates if e.dates.published_on <= today]
    if not known:
        return Latest(NO_PRICE, None, False, ())
    estimate = known[-1]
    dates = estimate.dates
    notes: list[str] = []
    age = (today - dates.published_on).days
    if age > OLD_AFTER:
        notes.append(f"Prices are old: the last good one was published {age} days ago.")
    unused = {
        f.on: f.text
        for f in book.flags
        if f.series is Series.GOLD
        and dates.published_on < f.on <= today
        and (f.kind is Kind.NO_ESTIMATE or f.kind.endswith("not used"))
    }
    notes += [f"The price published on {on} is not used. {text}" for on, text in unused.items()]
    return Latest(None, estimate, age > OLD_AFTER, (*notes, *_notes([estimate])))


def closing_prices(
    book: Book,
    valued_on: date,
    *,
    days: int = 30,
    purities: Sequence[Decimal] = (PURE, Decimal(22)),
) -> LoanPrices:
    """The estimates that were known on the valuation date, for the days before it.

    The day given to loan.py is price_date. Only prices published on or before the valuation
    date are included, so nothing here looks ahead.
    """
    window = [
        e
        for e in book.estimates
        if e.dates.published_on <= valued_on and 1 <= (valued_on - e.dates.price_date).days <= days
    ]
    with localcontext(_CONTEXT):
        closes = tuple(
            Close(
                e.dates.price_date,
                purity,
                e.at(purity).quantize(_LOAN_PLACES, rounding=ROUND_HALF_EVEN),
            )
            for e in window
            for purity in purities
        )
    return LoanPrices(
        prices=ClosingPrices(closes),
        notes=_notes(window) if window else (NO_PRICE,),
        doubtful=tuple(e.dates.price_date for e in window if e.doubtful),
    )


def _notes(estimates: Sequence[Estimate]) -> tuple[str, ...]:
    """The limits that apply to every estimate, then those that apply to these ones."""
    sometimes: list[tuple[str, Callable[[Estimate], bool]]] = [
        (NEW_METHOD_NOTE, lambda e: e.dates.method is not Method.OLD),
        (OLDER_CESS_NOTE, lambda e: e.duty.older_cess_unproven),
        (REPORTED_DUTY_NOTE, lambda e: e.duty.reported),
        (UNCERTAIN_DATE_NOTE, lambda e: e.dates.price_date_uncertain),
        (REPEAT_NOTE, lambda e: e.possible_repeat),
        (DISPUTED_NOTE, lambda e: e.disputed and not e.doubtful),
    ]
    found = (note for note, applies in sometimes if any(map(applies, estimates)))
    wrong = max((e.doubtful_by for e in estimates if e.doubtful_by), default=None)
    doubtful = (doubtful_note(wrong),) if wrong else ()
    return (credit(estimates), *doubtful, *NOTES, *found)


def doubtful_note(largest: Decimal) -> str:
    return f"nbp.pl's rupee rate looks wrong on these days, by up to about {largest:.0f} per cent."


def credit(estimates: Sequence[Estimate]) -> str:
    """The source line that nbp.pl's terms ask for, dated by the newest price used."""
    published = max(e.dates.published_on for e in estimates)
    obtained = max((e.obtained_on for e in estimates if e.obtained_on), default=None)
    when = f"{obtained:%d.%m.%Y}" if obtained else "on an unknown date"
    return (
        f"Source: nbp.pl. Data published {published:%d.%m.%Y}, obtained {when}."
        " Processed by us: converted to rupees, with import duty added."
    )
