"""Turn the readings of consenting farms into a pseudonymised file with its provenance.

Everything that enters the file is listed here on purpose. Names, device codes, serial numbers, notes, exact
plot sizes and districts identify a farm and stay out. Free text never passes through: varieties are matched
against a fixed list, and firmware versions against a pattern.
"""

from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
import hashlib
import hmac
import io
import math
import re
from typing import Any
from uuid import UUID
import zipfile

from sqlalchemy import and_, case, extract, func, literal_column, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.alerts.service import UNTRUSTED_QUALITIES
from app.domains.registry.models import CalibrationRecord, Device, Farm, Plot, SensorAssignment
from app.domains.reports.exporters import WorksheetSpec, build_csv_bytes, build_xlsx_bytes
from app.domains.research.models import ResearchConsent, ResearchDataset
from app.domains.telemetry.derived import calculate_vpd_kpa
from app.domains.telemetry.models import DeviceHealthHistory, SensorReading

SCHEMA_VERSION = "1.1"
VPD_FORMULA = "Tetens 1.0: 0.61078 * exp(17.27*T / (T+237.3)) * (1 - RH/100)"

# Days and hours follow the clock in Thailand, which has no daylight saving time.
DATASET_TZ = timezone(timedelta(hours=7), "Asia/Bangkok")
UTC_OFFSET_SECONDS = 7 * 3600

INTERVAL_SECONDS = {"15m": 900, "1h": 3600, "1d": 86400}
# Measured: 200,000 rows need about 230 MB as CSV but 650 MB as Excel, so Excel files stop earlier.
MAX_ROWS = {"CSV": 200_000, "XLSX": 50_000}
# A province is only named when at least this many farms in the file share it.
MIN_PROVINCE_FARMS = 3

VPD = "vpd_kpa"
WIND_DIRECTION = "wind_direction_deg"
# key: (Thai name, unit). Rain is missing: its readings are running totals, which cannot be averaged.
RESEARCH_METRICS: dict[str, tuple[str, str]] = {
    "air_temperature": ("อุณหภูมิอากาศ", "°C"),
    "air_relative_humidity": ("ความชื้นอากาศ", "%"),
    VPD: ("แรงดึงระเหยน้ำของอากาศ (VPD)", "kPa"),
    "wind_speed_avg_5m": ("ความเร็วลม", "เมตร/วินาที"),
    WIND_DIRECTION: ("ทิศทางลม", "องศา"),
    "illuminance": ("ความเข้มแสง", "lux"),
    "solar_radiation": ("รังสีแสงอาทิตย์", "วัตต์/ตร.ม."),
    "soil_temperature": ("อุณหภูมิดิน", "°C"),
    "soil_moisture": ("ความชื้นดิน", "%"),
    "soil_ec": ("ค่าการนำไฟฟ้าของดิน (EC)", "µS/cm"),
    "soil_ph": ("กรด-ด่างของดิน (pH)", "pH"),
    "soil_n": ("ไนโตรเจนในดิน (N)", "มก./กก."),
    "soil_p": ("ฟอสฟอรัสในดิน (P)", "มก./กก."),
    "soil_k": ("โพแทสเซียมในดิน (K)", "มก./กก."),
}

VARIETIES = (
    "หมอนทอง", "ชะนี", "ก้านยาว", "กระดุมทอง", "พวงมณี", "นกกระจิบ", "นวลทองจันทร์", "สาลิกา",
    "หลงลับแล", "หลินลับแล", "มูซังคิง", "หนามดำ",
)
FIRMWARE_PATTERN = re.compile(r"v?\d[0-9A-Za-z.+-]{0,30}")

DATA_HEADERS = [
    "time_local", "time_utc", "interval", "farm", "plot", "station", "sensor", "metric", "unit",
    "mean", "min", "max", "n_used", "n_excluded",
]
PLACE_HEADERS = ["farm", "plot", "province", "variety", "area_rai_range"]
DEVICE_HEADERS = ["device", "farm", "kind", "sensor_type", "firmware_versions"]
INSTALLATION_HEADERS = ["sensor", "station", "plot", "depth_cm", "from_utc", "to_utc"]
CALIBRATION_HEADERS = ["sensor", "metric", "calibrated_at_utc", "formula", "scale", "offset"]
DICTIONARY = [
    ["time_local", "เวลาเริ่มของช่วง ตามเวลาประเทศไทย (+07:00)"],
    ["time_utc", "เวลาเดียวกันในเวลาสากล (UTC)"],
    ["interval", "ความยาวของช่วง: 15m = 15 นาที, 1h = 1 ชั่วโมง, 1d = 1 วันตามเวลาไทย"],
    ["farm, plot, station, sensor, device", "รหัสแทนชื่อจริง ใช้ได้เฉพาะในชุดข้อมูลนี้ sensor ว่างหมายถึงค่าที่สถานีวัดเอง"],
    ["metric, unit", "สิ่งที่วัดและหน่วยตามที่อุปกรณ์ส่งมา"],
    ["mean, min, max", "ค่าเฉลี่ย ต่ำสุด และสูงสุดของค่าที่ใช้ได้ หลังปรับตามการสอบเทียบแล้ว ทิศทางลมใช้ค่าเฉลี่ยเชิงมุมและไม่มีต่ำสุด/สูงสุด"],
    ["n_used", "จำนวนค่าที่นำมาคำนวณ สำหรับ VPD คือจำนวนช่วงย่อยที่มีทั้งอุณหภูมิและความชื้น"],
    ["n_excluded", "จำนวนค่าที่ตัดออก เพราะอยู่นอกช่วงที่เป็นไปได้หรืออุปกรณ์แจ้งว่าผิดปกติ"],
    ["province", f"แสดงเมื่อเจ้าของสวนอนุญาต และมีอย่างน้อย {MIN_PROVINCE_FARMS} สวนในจังหวัดเดียวกัน"],
    ["variety, area_rai_range", "พันธุ์ทุเรียนตามรายชื่อมาตรฐาน และขนาดแปลงแบบช่วง"],
    ["firmware_versions", "สถานี: รุ่นโปรแกรมที่ส่งเข้ามาในช่วงเวลานี้ เซนเซอร์: รุ่นที่ลงทะเบียนไว้"],
    ["scale, offset", "ค่าที่ใช้ปรับเทียบ: ค่าที่ใช้ = scale x ค่าดิบ + offset"],
]


class DatasetTooLargeError(Exception):
    pass


@dataclass
class DatasetContent:
    rows: list[list[Any]] = field(default_factory=list)
    places: list[list[Any]] = field(default_factory=list)
    devices: list[list[Any]] = field(default_factory=list)
    installations: list[list[Any]] = field(default_factory=list)
    calibrations: list[list[Any]] = field(default_factory=list)
    farm_ids: list[UUID] = field(default_factory=list)


def local_midnight(day: date) -> datetime:
    return datetime.combine(day, time.min, DATASET_TZ).astimezone(timezone.utc)


def shared_period(dataset: ResearchDataset, consent: ResearchConsent, earliest: date) -> tuple[datetime, datetime] | None:
    """The part of the dataset's period this consent covers, as [start, end) in UTC."""
    first_day = max(dataset.start_date, consent.data_from, earliest)
    if first_day > dataset.end_date:
        return None
    return local_midnight(first_day), local_midnight(dataset.end_date + timedelta(days=1))


def pseudonymiser(key: str) -> Callable[[str, UUID | None], str]:
    """Stable names within one dataset. Without the key they cannot be traced back or compared."""
    def name(kind: str, value: UUID | None) -> str:
        if value is None:
            return ""
        digest = hmac.new(bytes.fromhex(key), f"{kind}:{value}".encode(), hashlib.sha256).hexdigest()
        return f"{kind}_{digest[:12]}"
    return name


def variety_name(text: str | None) -> str:
    found = [variety for variety in VARIETIES if variety in (text or "")]
    return ", ".join(found) if found else ("อื่น ๆ" if text and text.strip() else "")


def area_range(rai: float | None) -> str:
    if rai is None:
        return ""
    return next((label for limit, label in ((5, "น้อยกว่า 5"), (20, "5 ถึงน้อยกว่า 20"), (50, "20 ถึงน้อยกว่า 50")) if rai < limit), "50 ขึ้นไป")


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _iso(value: datetime | None) -> str:
    return "" if value is None else _utc(value).strftime("%Y-%m-%dT%H:%M:%SZ")


def _rounded(value: float | None) -> float | None:
    return None if value is None else round(float(value), 3)


@dataclass(frozen=True)
class Bucket:
    start: int  # Unix time
    plot_id: UUID | None
    station_id: UUID
    sensor_id: UUID | None
    metric: str
    unit: str
    mean: float | None
    low: float | None
    high: float | None
    used: int
    excluded: int


async def _averages(
    db: AsyncSession, farm: Farm, period: tuple[datetime, datetime], metrics: Iterable[str], seconds: int, limit: int
) -> list[Bucket]:
    # The constants are inlined so that SELECT and GROUP BY hold the same expression.
    offset, length = literal_column(str(UTC_OFFSET_SECONDS)), literal_column(str(seconds))
    local_epoch = extract("epoch", SensorReading.observed_at) + offset
    start = local_epoch - local_epoch % length - offset

    value = func.coalesce(SensorReading.normalized_value, SensorReading.raw_value)
    used = case((and_(SensorReading.quality.not_in(UNTRUSTED_QUALITIES), value.is_not(None)), value))
    angle = case((SensorReading.metric_key == WIND_DIRECTION, used)) * literal_column(str(math.pi / 180))
    group = (
        start, SensorReading.plot_id, SensorReading.station_id, SensorReading.sensor_id,
        SensorReading.metric_key, SensorReading.unit,
    )
    rows = await db.execute(
        select(
            *group, func.avg(used), func.min(used), func.max(used), func.count(used), func.count(),
            func.avg(func.sin(angle)), func.avg(func.cos(angle)),
        ).where(
            SensorReading.tenant_id == farm.tenant_id,
            SensorReading.farm_id == farm.id,
            SensorReading.observed_at >= period[0],
            SensorReading.observed_at < period[1],
            SensorReading.metric_key.in_(list(metrics)),
        ).group_by(*group).limit(limit + 1)
    )
    buckets = []
    for begin, plot_id, station_id, sensor_id, metric, unit, mean, low, high, count, total, sine, cosine in rows:
        if metric == WIND_DIRECTION:
            # 350 and 10 degrees average to north, not south.
            low = high = mean = None
            if count and math.hypot(sine, cosine) > 1e-6:
                mean = math.degrees(math.atan2(sine, cosine)) % 360
        buckets.append(Bucket(int(begin), plot_id, station_id, sensor_id, metric, unit, mean, low, high, count, total - count))
    if len(buckets) > limit:
        raise DatasetTooLargeError
    return buckets


async def _vpd_averages(
    db: AsyncSession, farm: Farm, period: tuple[datetime, datetime], seconds: int, limit: int
) -> list[Bucket]:
    """VPD is not linear, so it is calculated per hour (or shorter) and only then averaged."""
    window = min(seconds, 3600)
    parts: dict[tuple, dict[str, float]] = defaultdict(dict)
    for item in await _averages(db, farm, period, ("air_temperature", "air_relative_humidity"), window, MAX_ROWS["CSV"]):
        if item.mean is not None:
            parts[(item.start, item.plot_id, item.station_id)][item.metric] = item.mean

    grouped: dict[tuple, list[float]] = defaultdict(list)
    for (begin, plot_id, station_id), pair in parts.items():
        if len(pair) == 2:
            start = (begin + UTC_OFFSET_SECONDS) // seconds * seconds - UTC_OFFSET_SECONDS
            grouped[(start, plot_id, station_id)].append(
                calculate_vpd_kpa(pair["air_temperature"], pair["air_relative_humidity"])
            )
    if len(grouped) > limit:
        raise DatasetTooLargeError
    return [
        Bucket(start, plot_id, station_id, None, VPD, "kPa", sum(values) / len(values), min(values), max(values), len(values), 0)
        for (start, plot_id, station_id), values in grouped.items()
    ]


async def build_content(
    db: AsyncSession, dataset: ResearchDataset, shared: list[tuple[ResearchConsent, Farm, tuple[datetime, datetime]]],
    max_rows: int,
) -> DatasetContent:
    content = DatasetContent()
    name = pseudonymiser(dataset.pseudonym_key)
    seconds = INTERVAL_SECONDS[dataset.interval_bucket]
    measured = [key for key in dataset.metric_keys if key != VPD]

    found: list[tuple[ResearchConsent, Farm, tuple[datetime, datetime], list[Bucket]]] = []
    in_province: dict[str, int] = defaultdict(int)
    room = max_rows
    for consent, farm, period in shared:
        buckets = await _averages(db, farm, period, measured, seconds, room) if measured else []
        room -= len(buckets)
        if VPD in dataset.metric_keys:
            vpd = await _vpd_averages(db, farm, period, seconds, room)
            room -= len(vpd)
            buckets += vpd
        if buckets:
            found.append((consent, farm, period, buckets))
            if consent.include_province and farm.province:
                in_province[farm.province] += 1

    for consent, farm, period, buckets in found:
        content.farm_ids.append(farm.id)
        for item in buckets:
            begin = datetime.fromtimestamp(item.start, timezone.utc)
            content.rows.append([
                begin.astimezone(DATASET_TZ).strftime("%Y-%m-%dT%H:%M:%S+07:00"), _iso(begin), dataset.interval_bucket,
                name("farm", farm.id), name("plot", item.plot_id), name("station", item.station_id),
                name("sensor", item.sensor_id), item.metric, item.unit,
                _rounded(item.mean), _rounded(item.low), _rounded(item.high), item.used, item.excluded,
            ])
        shared_province = consent.include_province and in_province.get(farm.province or "", 0) >= MIN_PROVINCE_FARMS
        await _add_provenance(db, content, farm, period, buckets, name, farm.province if shared_province else "")

    # Sorted by pseudonym: the order must not reveal which farm joined first.
    for table in (content.places, content.devices, content.installations, content.calibrations):
        table.sort(key=lambda row: [str(cell) for cell in row])
    content.rows.sort(key=lambda row: (row[3], row[4], row[5], row[6], row[7], row[1]))
    return content


async def _add_provenance(
    db: AsyncSession, content: DatasetContent, farm: Farm, period: tuple[datetime, datetime],
    buckets: list[Bucket], name: Callable[[str, UUID | None], str], province: str,
) -> None:
    start, end = period
    plots = (await db.scalars(select(Plot).where(Plot.id.in_({item.plot_id for item in buckets if item.plot_id})))).all()
    content.places.append([name("farm", farm.id), "", province, "", ""])
    content.places += [
        [name("farm", farm.id), name("plot", plot.id), province, variety_name(plot.crop_variety), area_range(plot.area_rai)]
        for plot in plots
    ]

    stations = {item.station_id for item in buckets}
    sensors = {item.sensor_id for item in buckets if item.sensor_id}
    reported: dict[UUID, set[str]] = defaultdict(set)
    for station_id, version in await db.execute(
        select(DeviceHealthHistory.station_id, DeviceHealthHistory.firmware_version).distinct().where(
            DeviceHealthHistory.station_id.in_(stations),
            DeviceHealthHistory.recorded_at >= start, DeviceHealthHistory.recorded_at < end,
        )
    ):
        reported[station_id].add(version or "")
    for device in await db.scalars(select(Device).where(Device.id.in_(stations | sensors))):
        kind = "station" if device.id in stations else "sensor"
        versions = reported.get(device.id) or {device.firmware_version or ""}
        content.devices.append([
            name(kind, device.id), name("farm", farm.id), kind,
            device.soil_sensor.sensor_type.value if device.soil_sensor else "WEATHER",
            ", ".join(sorted(version for version in versions if FIRMWARE_PATTERN.fullmatch(version))),
        ])

    for item in await db.scalars(select(SensorAssignment).where(
        SensorAssignment.farm_id == farm.id, SensorAssignment.sensor_id.in_(sensors), SensorAssignment.valid_from < end,
        SensorAssignment.valid_to.is_(None) | (SensorAssignment.valid_to > start),
    )):
        until = _utc(item.valid_to) if item.valid_to and _utc(item.valid_to) < end else None
        content.installations.append([
            name("sensor", item.sensor_id), name("station", item.station_id), name("plot", item.plot_id),
            item.installation_depth_cm, _iso(max(_utc(item.valid_from), start)), _iso(until),
        ])

    # The calibration in force at the start matters as much as the ones made during the period.
    in_force: set[tuple[UUID, str]] = set()
    for record in await db.scalars(
        select(CalibrationRecord)
        .where(CalibrationRecord.sensor_id.in_(sensors), CalibrationRecord.calibrated_at < end)
        .order_by(CalibrationRecord.calibrated_at.desc())
    ):
        for metric in record.metric_keys:
            if (record.sensor_id, metric) in in_force:
                continue
            if _utc(record.calibrated_at) <= start:
                in_force.add((record.sensor_id, metric))
            content.calibrations.append([
                name("sensor", record.sensor_id), metric, _iso(record.calibrated_at), "LINEAR", *record.formula,
            ])


def build_file(dataset: ResearchDataset, content: DatasetContent, file_format: str, made_at: datetime, test_system: bool) -> tuple[bytes, str]:
    """(file, SHA-256 of the data table). The checksum only changes when the data does."""
    data_csv = build_csv_bytes(DATA_HEADERS, content.rows)
    checksum = hashlib.sha256(data_csv).hexdigest()
    metadata = [
        ["ชื่องานวิจัย", dataset.title],
        ["วัตถุประสงค์", dataset.purpose],
        ["รหัสชุดข้อมูล", str(dataset.id)],
        ["ช่วงเวลา", f"{dataset.start_date.isoformat()} ถึง {dataset.end_date.isoformat()} (เวลาไทย)"],
        ["ความละเอียด", dataset.interval_bucket],
        ["จำนวนสวน", len(content.farm_ids)],
        ["จำนวนแถวข้อมูล", len(content.rows)],
        ["สร้างไฟล์เมื่อ (UTC)", _iso(made_at)],
        ["รุ่นของรูปแบบไฟล์", SCHEMA_VERSION],
        ["ค่าที่ไม่นำมาคำนวณ", ", ".join(UNTRUSTED_QUALITIES)],
        ["สูตร VPD", f"{VPD_FORMULA} คำนวณจากค่าเฉลี่ยรายชั่วโมง (หรือ 15 นาทีเมื่อเลือกช่วง 15 นาที) แล้วจึงเฉลี่ย"],
        ["ลายนิ้วมือของตารางข้อมูล (SHA-256)", checksum],
        ["เงื่อนไขการใช้", "ใช้ตามวัตถุประสงค์ข้างต้นเท่านั้น ห้ามพยายามระบุตัวเจ้าของสวน ห้ามส่งต่อ และลบไฟล์เมื่อหมดสิทธิ์"],
    ]
    if test_system:
        metadata.append(["คำเตือน", "ไฟล์นี้มาจากระบบทดสอบ ข้อมูลอาจมาจากเครื่องจำลอง ห้ามใช้เป็นผลการวิจัย"])

    tables = [
        ("data", "ข้อมูล", DATA_HEADERS, content.rows),
        ("places", "สวนและแปลง", PLACE_HEADERS, content.places),
        ("devices", "อุปกรณ์", DEVICE_HEADERS, content.devices),
        ("installations", "การติดตั้งเซนเซอร์", INSTALLATION_HEADERS, content.installations),
        ("calibrations", "การสอบเทียบ", CALIBRATION_HEADERS, content.calibrations),
        ("dictionary", "คำอธิบายคอลัมน์", ["name", "meaning"], [*DICTIONARY, *([key, RESEARCH_METRICS[key][0]] for key in dataset.metric_keys)]),
    ]
    if file_format == "XLSX":
        about = WorksheetSpec(title="เกี่ยวกับไฟล์นี้", headers=["หัวข้อ", "รายละเอียด"], rows=metadata)
        return build_xlsx_bytes([about, *(WorksheetSpec(title=title, headers=headers, rows=rows) for _, title, headers, rows in tables)]), checksum

    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("about.csv", build_csv_bytes(["หัวข้อ", "รายละเอียด"], metadata))
        for file_name, _, headers, rows in tables:
            archive.writestr(f"{file_name}.csv", data_csv if file_name == "data" else build_csv_bytes(headers, rows))
    return out.getvalue(), checksum
