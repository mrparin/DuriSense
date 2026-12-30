// The function node of durisense-weather.json. Change it here, then run: node services/node-red/build.mjs
//
// Collects what the station sends about every 30 seconds and hands one message to DuriSense every ten minutes.
const EVERY_MS = 10 * 60 * 1000;
const WIND_MS = 5 * 60 * 1000;
const MESSAGES_PER_TIME = 2;

function collect(msg, now) {
    const samples = context.get("samples") || [];
    const current = Math.floor(now / EVERY_MS);
    const fresh = [];
    if (current !== (context.get("period") ?? current)) {
        const message = summarize(samples);
        if (message) fresh.push({ path: "weather", message });
        const battery = batteryReport(samples);
        if (battery) fresh.push({ path: "status", message: battery });
        samples.length = 0;
    }
    if (!msg.durisense_id && msg.payload && typeof msg.payload === "object") samples.push({ at: now, ...msg.payload });
    context.set("samples", samples);
    context.set("period", current);
    return { fresh, note: `เก็บค่ารอบใหม่ ${samples.length} ครั้ง` };
}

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
    return { message_id: `rpi-${RED.util.generateId()}`, observed_at: new Date(last.at).toISOString(), readings };
}

// This station does not know a percentage, only whether its battery is good (1) or low (0).
function batteryReport(all) {
    const last = all.filter(({ battery_ok }) => [0, 1, true, false].includes(battery_ok)).pop();
    if (!last) return null;
    return { message_id: `rpi-${RED.util.generateId()}`, observed_at: new Date(last.at).toISOString(), battery_ok: Boolean(last.battery_ok) };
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
