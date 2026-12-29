"""How much water a durian tree uses, how long one watering lasts, how long it should take, and what its stage asks for.

Rough figures to plan with: they leave out rain and what the soil can hold.
"""
from calendar import monthrange
from dataclasses import dataclass
from datetime import date, datetime, timedelta
import math

from app.domains.registry.models import GrowthStage
from app.domains.telemetry.forecast import Advice

# Reference evapotranspiration (mm a month) and crop coefficient of durian in Chanthaburi, from tables 1 and 2 of
# "การศึกษาปริมาณความต้องการน้ำและวิธีการให้น้ำที่เหมาะสมสำหรับทุเรียนพันธุ์หมอนทอง", Burapha University 2564,
# https://buuir.buu.ac.th/handle/1234567890/3948. One millimetre is one litre per square metre.
_MONTHS = {
    1: (121, 0.6), 2: (116, 0.85), 3: (128, 0.85), 4: (119, 0.75), 5: (104, 0.6), 6: (84, 0.6),
    7: (86, 0.6), 8: (89, 0.6), 9: (91, 0.6), 10: (107, 0.6), 11: (120, 0.6), 12: (118, 0.75),
}

# By growth stage, and the share added for water that never reaches the roots: table 1 and section 3.4 of Thongnim and
# Srinil 2025, a trial in Chanthaburi, https://doi.org/10.1007/s43926-025-00227-0.
_STAGES = {
    GrowthStage.BRANCH: 0.75, GrowthStage.FLOWER_INDUCTION: 0.0, GrowthStage.FLOWERING: 0.85,
    GrowthStage.FRUIT_SET: 0.8, GrowthStage.YOUNG_FRUIT: 0.95, GrowthStage.FRUIT_GROWTH: 1.0,
    GrowthStage.RIPENING: 0.9,
}
LOST = 0.3

# Bringing on the flowers, from the Department of Agriculture's "การปลูกทุเรียน", page 23,
# https://www.doa.go.th/share/attachment.php?aid=2973: no water for 10-14 days, until the leaves at the ends of the
# branches droop at 10:00 and 14:30; then once 300-400 litres a tree; then nothing for 4-5 days, to see whether buds come.
# Too strong a drought hinders the flowers instead, https://consensus.app/papers/details/w:79dd5d1b-8fa7-49e9-9fb0-defea215b7c4/
LOOK_AT_LEAVES_AFTER = timedelta(days=10)
FIRST_LITRES = (300, 400)
LOOK_FOR_BUDS_AFTER = timedelta(days=4)
# People water first and change the stage on the page later that day.
STAGE_SET_LATE = timedelta(days=1)

# For messages; the page has the same names in lib/growth-stages.ts.
STAGE_NAMES = {
    GrowthStage.BRANCH: "แตกใบและบำรุงต้น", GrowthStage.FLOWER_INDUCTION: "กักโศก", GrowthStage.FIRST_WATERING: "ชักนำตาดอก",
    GrowthStage.FLOWERING: "ดอกกำลังพัฒนา", GrowthStage.FRUIT_SET: "ดอกบานและติดผล", GrowthStage.YOUNG_FRUIT: "ผลอ่อน",
    GrowthStage.FRUIT_GROWTH: "ขยายผล", GrowthStage.RIPENING: "ผลใกล้แก่",
}


@dataclass(frozen=True)
class WateringPlan:
    """Per tree. None where the plot lacks the number that it takes."""

    needs_litres_a_day: float | None = None  # what the tree uses; 0 while water is held back
    give_litres_a_day: float | None = None  # with what gets lost on the way
    minutes: int | None = None  # as set for the plot
    litres: float | None = None  # what the tree gets in those minutes
    lasts_days: float | None = None
    every_days: int | None = None  # as set for the plot
    should_take_minutes: float | None = None  # to give enough for those days
    # Only for the first watering after water was held back, which is given once and not by the day.
    first_litres_low: float | None = None
    first_litres_high: float | None = None
    first_minutes_low: float | None = None
    first_minutes_high: float | None = None


def litres_a_day(canopy_width_m: float, day: date, stage: GrowthStage | None = None) -> float:
    evapotranspiration, coefficient = _MONTHS[day.month]
    if stage:
        coefficient = _STAGES[stage]
    canopy = math.pi * (canopy_width_m / 2) ** 2
    return evapotranspiration * coefficient / monthrange(day.year, day.month)[1] * canopy


def plan_watering(
    day: date, canopy_width_m: float | None, emitters_per_tree: int | None, emitter_lph: float | None,
    minutes: int | None, every_days: int | None, stage: GrowthStage | None = None,
) -> WateringPlan:
    first = stage is GrowthStage.FIRST_WATERING
    needs = litres_a_day(canopy_width_m, day, stage) if canopy_width_m and not first else None
    give = needs * (1 + LOST) if needs is not None else None
    litres_a_minute = emitters_per_tree * emitter_lph / 60 if emitters_per_tree and emitter_lph else None
    litres = litres_a_minute * minutes if litres_a_minute and minutes else None
    return WateringPlan(
        needs_litres_a_day=needs,
        give_litres_a_day=give,
        minutes=minutes,
        litres=litres,
        lasts_days=litres / give if litres and give else None,
        every_days=every_days,
        should_take_minutes=give * every_days / litres_a_minute if give and every_days and litres_a_minute else None,
        first_litres_low=FIRST_LITRES[0] if first else None,
        first_litres_high=FIRST_LITRES[1] if first else None,
        first_minutes_low=FIRST_LITRES[0] / litres_a_minute if first and litres_a_minute else None,
        first_minutes_high=FIRST_LITRES[1] / litres_a_minute if first and litres_a_minute else None,
    )


def advise_in_stage(
    stage: GrowthStage | None, by_moisture: Advice | None, days_from: datetime | None, now: datetime
) -> Advice | None:
    """What the stage makes of the advice that soil moisture alone gives.

    `days_from` is where the days of the stage are counted from: while water is held back, since when the soil has not got
    wet; afterwards, the first watering, or None as long as the soil shows none.
    """
    if stage is GrowthStage.FLOWER_INDUCTION:
        if by_moisture is Advice.SOIL_WET:
            return by_moisture
        long_dry = days_from is not None and now - days_from >= LOOK_AT_LEAVES_AFTER
        return Advice.LOOK_AT_LEAVES if long_dry else Advice.WITHHELD
    if stage is GrowthStage.FIRST_WATERING:
        if days_from is None:
            return by_moisture if by_moisture is Advice.SOIL_WET else Advice.FIRST_WATERING
        return Advice.LOOK_FOR_BUDS if now - days_from >= LOOK_FOR_BUDS_AFTER else Advice.WAIT_FOR_BUDS
    return by_moisture
