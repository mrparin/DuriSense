// node --test services/node-red/node-sensor-bridge.test.mjs
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { buildFlow, FLOWS } from "./build.mjs";
import { bridgeFor } from "./test-bridge.mjs";

const TOPIC = "durian/tenant/farm/plot/WS-004";
const AIR = { wind_speed_avg5m: 0.5, wind_dir_deg: 101.7, wind_dir_th: "ตะวันออก", lux: 0, Air_temp: 24.09, Air_humi: 77.97 };
const SOIL = { Soil_temp: 27.7, Soil_humi: 53.7, ec: 1065, ph: 6.5, n: 183, p: 90, k: 66 };
const TIME = "10/06/2026 11:55:15"; // five minutes before the clock of the test, in Thailand

function bridge(settings = {}) {
  const state = bridgeFor("durisense-node-sensor.json", { DURISENSE_TOPIC: TOPIC, DURISENSE_SOIL_SENSOR: "SOIL-005", ...settings });
  state.node = (more = {}, msg = {}) => state.receive({ payload: { node: "node_01", time: TIME, env: AIR, npk: SOIL, ...more }, ...msg });
  // Everything that goes out, each message confirmed.
  state.all = (out) => {
    const sent = [];
    while (out) { sent.push({ topic: out.topic, ...JSON.parse(out.payload) }); out = state.receive({ durisense_id: out.durisense_id }); }
    return sent;
  };
  return state;
}
const values = (message) => Object.fromEntries(Object.entries(message.readings).map(([key, item]) => [key, item.value]));
const qualities = (message) => Object.fromEntries(Object.entries(message.readings).map(([key, item]) => [key, item.quality]));

test("the flows to import hold the current code and no account", () => {
  const ids = [];
  for (const file of Object.keys(FLOWS)) {
    const flow = JSON.parse(readFileSync(new URL(file, import.meta.url), "utf8"));
    assert.deepEqual(flow, buildFlow(file));
    assert.ok(flow.every((node) => !("credentials" in node)));
    ids.push(...flow.map((node) => node.id));
  }
  assert.equal(new Set(ids).size, ids.length); // both can be imported into the same Node-RED
});

test("one message of the node becomes one for the air and one for the soil", () => {
  const node = bridge();
  const [air, soil, ...rest] = node.all(node.node());
  assert.equal(rest.length, 0);
  assert.equal(air.topic, `${TOPIC}/weather`);
  assert.equal(soil.topic, `${TOPIC}/soil/SOIL-005`);
  for (const message of [air, soil]) {
    assert.deepEqual([message.schema_version, message.station_id, message.plot_id], ["2.0", "WS-004", "plot"]);
    assert.equal(message.observed_at, "2026-06-10T04:55:15.000Z"); // the time of the measurement, not of the arrival
    assert.ok(message.message_id.length >= 8 && message.message_id.length <= 64);
  }
  assert.deepEqual([soil.sensor_id, soil.sensor_type], ["SOIL-005", "SOIL_7_IN_1"]);
  assert.deepEqual(values(air), { air_temperature: 24.09, air_relative_humidity: 77.97, wind_speed_avg_5m: 0.5, wind_direction_deg: 101.7, illuminance: 0 });
  assert.deepEqual(values(soil), { soil_temperature: 27.7, soil_moisture: 53.7, soil_ec: 1065, soil_ph: 6.5, soil_n: 183, soil_p: 90, soil_k: 66 });
  assert.match(node.status.text, /ส่งครบแล้ว/);
});

test("the same measurement always has the same message id", () => {
  const ids = [bridge(), bridge()].map((node) => node.all(node.node()).map((message) => message.message_id));
  assert.deepEqual(ids[0], ids[1]);
  assert.notEqual(ids[0][0], ids[0][1]);
  for (const other of [{ DURISENSE_TOPIC: TOPIC.replace("farm", "farm2") }, { DURISENSE_SOIL_SENSOR: "SOIL-006" }, { DURISENSE_SOIL_SENSOR: "S".repeat(100) }]) {
    const elsewhere = bridge(other);
    const more = elsewhere.all(elsewhere.node()).map((message) => message.message_id);
    assert.equal(new Set([...ids[0], ...more]).size, 4);
    assert.ok(more.every((id) => id.length <= 64));
  }
  const node = bridge();
  node.all(node.node());
  assert.equal(node.node(), null); // the broker delivered it twice
  assert.equal(node.all(node.node({ time: "10/06/2026 11:58:15" })).length, 2);
});

test("old, stored and undated messages are not taken for current values", () => {
  const node = bridge();
  assert.equal(node.tick(), null);
  assert.match(node.status.text, /รอค่าจากเซนเซอร์/);
  for (const time of ["26/05/2026 03:44:28", "10/06/2026 12:30:00", "01/01/1970 07:00:00", "", undefined]) {
    assert.equal(node.node({ time }), null, String(time));
    assert.equal(node.status.fill, "red");
  }
  node.node({ time: "26/05/2026 03:44:28" });
  assert.match(node.status.text, /ข้ามค่าเก่า/);
  assert.equal(node.all(node.node({}, { retain: true })).length, 2); // MQTT 5 can mark a live message like a stored one
  assert.equal(node.status.fill, "green");
});

test("a probe that does not answer is an error and not a zero", () => {
  const node = bridge();
  const nothing = Object.fromEntries(Object.keys(SOIL).map((key) => [key, 0]));
  const [, silent] = node.all(node.node({ npk: nothing }));
  assert.deepEqual(new Set(Object.values(values(silent))), new Set([null]));
  assert.deepEqual(new Set(Object.values(qualities(silent))), new Set(["error"]));

  const [, doubtful] = node.all(node.node({ time: "10/06/2026 11:58:15", npk: { ...SOIL, ec: 0, n: 0 } }));
  assert.deepEqual(qualities(doubtful), {
    soil_temperature: "valid", soil_moisture: "valid", soil_ec: "suspect", soil_ph: "suspect", soil_n: "suspect", soil_p: "suspect", soil_k: "suspect",
  });
});

test("a missing part or value is left out", () => {
  const node = bridge();
  const sent = node.all(node.node({ npk: undefined, env: { Air_temp: 24, Air_humi: "77" } }));
  assert.deepEqual(sent.map(values), [{ air_temperature: 24 }]);
});

test("both messages wait for a connection and go out in order", () => {
  const node = bridge();
  const first = node.node();
  node.node({ time: "10/06/2026 11:58:15" });
  assert.match(node.status.text, /รอส่ง 4/);
  const again = node.tick(2);
  assert.equal(again.durisense_id, first.durisense_id);
  const sent = node.all(again);
  assert.deepEqual(sent.map((message) => message.observed_at.slice(14, 19)), ["55:15", "55:15", "58:15", "58:15"]);
});

test("nothing is sent before both settings are right", () => {
  for (const settings of [{ DURISENSE_TOPIC: "" }, { DURISENSE_SOIL_SENSOR: "" }, { DURISENSE_SOIL_SENSOR: "a/b" }]) {
    const node = bridge(settings);
    assert.equal(node.node(), null);
    assert.equal(node.status.fill, "red");
  }
});
