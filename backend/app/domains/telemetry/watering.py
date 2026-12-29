"""How much water a durian tree uses, how long one watering lasts and how long it should take.

Rough figures to plan with: they leave out rain and what the soil can hold.
"""
from calendar import monthrange
from dataclasses import dataclass
from datetime import date
import math

from app.domains.registry.models import GrowthStage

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
    needs = litres_a_day(canopy_width_m, day, stage) if canopy_width_m else None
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
    )
