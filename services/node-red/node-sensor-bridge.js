// The function node of durisense-node-sensor.json. Change it here, then run: node services/node-red/build.mjs
//
// For a node that sends air and soil together, about every ten minutes, with its own Thai clock:
// { time: "29/12/2026 18:51:15", env: { Air_temp, Air_humi, lux, ... }, npk: { Soil_temp, Soil_humi, ec, ph, n, p, k } }
const MESSAGES_PER_TIME = 2;
const OLDEST_MS = 7 * 24 * 60 * 60 * 1000;
const FAST_CLOCK_MS = 5 * 60 * 1000;

function collect(msg, now) {
    const sensor = String(env.get("DURISENSE_SOIL_SENSOR") || "").trim();
    if (!/^[A-Za-z0-9._-]+$/.test(sensor)) return { fresh: [], problem: "ยังไม่ได้ใส่ DURISENSE_SOIL_SENSOR ให้ถูกต้อง" };

    const data = msg.payload;
    if (!msg.durisense_id && data && typeof data === "object") {
        const at = thaiTime(data.time);
        // A broker hands out its stored message at every new connection, and that can be months old.
        // The time is part of the measurement: a value with a wrong time would pass for a current one.
        let problem = "";
        if (at === null || at > now + FAST_CLOCK_MS) problem = `ไม่ได้ส่ง เวลาจากเซนเซอร์ไม่ถูกต้อง: ${data.time}`;
        else if (at < now - OLDEST_MS) problem = `ข้ามค่าเก่าของ ${data.time}`;
        context.set("problem", problem);
        if (!problem && at !== context.get("lastAt")) {
            context.set("lastAt", at);
            context.set("lastTime", data.time);
            return { fresh: messages(data, sensor, at), note: `ค่าล่าสุดวัดเมื่อ ${data.time}` };
        }
    }
    const last = context.get("lastTime");
    return { fresh: [], problem: context.get("problem"), note: last ? `ค่าล่าสุดวัดเมื่อ ${last}` : "รอค่าจากเซนเซอร์" };
}

function messages(data, sensor, at) {
    const observed_at = new Date(at).toISOString();
    // Made from the time of the measurement, so that DuriSense recognises the same one if it comes again.
    // The place is in it as well: two farms can use the same sensor code and measure in the same second.
    const id = (kind) => `node-${fingerprint(`${prefix}/${sensor}`)}-${at}-${kind}`;
    const { env: air = {}, npk: soil = {} } = data;
    const fresh = [];

    const weather = {
        ...reading(air, "Air_temp", "air_temperature", "degC"),
        ...reading(air, "Air_humi", "air_relative_humidity", "%RH"),
        ...reading(air, "wind_speed_avg5m", "wind_speed_avg_5m", "m/s"),
        ...reading(air, "wind_dir_deg", "wind_direction_deg", "degree"),
        ...reading(air, "lux", "illuminance", "lux"),
    };
    if (Object.keys(weather).length) fresh.push({ path: "weather", message: { message_id: id("air"), observed_at, readings: weather } });

    const chemistry = {
        ...reading(soil, "ec", "soil_ec", "uS/cm"),
        ...reading(soil, "ph", "soil_ph", "pH"),
        ...reading(soil, "n", "soil_n", "mg/kg"),
        ...reading(soil, "p", "soil_p", "mg/kg"),
        ...reading(soil, "k", "soil_k", "mg/kg"),
    };
    const ground = {
        ...reading(soil, "Soil_temp", "soil_temperature", "degC"),
        ...reading(soil, "Soil_humi", "soil_moisture", "%"),
        ...chemistry,
    };
    const items = Object.values(ground);
    if (items.length && items.every((item) => item.value === 0)) {
        // The node sends zeros when the probe does not answer.
        for (const item of items) Object.assign(item, { value: null, quality: "error" });
    } else if (chemistry.soil_ec?.value === 0) {
        // Moist soil always conducts a little, so the values that come with it are doubtful as well.
        for (const item of Object.values(chemistry)) item.quality = "suspect";
    }
    if (items.length) {
        fresh.push({ path: `soil/${sensor}`, message: { message_id: id("soil"), sensor_id: sensor, sensor_type: "SOIL_7_IN_1", observed_at, readings: ground } });
    }
    return fresh;
}

// A value that the node did not send is left out.
function reading(from, name, key, unit) {
    const value = from[name];
    return typeof value === "number" && Number.isFinite(value) ? { [key]: { value, unit, quality: "valid" } } : {};
}

// A short text for a long one (cyrb53). Function nodes have no crypto module by default.
function fingerprint(text) {
    let a = 0xdeadbeef;
    let b = 0x41c6ce57;
    for (const letter of text) {
        const code = letter.codePointAt(0);
        a = Math.imul(a ^ code, 2654435761);
        b = Math.imul(b ^ code, 1597334677);
    }
    a = Math.imul(a ^ (a >>> 16), 2246822507) ^ Math.imul(b ^ (b >>> 13), 3266489909);
    b = Math.imul(b ^ (b >>> 16), 2246822507) ^ Math.imul(a ^ (a >>> 13), 3266489909);
    return (4294967296 * (2097151 & b) + (a >>> 0)).toString(36);
}

function thaiTime(text) {
    const parts = /^(\d{1,2})\/(\d{1,2})\/(\d{4}) (\d{1,2}):(\d{2}):(\d{2})$/.exec(String(text).trim());
    if (!parts) return null;
    const [day, month, year, hour, minute, second] = parts.slice(1).map(Number);
    return Date.UTC(year, month - 1, day, hour - 7, minute, second);
}
