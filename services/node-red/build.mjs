// Puts the code of the function nodes into the flows that are imported into Node-RED: node services/node-red/build.mjs
import { readFileSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

const here = (name) => fileURLToPath(new URL(name, import.meta.url));
const read = (name) => readFileSync(here(name), "utf8").replaceAll("\r\n", "\n");

export const FLOWS = {
  "durisense-weather.json": {
    code: "weather-bridge.js", ids: "d5e00000000000", tab: "ส่งอากาศเข้า DuriSense", env: ["DURISENSE_TOPIC"],
    source: "ค่าจากสถานี", topic: "farm/farm01/weather/data", collects: "รวมทุก 10 นาทีและจัดคิวส่ง",
  },
  "durisense-node-sensor.json": {
    code: "node-sensor-bridge.js", ids: "d5e00000000001", tab: "ส่งอากาศและดินเข้า DuriSense",
    env: ["DURISENSE_TOPIC", "DURISENSE_SOIL_SENSOR"],
    source: "ค่าจากเซนเซอร์ในสวน", topic: "farm/node_sensor", collects: "แปลงค่าและจัดคิวส่ง",
  },
};

export function buildFlow(file) {
  const { code, ids, tab, env, source, topic, collects } = FLOWS[file];
  const id = (end) => ids + end;
  const broker = (end, name, host, port, tls) => ({
    id: id(end), type: "mqtt-broker", name, broker: host, port, tls: tls ? id(tls) : "", clientid: "", autoConnect: true, usetls: Boolean(tls),
    protocolVersion: "4", keepalive: "60", cleansession: true, autoUnsubscribe: true, birthTopic: "", birthQos: "0",
    birthRetain: "false", birthPayload: "", birthMsg: {}, closeTopic: "", closeQos: "0", closeRetain: "false",
    closePayload: "", closeMsg: {}, willTopic: "", willQos: "0", willRetain: "false", willPayload: "", willMsg: {},
    userProps: "", sessionExpiry: "",
  });
  return [
    {
      id: id("01"), type: "tab", label: tab, disabled: false,
      info: "วิธีตั้งค่าอยู่ใน services/node-red/README.md ของโปรเจกต์ DuriSense",
      env: env.map((name) => ({ name, value: "", type: "str" })),
    },
    {
      id: id("02"), type: "mqtt in", z: id("01"), name: source, topic, qos: "0",
      datatype: "auto-detect", broker: id("a1"), nl: false, rap: true, rh: 0, inputs: 0, x: 130, y: 120,
      wires: [[id("04")]],
    },
    {
      id: id("03"), type: "inject", z: id("01"), name: "ทุก 15 วินาที", props: [{ p: "payload" }], repeat: "15",
      crontab: "", once: true, onceDelay: 5, topic: "", payload: "", payloadType: "date", x: 140, y: 180,
      wires: [[id("04")]],
    },
    {
      id: id("04"), type: "function", z: id("01"), name: collects, func: read(code) + read("queue.js"), outputs: 1, timeout: 0,
      noerr: 0, initialize: "", finalize: "", libs: [], x: 390, y: 120, wires: [[id("05")]],
    },
    {
      id: id("05"), type: "mqtt out", z: id("01"), name: "ส่งเข้า DuriSense", topic: "", qos: "1", retain: "false",
      respTopic: "", contentType: "", userProps: "", correl: "", expiry: "", broker: id("a2"), x: 650, y: 120,
      wires: [],
    },
    {
      id: id("06"), type: "complete", z: id("01"), name: "ส่งถึง DuriSense แล้ว", scope: [id("05")],
      uncaught: false, x: 160, y: 240, wires: [[id("04")]],
    },
    broker("a1", "MQTT ของสถานี", "localhost", "1883"),
    broker("a2", "DuriSense", "", "8883", "a3"),
    {
      id: id("a3"), type: "tls-config", name: "ใบรับรอง DuriSense", cert: "", key: "", ca: "", certname: "",
      keyname: "", caname: "", servername: "", verifyservercert: true, alpnprotocol: "",
    },
  ];
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  for (const file of Object.keys(FLOWS)) writeFileSync(here(file), `${JSON.stringify(buildFlow(file), null, 2)}\n`);
}
