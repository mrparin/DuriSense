"""Where the address of a farm is, as precisely as a weather forecast needs it."""

import json
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple
from zoneinfo import ZoneInfo

# The days and hours of both sources of forecasts are those of Thailand.
BANGKOK = ZoneInfo("Asia/Bangkok")
POINTS = Path(__file__).with_name("thai_places.json")


class Place(NamedTuple):
    province: str
    district: str
    # Empty: the sub-district is not known, and the point is the centre of the district.
    subdistrict: str
    latitude: float
    longitude: float


@lru_cache
def _points() -> dict:
    return json.loads(POINTS.read_text(encoding="utf-8"))


def find_place(province: str | None, district: str | None, subdistrict: str | None) -> Place | None:
    """None when even the district is not known: a whole province is too large for one forecast.

    Only the names and points of this list ever leave the system, never what somebody typed as an address.
    """
    known = _points().get(province or "", {}).get(district or "")
    if known is None:
        return None
    latitude, longitude, subdistricts = known
    if subdistrict in subdistricts:
        return Place(province, district, subdistrict, *subdistricts[subdistrict])
    return Place(province, district, "", latitude, longitude)
