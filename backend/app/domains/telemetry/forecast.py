"""Soil moisture one day ahead, and whether that calls for watering.

The method compares: it looks up the hours in the past of the same sensor that were most like now (as moist, drying as
fast, as long after the last rain or watering) and takes what happened in the 24 hours after them. It cannot know that
rain is coming, so every forecast means "without rain or watering".

Whoever changes the method must give it a new version, because the page names the version used.
"""
from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass
import enum
from heapq import nsmallest
import math
from statistics import median

METHOD = "เทียบกับช่วงเวลาที่คล้ายกันในอดีตของเซนเซอร์ตัวเดียวกัน (k-nearest neighbours)"
VERSION = "1.1"  # 1.1 leaves out readings that no soil can cause

AHEAD = 24  # hours
# How far back similar hours are looked for. Soil and roots change, so not further.
MEMORY_HOURS = 60 * 24
# At least this much must have been measured, and at least this many hours must have had a day without rain after them.
NEEDED_HOURS = 14 * 24
NEEDED_EXAMPLES = 100
SIMILAR = 60
# Moisture that goes up by more than this within an hour or two means rain or watering; day and night change it less.
WETTING_RISE = 1.5
LONG_AGO = 240  # hours after which it no longer matters how long ago the soil got wet

# Soil dries slowly. In five months of a real sensor no hour went more than 0.43 points below everything measured in the
# two weeks before it, so a step of more than this is the sensor: out of the soil, a broken cable, no supply.
IMPOSSIBLE_FALL = 5.0
FALL_PER_SILENT_DAY = 3.0  # allowed on top for every day without a value, in which the soil went on drying
COMPARED_HOURS = 14 * 24
# Water runs out of wet soil within hours, and how far is only known after that much time at or below WET_ABOVE.
DRAINED_HOURS = 3 * 24
# The same sensor never kept one value for longer than 16 hours.
STUCK_HOURS = 48

# The page uses the same number, see SOIL_WET_ABOVE. Provisional until a durian specialist confirms it.
WET_ABOVE = 60.0

# There is no limit for watering that suits every orchard: what a sensor shows depends on the soil around it, and one that
# never falls to the limit never says anything. So a limit is suggested from the sensor itself: a day after the soil got
# wet it has drained, and that level is as full as this soil gets. Water is due a little below it.
# A provisional choice: in the orchard it was tried on, the owner opened the water at about this distance.
FULL_FROM, FULL_UNTIL = 24, 48  # hours after a wetting
FULL_NEEDED_HOURS = 18
ONE_WETTING_WITHIN = 6  # hours; the showers of one evening count once
WETTINGS_NEEDED, WETTINGS_USED = 3, 5
LIMIT_BELOW_FULL = 1.5
LOWEST_LIMIT = 5.0  # the lowest that a plot can be given, see Plot.water_below_pct


class AirPull(str, enum.Enum):
    """How strongly the air draws water out of the leaves."""

    LOW = "LOW"
    NORMAL = "NORMAL"
    HIGH = "HIGH"
    VERY_HIGH = "VERY_HIGH"


# By the average VPD of the daytime hours below. The levels say how dry the air is, not what durian can stand: no study
# was found that measured this. They follow the regimes of the air in Chanthaburi, about 0-0.5, 0.5-1.5, 1.5-3 and 2-5 kPa
# (https://www.mdpi.com/2673-4834/7/3/90, table 1), and macadamia trees in orchards limit their stomata from 1.5 to 2.5 kPa
# on. The 0.8-1.6 kPa of the Department of Agriculture is for the temperature of the leaf, which no sensor here measures.
# For people to read only. Nothing measured says how much earlier durian should be watered in dry air, and the sensor of
# the air may hang in the sun, so this must not decide about water.
AIR_LEVELS = ((AirPull.LOW, 0.0), (AirPull.NORMAL, 0.5), (AirPull.HIGH, 1.5), (AirPull.VERY_HIGH, 2.5))
AIR_FROM_HOUR, AIR_UNTIL_HOUR = 10, 16  # local time
AIR_NEEDED_HOURS = 4


def air_level(vpd_kpa: float) -> AirPull:
    return next(pull for pull, from_kpa in reversed(AIR_LEVELS) if vpd_kpa >= from_kpa)


class Advice(str, enum.Enum):
    WATER_NOW = "WATER_NOW"
    WATER_BY_TOMORROW = "WATER_BY_TOMORROW"
    CHECK_TOMORROW = "CHECK_TOMORROW"
    NOT_YET = "NOT_YET"
    SOIL_WET = "SOIL_WET"
    NO_LIMIT = "NO_LIMIT"  # nobody has said yet below which moisture this plot needs water
    # Not for advise() to say. The next five follow the stage of the trees, see watering.advise_in_stage().
    WITHHELD = "WITHHELD"
    LOOK_AT_LEAVES = "LOOK_AT_LEAVES"
    FIRST_WATERING = "FIRST_WATERING"
    WAIT_FOR_BUDS = "WAIT_FOR_BUDS"
    LOOK_FOR_BUDS = "LOOK_FOR_BUDS"
    CHECK_READING = "CHECK_READING"  # the sensor sends values that no soil can cause
    CHECK_SENSOR = "CHECK_SENSOR"  # the last value is too old


class Confidence(str, enum.Enum):
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"


@dataclass(frozen=True)
class Expected:
    value: float
    low: float
    high: float


@dataclass(frozen=True)
class SuggestedLimit:
    water_below: float
    full_level: float  # what the soil holds a day after it got wet
    wettings: int  # how many of them this rests on


@dataclass(frozen=True)
class TrackRecord:
    """How well earlier forecasts of this sensor would have done, each made from what was known at the time."""

    checked: int
    mean_error: float
    unchanged_error: float  # the error of simply expecting no change
    in_range: int
    wetted: int  # not checked, because it rained or somebody watered

    @property
    def confidence(self) -> Confidence:
        if self.checked < 10 or self.mean_error >= self.unchanged_error:
            return Confidence.LOW
        if self.in_range < 0.7 * self.checked:
            return Confidence.LOW
        return Confidence.HIGH if self.mean_error <= 0.75 else Confidence.MEDIUM if self.mean_error <= 2 else Confidence.LOW


def _percentile(ordered: Sequence[float], share: float) -> float:
    position = share * (len(ordered) - 1)
    below = math.floor(position)
    above = min(below + 1, len(ordered) - 1)
    return ordered[below] + (ordered[above] - ordered[below]) * (position - below)


def impossible_hours(levels: Sequence[float | None]) -> set[int]:
    """Hours with a level so far below the two weeks before them that soil cannot have dried that much.

    A sensor that goes wrong slowly is not found this way, nor is one that shows too much.
    """
    found: set[int] = set()
    lowest: deque[tuple[int, float]] = deque()  # of the hours to compare with, the first is the lowest
    drained: deque[int] = deque()
    last = 0
    for hour, level in enumerate(levels):
        if level is None:
            continue
        while lowest and lowest[0][0] < hour - COMPARED_HOURS:
            lowest.popleft()
        while drained and drained[0] < hour - COMPARED_HOURS:
            drained.popleft()
        allowed = IMPOSSIBLE_FALL + FALL_PER_SILENT_DAY * (hour - last - 1) / 24
        if len(drained) >= DRAINED_HOURS and level < lowest[0][1] - allowed:
            found.add(hour)
            continue
        if level <= WET_ABOVE:
            drained.append(hour)
        while lowest and lowest[-1][1] >= level:
            lowest.pop()
        lowest.append((hour, level))
        last = hour
    return found


def is_stuck(levels: Sequence[float | None]) -> bool:
    """Whether the value has not moved at all for two days."""
    newest = [level for level in levels[-STUCK_HOURS:] if level is not None]
    return len(newest) >= 0.8 * STUCK_HOURS and max(newest) - min(newest) < 0.001


class MoistureHistory:
    """Average moisture per hour of one sensor, None where nothing usable was measured. The last hour is now."""

    def __init__(self, levels: Sequence[float | None]):
        self.levels = levels
        self.measured_hours = sum(level is not None for level in levels)
        self.wetted: list[bool] = []
        self._state: list[tuple[float, float, float] | None] = []
        last_wetting: int | None = None
        for hour, level in enumerate(levels):
            before = [value for value in levels[max(0, hour - 3):hour] if value is not None]
            # While the water drains away again, the level is still above what it was before.
            wetting = level is not None and bool(before) and level - min(before) > WETTING_RISE and level > before[-1]
            self.wetted.append(wetting)
            if wetting:
                last_wetting = hour
            if level is None:
                self._state.append(None)
                continue
            earlier = levels[hour - 6] if hour >= 6 else None
            dry_hours = LONG_AGO if last_wetting is None else min(hour - last_wetting, LONG_AGO)
            self._state.append((level, 0.0 if earlier is None else level - earlier, 2 * math.log1p(dry_hours)))
        self.last_wetting = last_wetting
        self._dry_day_after = [self.day_after(hour) == "dry" for hour in range(len(levels))]

    def first_wetting_from(self, hour: int) -> int | None:
        return next((at for at in range(max(0, hour), len(self.wetted)) if self.wetted[at]), None)

    def full_levels(self) -> list[float]:
        """What the soil still held one to two days after each time it got wet, oldest first."""
        wettings: list[list[int]] = []  # first and last hour
        for hour in (hour for hour, wetted in enumerate(self.wetted) if wetted):
            if wettings and hour - wettings[-1][1] <= ONE_WETTING_WITHIN:
                wettings[-1][1] = hour
            else:
                wettings.append([hour, hour])
        found = []
        for number, (_, end) in enumerate(wettings):
            until = wettings[number + 1][0] if number + 1 < len(wettings) else len(self.levels)
            levels = [level for level in self.levels[end + FULL_FROM:min(end + FULL_UNTIL, until)] if level is not None]
            if len(levels) >= FULL_NEEDED_HOURS:
                found.append(median(levels))
        return found

    def suggest_limit(self) -> SuggestedLimit | None:
        """A limit for watering that fits this sensor, None as long as it has not got wet often enough to tell."""
        levels = self.full_levels()[-WETTINGS_USED:]
        if len(levels) < WETTINGS_NEEDED:
            return None
        full = median(levels)
        limit = round(2 * (full - LIMIT_BELOW_FULL)) / 2
        # Soil that stays above what counts as wet does not drain, or the sensor is not calibrated.
        if not LOWEST_LIMIT <= limit < WET_ABOVE:
            return None
        return SuggestedLimit(water_below=limit, full_level=round(full, 1), wettings=len(levels))

    def day_after(self, hour: int) -> str:
        """dry, wet, or unknown when too much of the 24 hours after it is missing or still to come."""
        until = hour + AHEAD
        if until >= len(self.levels) or self.levels[hour] is None or self.levels[until] is None:
            return "unknown"
        if any(self.wetted[hour + 1:until + 1]):
            return "wet"
        # Rain during a silence leaves no trace in the readings.
        missing = sum(level is None for level in self.levels[hour + 1:until])
        return "unknown" if missing > 4 else "dry"

    def examples(self, hour: int) -> list[int]:
        """Hours whose following day was over by then and stayed without rain and watering."""
        return [past for past in range(max(0, hour - MEMORY_HOURS), hour - AHEAD + 1) if self._dry_day_after[past]]

    def expect(self, hour: int) -> Expected | None:
        """Moisture 24 hours after this hour, using nothing that was measured later than it."""
        now = self._state[hour]
        # Just after rain the level jumps up and down, and one number would claim more than the past can tell.
        if now is None or now[0] > WET_ABOVE:
            return None
        if sum(level is not None for level in self.levels[max(0, hour - MEMORY_HOURS):hour + 1]) < NEEDED_HOURS:
            return None
        examples = self.examples(hour)
        if len(examples) < NEEDED_EXAMPLES:
            return None
        level, drop, dry = now
        state = self._state

        def unlike(past: int) -> float:
            other = state[past]
            return (other[0] - level) ** 2 + (other[1] - drop) ** 2 + (other[2] - dry) ** 2

        changes = sorted(self.levels[past + AHEAD] - self.levels[past] for past in nsmallest(SIMILAR, examples, key=unlike))
        # Rounded here, so that advice and track record judge the same numbers that people see.
        low, middle, high = (
            round(min(100.0, max(0.0, level + _percentile(changes, share))), 1) for share in (0.05, 0.5, 0.95)
        )
        return Expected(value=middle, low=low, high=high)

    def track_record(self, days: int = 30, every: int = 6) -> TrackRecord | None:
        """Checks the forecasts of the last days against what was measured."""
        end = len(self.levels) - 1 - AHEAD
        errors, unchanged, in_range, wetted = [], [], 0, 0
        for hour in range(end, max(-1, end - days * 24), -every):
            expected = self.expect(hour)
            after = self.day_after(hour)
            if expected is None or after == "unknown":
                continue
            if after == "wet":
                wetted += 1
                continue
            measured = self.levels[hour + AHEAD]
            errors.append(abs(expected.value - measured))
            unchanged.append(abs(self.levels[hour] - measured))
            in_range += expected.low <= round(measured, 1) <= expected.high
        if not errors:
            return None
        return TrackRecord(len(errors), sum(errors) / len(errors), sum(unchanged) / len(unchanged), in_range, wetted)


def advise(current: float, expected: Expected | None, water_below: float | None) -> Advice | None:
    if current > WET_ABOVE:
        return Advice.SOIL_WET
    if water_below is None:
        return Advice.NO_LIMIT
    if current < water_below:
        return Advice.WATER_NOW
    if expected is None:
        return None
    if expected.value < water_below:
        return Advice.WATER_BY_TOMORROW
    return Advice.CHECK_TOMORROW if expected.low < water_below else Advice.NOT_YET
