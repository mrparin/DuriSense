"""Values that no sensor measures but that follow from its readings.

Whoever changes a formula must give it a new version, because reports and research data name the version used.
"""
from collections.abc import Callable
from dataclasses import dataclass
import math

# Readings of one station within the same five minutes give one calculated value.
PAIR_SECONDS = 300

# How many lux of daylight go with one W/m2 of solar radiation. Between about 110 and 130, depending on sun and cloud.
LUX_PER_WM2 = 120.0


@dataclass(frozen=True)
class DerivedMetric:
    key: str
    label_th: str
    unit: str
    formula: str
    version: str
    calculate: Callable[..., float | None]
    # The readings it follows from, in the order in which `calculate` takes them.
    inputs: tuple[str, ...] = ("air_temperature", "air_relative_humidity")

    @property
    def description(self) -> str:
        return f"{self.formula} · รุ่น {self.version}"


def calculate_vpd_kpa(air_temp_c: float, air_rh_pct: float) -> float:
    """Vapour pressure deficit: how strongly the air draws water out of the leaves."""
    clamped_rh = max(0.0, min(100.0, air_rh_pct))
    es = 0.61078 * math.exp((17.27 * air_temp_c) / (air_temp_c + 237.3))
    vpd = es * (1.0 - (clamped_rh / 100.0))
    return round(max(0.0, vpd), 3)


def calculate_dew_point_c(air_temp_c: float, air_rh_pct: float) -> float | None:
    """The temperature at which this air would form dew. Undefined for perfectly dry air."""
    if air_rh_pct <= 0:
        return None
    gamma = math.log(min(100.0, air_rh_pct) / 100.0) + (17.27 * air_temp_c) / (air_temp_c + 237.3)
    return round(237.3 * gamma / (17.27 - gamma), 2)


def estimate_solar_radiation_wm2(illuminance_lux: float) -> float:
    """What a pyranometer would show, roughly. A lux meter sees only visible light, so this is no measurement."""
    return round(max(0.0, illuminance_lux) / LUX_PER_WM2, 1)


DERIVED_METRICS = {
    metric.key: metric
    for metric in (
        DerivedMetric(
            "vpd_kpa", "แรงดึงระเหยน้ำของอากาศ (VPD)", "kPa",
            "Tetens: 0.61078 × exp(17.27 T / (T + 237.3)) × (1 − RH / 100)", "1.0", calculate_vpd_kpa,
        ),
        DerivedMetric(
            "dew_point", "อุณหภูมิจุดน้ำค้าง", "°C",
            "Magnus-Tetens: 237.3 g / (17.27 − g), g = ln(RH / 100) + 17.27 T / (T + 237.3)", "1.0",
            calculate_dew_point_c,
        ),
        # Not "solar_radiation": that key is kept for stations that measure it.
        DerivedMetric(
            "solar_radiation_est", "พลังงานแสงอาทิตย์ (ค่าประมาณ)", "W/m²",
            f"ความเข้มแสง (lux) ÷ {LUX_PER_WM2:g}", "1.0", estimate_solar_radiation_wm2, ("illuminance",),
        ),
    )
}
