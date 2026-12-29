// The function node of durisense-weather.json. Change it here, then run: node services/node-red/build.mjs
//
// Collects what the station sends about every 30 seconds and hands one message to DuriSense every ten minutes.
// A message stays in the waiting list until the "ส่งถึง DuriSense แล้ว" node confirms it, so an interrupted
// connection loses nothing. DuriSense ignores a message that arrives twice.
const EVERY_MS = 10 * 60 * 1000;
const WIND_MS = 5 * 60 * 1000;
const RETRY_MS = 60 * 1000;
const LONGEST_LIST = 7 * 24 * 6; // one week

const prefix = String(env.get("DURISENSE_TOPIC") || "").trim().replace(/\/+$/, "");
const place = prefix.split("/");
if (place.length !== 5 || place[0] !== "durian" || place.some((part) => !part || /[+#\s]/.test(part))) {
    node.status({ fill: "red", shape: "ring", text: "ยังไม่ได้ใส่ DURISENSE_TOPIC ให้ถูกต้อง" });
    return null;
}

const now = Date.now();
const samples = context.get("samples") || [];
const waiting = context.get("waiting") || [];
let sentAt = context.get("sentAt") || 0;
let period = context.get("period");
if (period === undefined) period = Math.floor(now / EVERY_MS);

if (Math.floor(now / EVERY_MS) !== period) {
    const message = summarize(samples);
    if (message) waiting.push(message);
    while (waiting.length > LONGEST_LIST) waiting.shift();
    samples.length = 0;
    period = Math.floor(now / EVERY_MS);
}

if (msg.durisense_id) {
    // DuriSense has received this one.
    const index = waiting.findIndex((message) => message.message_id === msg.durisense_id);
    if (index >= 0) {
        waiting.splice(index, 1);
        sentAt = 0;
    }
} else if (msg.payload && typeof msg.payload === "object") {
    samples.push({ at: now, ...msg.payload });
}

// One at a time, the oldest first.
const next = waiting[0];
let out = null;
if (next && now - sentAt >= RETRY_MS) {
    sentAt = now;
    out = { topic: `${prefix}/weather`, payload: JSON.stringify(next), qos: 1, retain: false, durisense_id: next.message_id };
}

context.set("samples", samples);
context.set("waiting", waiting);
context.set("sentAt", sentAt);
context.set("period", period);
node.status(waiting.length
    ? { fill: "yellow", shape: "dot", text: `รอส่ง ${waiting.length} ข้อความ` }
    : { fill: "green", shape: "dot", text: `ส่งครบแล้ว เก็บค่ารอบใหม่ ${samples.length} ครั้ง` });
return out;

function summarize(all) {
    if (all.length === 0) return null;
    const last = all[all.length - 1];
    const windy = all.filter((sample) => sample.at > last.at - WIND_MS);
    const values = (list, key) => list.map((sample) => sample[key]).filter((value) => typeof value === "number" && Number.isFinite(value));
    const mean = (list) => (list.length ? list.reduce((sum, value) => sum + value, 0) / list.length : null);
    const readings = {};
    const add = (key, value, unit, digits) => {
        // A value that the station did not send is left out. A zero would mean that it was measured.
        if (value !== null && value !== undefined) readings[key] = { value: Number(value.toFixed(digits)), unit, quality: "valid" };
    };

    add("air_temperature", mean(values(all, "temperature_C")), "degC", 1);
    add("air_relative_humidity", mean(values(all, "humidity")), "%RH", 1);
    add("illuminance", mean(values(all, "light_lux")), "lux", 0);
    add("uv_index", mean(values(all, "uvi")), "index", 1);
    const wind = mean(values(windy, "wind_avg_km_h"));
    add("wind_speed_avg_5m", wind === null ? null : wind / 3.6, "m/s", 2);
    const gusts = values(all, "wind_max_km_h");
    add("wind_gust", gusts.length ? Math.max(...gusts) / 3.6 : null, "m/s", 2);
    add("wind_direction_deg", meanDirection(values(windy, "wind_dir_deg")), "degree", 0);
    // The running total since the gauge was new. DuriSense works out the rain of each hour and day from it.
    add("rain_accumulation", values(all, "rain_total_mm").pop(), "mm", 2);
    if (Object.keys(readings).length === 0) return null;

    return {
        schema_version: "2.0",
        message_id: `rpi-${RED.util.generateId()}`,
        station_id: place[4],
        plot_id: place[3],
        observed_at: new Date(last.at).toISOString(),
        readings,
    };
}

// The average of 350 and 10 degrees is 0, not 180.
function meanDirection(degrees) {
    if (degrees.length === 0) return null;
    const total = (part) => degrees.reduce((sum, degree) => sum + part((degree * Math.PI) / 180), 0);
    const x = total(Math.cos);
    const y = total(Math.sin);
    if (Math.hypot(x, y) < 1e-6 * degrees.length) return null; // from all sides alike
    return Math.round((Math.atan2(y, x) * 180) / Math.PI + 360) % 360;
}
