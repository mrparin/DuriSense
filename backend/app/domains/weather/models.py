import enum
from datetime import date, datetime
from uuid import UUID

from sqlalchemy import Date, DateTime, Double, ForeignKey, SmallInteger, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin


class Source(str, enum.Enum):
    TMD = "tmd"
    OPEN_METEO = "open_meteo"


class Condition(str, enum.Enum):
    CLEAR = "CLEAR"
    PARTLY_CLOUDY = "PARTLY_CLOUDY"
    MOSTLY_CLOUDY = "MOSTLY_CLOUDY"
    OVERCAST = "OVERCAST"
    FOG = "FOG"
    LIGHT_RAIN = "LIGHT_RAIN"
    RAIN = "RAIN"
    HEAVY_RAIN = "HEAVY_RAIN"
    THUNDERSTORM = "THUNDERSTORM"
    VERY_COLD = "VERY_COLD"
    COLD = "COLD"
    COOL = "COOL"
    VERY_HOT = "VERY_HOT"


class ForecastPlace(IdMixin, Base):
    """A sub-district that has a farm. Which farm is not kept here."""

    __tablename__ = "forecast_places"
    __table_args__ = (UniqueConstraint("province", "district", "subdistrict"),)

    province: Mapped[str] = mapped_column(String(100))
    district: Mapped[str] = mapped_column(String(100))
    subdistrict: Mapped[str] = mapped_column(String(100))
    latitude: Mapped[float] = mapped_column(Double)
    longitude: Mapped[float] = mapped_column(Double)


class WeatherForecast(Base):
    """What a source said on one day about another. The last answer of every day is kept, to compare with the stations."""

    __tablename__ = "weather_forecasts"

    place_id: Mapped[UUID] = mapped_column(ForeignKey("forecast_places.id", ondelete="CASCADE"), primary_key=True)
    source: Mapped[str] = mapped_column(String(16), primary_key=True)
    issued_on: Mapped[date] = mapped_column(Date, primary_key=True)
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    condition: Mapped[str | None] = mapped_column(String(16))
    temp_max_c: Mapped[float | None] = mapped_column(Double)
    temp_min_c: Mapped[float | None] = mapped_column(Double)
    rain_mm: Mapped[float | None] = mapped_column(Double)
    rain_chance_pct: Mapped[float | None] = mapped_column(Double)
    wind_max_kmh: Mapped[float | None] = mapped_column(Double)
    gust_max_kmh: Mapped[float | None] = mapped_column(Double)


class HourlyForecast(Base):
    """What a source says about the coming hours. Only its last answer is kept."""

    __tablename__ = "hourly_forecasts"

    place_id: Mapped[UUID] = mapped_column(ForeignKey("forecast_places.id", ondelete="CASCADE"), primary_key=True)
    source: Mapped[str] = mapped_column(String(16), primary_key=True)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    condition: Mapped[str | None] = mapped_column(String(16))
    temp_c: Mapped[float | None] = mapped_column(Double)
    rain_mm: Mapped[float | None] = mapped_column(Double)
    rain_chance_pct: Mapped[float | None] = mapped_column(Double)
    wind_kmh: Mapped[float | None] = mapped_column(Double)
    gust_kmh: Mapped[float | None] = mapped_column(Double)


class TmdStatus(Base):
    """One row: whether the Thai Meteorological Department answers. See tmd_status.py."""

    __tablename__ = "tmd_status"

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, autoincrement=False)
    # Both empty while it answers.
    failing_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)
    # The last e-mail about it. Both empty while all is well.
    alerted_state: Mapped[str | None] = mapped_column(String(16))
    alerted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
