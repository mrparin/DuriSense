// node --test services/node-red/weather-bridge.test.mjs
import assert from "node:assert/strict";
import { test } from "node:test";
import { bridgeFor } from "./test-bridge.mjs";

const TOPIC = "durian/tenant/farm/plot/WS-004";
const MINUTE = 60_000;

function bridge(topic = TOPIC) {
  const state = bridgeFor("durisense-weather.json", { DURISENSE_TOPIC: topic });
  state.sample = (values) => state.receive({ payload: { temperature_C: 30, humidity: 70, ...values } });
  return state;
}

test("ten minutes of samples become one message", () => {
  const station = bridge();
  assert.equal(station.sample({ rain_total_mm: 205.2, wind_avg_km_h: 36, wind_max_km_h: 54, wind_dir_deg: 200, light_lux: 1000, uvi: 2 }), null);
  station.time += 8 * MINUTE;
  station.sample({ temperature_C: 31, rain_total_mm: 205.4, wind_avg_km_h: 3.6, wind_max_km_h: 7.2, wind_dir_deg: 350, light_lux: 2000, uvi: 3 });
  station.time += MINUTE;
  station.sample({ temperature_C: 32, humidity: 76, rain_total_mm: 205.8, wind_avg_km_h: 7.2, wind_max_km_h: 9, wind_dir_deg: 10, light_lux: 3000, uvi: 4 });
  const out = station.tick(1);
  assert.equal(out.topic, `${TOPIC}/weather`);
  assert.equal(out.qos, 1);
  const message = JSON.parse(out.payload);
  assert.deepEqual([message.schema_version, message.station_id, message.plot_id], ["2.0", "WS-004", "plot"]);
  assert.equal(message.observed_at, "2026-06-10T05:09:00.000Z");
  assert.ok(message.message_id.length >= 8 && message.message_id.length <= 64);
  const values = Object.fromEntries(Object.entries(message.readings).map(([key, item]) => [key, item.value]));
  assert.deepEqual(values, {
    air_temperature: 31, air_relative_humidity: 72, illuminance: 2000, uv_index: 3,
    wind_speed_avg_5m: 1.5, // 3.6 and 7.2 km/h in the last five minutes
    wind_gust: 15, wind_direction_deg: 0, rain_accumulation: 205.8,
  });
});

test("a value that the station did not send is left out, and silence is not a message", () => {
  const station = bridge();
  station.sample({ humidity: null, rain_total_mm: "205.8" });
  const { readings } = JSON.parse(station.tick(10).payload);
  assert.deepEqual(Object.keys(readings), ["air_temperature"]);
  station.receive({ durisense_id: "rpi-0000000000000001" });
  assert.equal(station.tick(10), null);
  assert.equal(station.tick(10), null);
});

test("messages wait for a connection and go out in order", () => {
  const station = bridge();
  const sent = [];
  for (let n = 0; n < 3; n += 1) {
    station.sample({ rain_total_mm: 100 + n });
    const out = station.tick(10);
    if (out) sent.push(out);
  }
  // Nothing was confirmed, so the oldest is sent again and again, always as the same message.
  assert.deepEqual(new Set(sent.map((out) => out.durisense_id)), new Set(["rpi-0000000000000001"]));
  assert.match(station.status.text, /รอส่ง 3/);
  assert.equal(station.tick(0.25), null); // not before a minute has passed
  const order = [];
  let out = station.tick(1);
  while (out) {
    order.push(JSON.parse(out.payload).readings.rain_accumulation.value);
    out = station.receive({ durisense_id: out.durisense_id });
  }
  assert.deepEqual(order, [100, 101, 102]);
  assert.equal(station.receive({ durisense_id: "rpi-0000000000000001" }), null); // a late second confirmation
});

test("the list of waiting messages holds one week", () => {
  const station = bridge();
  for (let n = 0; n < 1010; n += 1) { station.sample({ rain_total_mm: n }); station.tick(10); }
  assert.match(station.status.text, /รอส่ง 1010 /);
  for (let n = 0; n < 1010; n += 1) { station.sample({ battery_ok: 1 }); station.tick(10); }
  assert.match(station.status.text, /รอส่ง 2016 /); // one week of weather and battery
});

test("the battery goes out after the weather, with the last value that the station sent", () => {
  const station = bridge();
  station.sample({ battery_ok: 1 });
  station.time += MINUTE;
  station.sample({ battery_ok: 0 });
  station.time += MINUTE;
  station.sample({});
  const weather = station.tick(8);
  assert.equal(weather.topic, `${TOPIC}/weather`);
  assert.equal("battery_ok" in JSON.parse(weather.payload), false);
  const battery = station.receive({ durisense_id: weather.durisense_id });
  assert.equal(battery.topic, `${TOPIC}/status`);
  const { message_id, ...message } = JSON.parse(battery.payload);
  assert.deepEqual(message, {
    schema_version: "2.0", station_id: "WS-004", plot_id: "plot", observed_at: "2026-06-10T05:01:00.000Z", battery_ok: false,
  });
  assert.notEqual(message_id, weather.durisense_id);
  assert.equal(station.receive({ durisense_id: battery.durisense_id }), null);
});

test("a missing or incomplete topic sends nothing", () => {
  for (const topic of ["", "farm/farm01/weather/data", "durian/tenant/farm/+/WS-004", `${TOPIC}/weather`]) {
    const station = bridge(topic);
    station.sample({ rain_total_mm: 1 });
    assert.equal(station.tick(10), null);
    assert.equal(station.status.fill, "red");
  }
  assert.ok(bridge(`${TOPIC}/ `).sample({}) === null && bridge(`${TOPIC}/`).tick() === null);
});
