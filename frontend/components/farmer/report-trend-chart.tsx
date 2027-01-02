"use client";

import { useEffect, useMemo, useRef, useState } from "react";

type Bucket = { bucket_start: string; avg_soil_moisture: number | null; avg_air_temp: number | null; rainfall_mm: number | null };
type Report = { bucket_interval: string; start_date: string; end_date: string; timezone: string; period_buckets: Bucket[] };
type Point = { slot: number; x: number; y: number; value: number };

const HOUR = 3_600_000;
const DAY = 24 * HOUR;
const PAD = { left: 44, right: 16, top: 30, bottom: 30 };
const SPACING = 44; // room for the name of the next plot

// A plot covers at least `span`, so that a change of a few tenths does not look like a drought.
const PLOTS = [
  { key: "avg_soil_moisture", label: "ความชื้นดินเฉลี่ย", short: "ความชื้นดิน", unit: "%", color: "#2563eb", height: 150, span: 4, bars: false },
  { key: "avg_air_temp", label: "อุณหภูมิอากาศเฉลี่ย", short: "อุณหภูมิอากาศ", unit: "°C", color: "#e0633b", height: 150, span: 6, bars: false },
  { key: "rainfall_mm", label: "ปริมาณน้ำฝน", short: "ฝน", unit: "มม.", color: "#0369a1", height: 72, span: 4, bars: true },
] as const;

/** Round numbers that hold every value, three to six of them. */
function roundScale(low: number, high: number): number[] {
  const step = [1, 2, 5, 10, 20, 50, 100, 200].find((candidate) => (high - low) / candidate <= 4) ?? 500;
  const first = Math.floor(low / step);
  return Array.from({ length: Math.ceil(high / step) - first + 1 }, (_, idx) => (first + idx) * step);
}

function layoutOf({ bucket_interval, start_date, end_date, timezone: timeZone, period_buckets }: Report, width: number) {
  const slotMs = bucket_interval === "1h" ? HOUR : DAY;
  const buckets = period_buckets.filter((b) => PLOTS.some(({ key }) => b[key] !== null));
  if (buckets.length === 0) return null;
  // A day begins at midnight in the orchard, so slots are counted from the first bucket and not from midnight UTC.
  const origin = Date.parse(buckets[0].bucket_start);
  const slotOf = (iso: string, shift = 0) => Math.floor((Date.parse(iso) + shift - origin) / slotMs);
  // Every hour or day of the report has its own place, also when nothing was measured in it. One of which the
  // report covers less than half an hour counts only when it has data: a device may not have had its turn yet.
  const firstSlot = Math.min(slotOf(start_date, HOUR / 2), 0);
  const lastSlot = Math.max(slotOf(end_date, -HOUR / 2), slotOf(buckets[buckets.length - 1].bucket_start));
  const slotCount = lastSlot - firstSlot + 1;

  const shown = PLOTS.filter(({ key }) => buckets.some((b) => b[key] !== null));
  const right = width - PAD.right;
  // Bars need half a bar of room at both ends.
  const edge = shown.some(({ bars }) => bars) ? Math.min(9, (right - PAD.left) / slotCount / 2) : 0;
  const innerW = right - PAD.left - 2 * edge;
  const slotWidth = innerW / Math.max(1, slotCount - 1);
  const xFor = (slot: number) => PAD.left + edge + (slotCount === 1 ? innerW / 2 : (slot - firstSlot) * slotWidth);

  const dayOf = (slot: number) => new Date(origin + slot * slotMs).toLocaleDateString("th-TH", { timeZone, day: "numeric", month: "short" });
  const timeOf = (slot: number) => new Date(origin + slot * slotMs).toLocaleTimeString("th-TH", { timeZone, hour: "2-digit", minute: "2-digit" });
  const nameOf = (slot: number) => (slotMs === DAY ? dayOf(slot) : `${dayOf(slot)} ${timeOf(slot)}-${timeOf(slot + 1)} น.`);

  let top = PAD.top;
  const plots = shown.map((plot) => {
    const values = buckets.flatMap((b) => b[plot.key] ?? []);
    const low = Math.min(...values);
    const high = Math.max(...values);
    const room = Math.max(0, plot.span - (high - low)) / 2;
    const scale = plot.bars ? [0, Math.max(plot.span, Math.ceil(high))] : roundScale(Math.max(0, low - room), high + room);
    const bottom = top + plot.height;
    const yFor = (value: number) => bottom - ((value - scale[0]) / (scale[scale.length - 1] - scale[0])) * plot.height;
    const points = buckets.flatMap((b): Point[] => {
      const value = b[plot.key];
      const slot = slotOf(b.bucket_start);
      return value === null ? [] : [{ slot, x: xFor(slot), y: yFor(value), value }];
    });

    // The solid line stops where a slot is missing. A dashed one leads the eye across.
    const follows = (idx: number) => idx > 0 && points[idx].slot === points[idx - 1].slot + 1;
    const spot = ({ x, y }: Point) => `${x.toFixed(1)} ${y.toFixed(1)}`;
    const gaps: Array<{ x: number; width: number }> = [];
    const addGap = (from: number, to: number) => {
      if (from > to) return;
      const left = Math.max(PAD.left, xFor(from) - slotWidth / 2);
      gaps.push({ x: left, width: Math.min(right, xFor(to) + slotWidth / 2) - left });
    };
    points.forEach(({ slot }, idx) => addGap(idx === 0 ? firstSlot : points[idx - 1].slot + 1, slot - 1));
    addGap(points[points.length - 1].slot + 1, lastSlot);

    const placed = {
      ...plot,
      top,
      bottom,
      points,
      gaps,
      scale: scale.map((value) => ({ value, y: yFor(value) })),
      line: points.map((point, idx) => `${follows(idx) ? "L" : "M"} ${spot(point)}`).join(" "),
      bridges: points.flatMap((point, idx) => (idx > 0 && !follows(idx) ? [`M ${spot(points[idx - 1])} L ${spot(point)}`] : [])).join(" "),
      // With few points each one is marked. With many, only those that no line leads to.
      dots: slotCount <= 31 ? points : points.filter((_, idx) => !follows(idx) && !(idx + 1 < points.length && follows(idx + 1))),
    };
    top = bottom + SPACING;
    return placed;
  });

  // Hours are marked at round times of the day, and midnight carries the date.
  const most = Math.max(2, Math.round(innerW / (width < 500 ? 52 : 84)));
  const slots = Array.from({ length: slotCount }, (_, idx) => firstSlot + idx);
  const hours = [1, 2, 3, 4, 6, 12, 24, 48, 120].find((step) => slotCount / step <= most) ?? 240;
  const days = Math.ceil(slotCount / most);
  const hourOf = (slot: number) => Number(timeOf(slot).slice(0, 2));
  const ticks = slotMs === DAY
    ? slots.filter((_, idx) => idx % days === 0).map((slot) => ({ x: xFor(slot), label: dayOf(slot) }))
    : slots.filter((slot, idx) => hourOf(slot) % Math.min(hours, 24) === 0 && (hours <= 24 || Math.floor(idx / 24) % (hours / 24) === 0))
        .map((slot) => ({ x: xFor(slot), label: hourOf(slot) === 0 ? dayOf(slot) : timeOf(slot) }));

  return {
    plots,
    ticks,
    slotWidth,
    right,
    bottom: plots[plots.length - 1].bottom,
    xFor,
    nameOf,
    slotAt: (x: number) => Math.min(lastSlot, Math.max(firstSlot, firstSlot + Math.round((x - PAD.left - edge) / slotWidth))),
  };
}

/** A value at the line that follows the pointer, kept inside the chart. */
function Tag({ x, y, width, within, text }: { x: number; y: number; width: number; within: number; text: string }) {
  const left = Math.min(within - width, Math.max(0, x - width / 2));
  return (
    <g>
      <rect x={left} y={y - 12} width={width} height={24} rx="4" fill="#111827" />
      <text x={left + width / 2} y={y + 5} textAnchor="middle" fontSize="14" fontWeight="700" fill="#fff">{text}</text>
    </g>
  );
}

/** Soil moisture, air temperature and rain of a report, one above the other on the same time axis. */
export function ReportTrendChart({ report }: { report: Report }) {
  const frame = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(860);
  const [pointed, setPointed] = useState<{ report: Report; slot: number } | null>(null);

  // Drawn at its real width, so that the letters keep their size on a phone.
  useEffect(() => {
    if (!frame.current) return;
    const observer = new ResizeObserver(([entry]) => setWidth(Math.max(260, Math.round(entry.contentRect.width))));
    observer.observe(frame.current);
    return () => observer.disconnect();
  }, []);

  const layout = useMemo(() => layoutOf(report, width), [report, width]);
  const slot = pointed?.report === report ? pointed.slot : null;

  if (!layout) return <p className="report-trend__empty">ไม่มีข้อมูลในช่วงเวลาที่เลือก</p>;

  const { plots, ticks, slotWidth, right, bottom, xFor, nameOf, slotAt } = layout;
  const height = bottom + PAD.bottom;
  const x = slot === null ? 0 : xFor(slot);
  const point = (event: React.PointerEvent<SVGSVGElement>) =>
    setPointed({ report, slot: slotAt(event.clientX - event.currentTarget.getBoundingClientRect().left) });
  const perSlot = report.bucket_interval === "1h" ? "ชั่วโมง" : "วัน";

  return (
    <div ref={frame} className="report-trend">
      <svg
        width={width}
        height={height}
        role="img"
        aria-label={`กราฟ${plots.map((plot) => plot.label).join(" ")} ราย${perSlot}`}
        onPointerMove={point}
        onPointerDown={point}
        // A finger that is lifted leaves the values on the screen.
        onPointerLeave={(event) => event.pointerType === "mouse" && setPointed(null)}
      >
        {plots.map((plot) => {
          const barWidth = Math.max(1.5, Math.min(14, slotWidth * 0.7));
          return (
            <g key={plot.key}>
              <text x={PAD.left} y={plot.top - 12} fontSize="14" fontWeight="700" fill="#22312a">
                <tspan fill={plot.color}>●</tspan> {plot.label} ({plot.unit}{plot.bars && ` ต่อ${perSlot}`})
              </text>
              {plot.gaps.map((gap) => (
                <g key={gap.x}>
                  <rect x={gap.x} y={plot.top} width={gap.width} height={plot.height} fill="#f0f4f2" />
                  {gap.width >= 72 && !plot.bars && (
                    <text x={gap.x + gap.width / 2} y={plot.top + 18} textAnchor="middle" fontSize="12" fill="#405149">ไม่มีข้อมูล</text>
                  )}
                </g>
              ))}
              {plot.scale.map(({ value, y }) => (
                <g key={value}>
                  <line x1={PAD.left} y1={y} x2={right} y2={y} stroke={y === plot.bottom ? "#c4d0ca" : "#e5ece8"} />
                  <text x={PAD.left - 8} y={y + 4} textAnchor="end" fontSize="12" fill="#405149">{value}</text>
                </g>
              ))}
              {plot.bars ? plot.points.map((p) => p.value > 0 && (
                <rect key={p.slot} x={p.x - barWidth / 2} y={p.y} width={barWidth} height={plot.bottom - p.y} fill={plot.color} fillOpacity={slot === null || slot === p.slot ? 1 : 0.55} />
              )) : (
                <>
                  <path d={plot.bridges} fill="none" stroke={plot.color} strokeWidth="1.5" strokeDasharray="5 5" strokeOpacity="0.75" />
                  <path d={plot.line} fill="none" stroke={plot.color} strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" />
                  {plot.dots.map((p) => <circle key={p.slot} cx={p.x} cy={p.y} r="3.5" fill="#fff" stroke={plot.color} strokeWidth="2" />)}
                </>
              )}
            </g>
          );
        })}
        {ticks.map((tick) => (
          <text key={tick.x} x={tick.x} y={height - 8} textAnchor="middle" fontSize="12" fill="#405149">{tick.label}</text>
        ))}
        {slot !== null && (
          <g className="report-trend__values" pointerEvents="none">
            <line x1={x} y1={PAD.top} x2={x} y2={bottom} stroke="#405149" strokeDasharray="3 3" />
            <Tag x={x} y={bottom + 18} width={report.bucket_interval === "1h" ? 156 : 64} within={width} text={nameOf(slot)} />
            {plots.map((plot) => {
              const p = plot.points.find((item) => item.slot === slot);
              if (!p) return <Tag key={plot.key} x={x} y={(plot.top + plot.bottom) / 2} width={84} within={width} text="ไม่มีข้อมูล" />;
              return (
                <g key={plot.key}>
                  {!plot.bars && <circle cx={p.x} cy={p.y} r="6" fill={plot.color} stroke="#fff" strokeWidth="2" />}
                  {/* Above the point, or below it where the name of the plot would be covered */}
                  <Tag x={x} y={p.y - plot.top > 26 ? p.y - 22 : p.y + 22} width={80} within={width} text={`${p.value.toFixed(1)} ${plot.unit}`} />
                </g>
              );
            })}
          </g>
        )}
      </svg>
      {plots.some((plot) => plot.gaps.length > 0) && (
        <p>แถบสีเทาคือช่วงที่ไม่มีข้อมูล{plots.some((plot) => !plot.bars && plot.bridges) && " เส้นประลากเชื่อมให้ดูต่อเนื่อง ไม่ใช่ค่าที่วัดได้"}</p>
      )}
    </div>
  );
}
