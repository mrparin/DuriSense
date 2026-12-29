// Puts weather-bridge.js into the flow that is imported into Node-RED: node services/node-red/build.mjs
import { readFileSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

const here = (name) => fileURLToPath(new URL(name, import.meta.url));
export const FLOW_FILE = here("durisense-weather.json");
const TAB = "d5e0000000000001";

export function buildFlow() {
  const func = readFileSync(here("weather-bridge.js"), "utf8").replaceAll("\r\n", "\n");
  const broker = (id, name, host, port, tls) => ({
    id, type: "mqtt-broker", name, broker: host, port, tls: tls ?? "", clientid: "", autoConnect: true, usetls: Boolean(tls),
    protocolVersion: "4", keepalive: "60", cleansession: true, autoUnsubscribe: true, birthTopic: "", birthQos: "0",
    birthRetain: "false", birthPayload: "", birthMsg: {}, closeTopic: "", closeQos: "0", closeRetain: "false",
    closePayload: "", closeMsg: {}, willTopic: "", willQos: "0", willRetain: "false", willPayload: "", willMsg: {},
    userProps: "", sessionExpiry: "",
  });
  return [
    {
      id: TAB, type: "tab", label: "ส่งอากาศเข้า DuriSense", disabled: false,
      info: "วิธีตั้งค่าอยู่ใน services/node-red/README.md ของโปรเจกต์ DuriSense",
      env: [{ name: "DURISENSE_TOPIC", value: "", type: "str" }],
    },
    {
      id: "d5e0000000000002", type: "mqtt in", z: TAB, name: "ค่าจากสถานี", topic: "farm/farm01/weather/data", qos: "0",
      datatype: "auto-detect", broker: "d5e00000000000a1", nl: false, rap: true, rh: 0, inputs: 0, x: 130, y: 120,
      wires: [["d5e0000000000004"]],
    },
    {
      id: "d5e0000000000003", type: "inject", z: TAB, name: "ทุก 15 วินาที", props: [{ p: "payload" }], repeat: "15",
      crontab: "", once: true, onceDelay: 5, topic: "", payload: "", payloadType: "date", x: 140, y: 180,
      wires: [["d5e0000000000004"]],
    },
    {
      id: "d5e0000000000004", type: "function", z: TAB, name: "รวมทุก 10 นาทีและจัดคิวส่ง", func, outputs: 1, timeout: 0,
      noerr: 0, initialize: "", finalize: "", libs: [], x: 390, y: 120, wires: [["d5e0000000000005"]],
    },
    {
      id: "d5e0000000000005", type: "mqtt out", z: TAB, name: "ส่งเข้า DuriSense", topic: "", qos: "1", retain: "false",
      respTopic: "", contentType: "", userProps: "", correl: "", expiry: "", broker: "d5e00000000000a2", x: 650, y: 120,
      wires: [],
    },
    {
      id: "d5e0000000000006", type: "complete", z: TAB, name: "ส่งถึง DuriSense แล้ว", scope: ["d5e0000000000005"],
      uncaught: false, x: 160, y: 240, wires: [["d5e0000000000004"]],
    },
    broker("d5e00000000000a1", "MQTT ของสถานี", "localhost", "1883"),
    broker("d5e00000000000a2", "DuriSense", "", "8883", "d5e00000000000a3"),
    {
      id: "d5e00000000000a3", type: "tls-config", name: "ใบรับรอง DuriSense", cert: "", key: "", ca: "", certname: "",
      keyname: "", caname: "", servername: "", verifyservercert: true, alpnprotocol: "",
    },
  ];
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  writeFileSync(FLOW_FILE, `${JSON.stringify(buildFlow(), null, 2)}\n`);
}
