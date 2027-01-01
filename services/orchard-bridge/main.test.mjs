// cd services/orchard-bridge && npm ci && node --test
import assert from "node:assert/strict";
import { existsSync, mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";
import { bridgeFor } from "../node-red/test-bridge.mjs";
import { createBridge, parse } from "./main.mjs";

const settings = { DURISENSE_TOPIC: "durian/tenant/farm/plot/WS-004", DURISENSE_SOIL_SENSOR: "SOIL-005" };
const newFile = () => join(mkdtempSync(join(tmpdir(), "bridge-")), "waiting.json");
const waiting = (file) => JSON.parse(readFileSync(file, "utf8")).waiting;

/** What the sensors send, so many minutes ago, with their own Thai clock. */
function measurement(minutesAgo) {
  const [date, time] = new Date(Date.now() - minutesAgo * 60_000 + 7 * 3600_000).toISOString().slice(0, 19).split("T");
  return {
    payload: {
      node: "node_01", time: `${date.split("-").reverse().join("/")} ${time}`,
      env: { Air_temp: 24.09, Air_humi: 77.97, lux: 0, wind_dir_th: "ตะวันออก" },
      npk: { Soil_temp: 27.7, Soil_humi: 53.7, ec: 1065, ph: 6.5, n: 183, p: 90, k: 66 },
    },
  };
}

/** A bridge whose messages arrive in `sent`, and are confirmed while `online`. */
function start(file, online = true) {
  const state = { sent: [], online };
  const publish = (message, done) => {
    if (!state.online) return;
    state.sent.push({ topic: message.topic, qos: message.qos, ...JSON.parse(message.payload) });
    done();
  };
  return Object.assign(state, createBridge({ settings, file, publish, report: (text) => { state.text = text; } }));
}

test("it sends exactly what the flow in Node-RED sends, so both may run at the same time", () => {
  const flow = bridgeFor("durisense-node-sensor.json", settings);
  flow.time = Date.now();
  const message = measurement(1);
  const expected = [];
  for (let out = flow.receive(message); out; out = flow.receive({ durisense_id: out.durisense_id })) {
    expected.push({ topic: out.topic, qos: out.qos, ...JSON.parse(out.payload) });
  }
  const bridge = start(newFile());
  bridge.receive(message);
  assert.equal(expected.length, 2);
  assert.deepEqual(bridge.sent, expected);
  assert.match(bridge.text, /ส่งครบแล้ว/);
});

test("values that wait survive a restart and go out in order, once", () => {
  const file = newFile();
  const before = start(file, false);
  const measurements = [30, 20, 10].map(measurement);
  for (const message of measurements) before.receive(message);
  assert.equal(before.sent.length, 0);
  assert.equal(waiting(file).length, 6);

  const after = start(file);
  after.connected();
  assert.deepEqual(after.sent.map(({ topic }) => topic.split("/")[5]), ["weather", "soil", "weather", "soil", "weather", "soil"]);
  const times = after.sent.map(({ observed_at }) => observed_at);
  assert.deepEqual(times, [...times].sort());
  assert.equal(new Set(after.sent.map(({ message_id }) => message_id)).size, 6);
  assert.deepEqual(waiting(file), []);

  // The broker hands out its stored message at every new connection.
  const again = start(file);
  again.connected();
  again.receive(measurements[2]);
  assert.deepEqual(again.sent, []);
});

test("a new connection does not have to wait for the next try", () => {
  const bridge = start(newFile(), false);
  bridge.receive(measurement(1));
  bridge.online = true;
  bridge.receive({}); // the last try was only just now
  assert.equal(bridge.sent.length, 0);
  bridge.connected();
  assert.equal(bridge.sent.length, 2);
});

test("a waiting list that cannot be read is put aside", () => {
  const file = newFile();
  writeFileSync(file, '{"waiting": [');
  const bridge = start(file);
  bridge.receive(measurement(1));
  assert.equal(bridge.sent.length, 2);
  assert.ok(existsSync(`${file}.unreadable`));
});

test("only an object is a measurement", () => {
  assert.deepEqual(parse(Buffer.from('{"time": "x"}')), { time: "x" });
  for (const text of ["", "hello", "12", "null", '"text"', '{"time": ']) assert.equal(parse(Buffer.from(text)), null);
});
