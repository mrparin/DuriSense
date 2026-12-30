// Fetches the values of the sensors in the orchard from the broker they already send to, and hands them to DuriSense.
//
// It does what the flow durisense-node-sensor.json does in Node-RED, with the very same code from services/node-red,
// but keeps the waiting list on disk. A measurement gets the same message id in both places, so DuriSense stores it
// once even while both are running.
import mqtt from "mqtt";
import { randomBytes } from "node:crypto";
import { closeSync, existsSync, fsyncSync, openSync, readFileSync, renameSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

const TICK_MS = 15 * 1000;
const HEALTHY = "/tmp/connected"; // watched by the container health check
const CODE = ["node-sensor-bridge.js", "queue.js"]
  .map((name) => readFileSync(new URL(`../node-red/${name}`, import.meta.url), "utf8").replaceAll("\r\n", "\n")).join("");

const log = (text) => console.log(`${new Date().toISOString()} ${text}`);

/** Gives the function node what it knows from Node-RED. `publish(message, done)` calls done() once DuriSense has it. */
export function createBridge({ settings, file, publish, report = () => {} }) {
  const kept = readKept(file);
  let saved = JSON.stringify(kept);
  const context = { get: (key) => kept[key], set: (key, value) => { kept[key] = value; } };
  const env = { get: (name) => settings[name] };
  const node = { status: ({ text }) => report(text) };
  const RED = { util: { generateId: () => randomBytes(8).toString("hex") } };
  const run = new Function("msg", "context", "env", "node", "RED", CODE);

  function receive(msg) {
    const out = run(msg, context, env, node, RED);
    const now = JSON.stringify(kept);
    if (now !== saved) {
      writeKept(file, now);
      saved = now;
    }
    if (out) publish(out, () => receive({ durisense_id: out.durisense_id }));
  }
  return {
    receive,
    /** The connection is new: do not wait for the next try. */
    connected: () => { kept.sentAt = 0; receive({}); },
  };
}

function readKept(file) {
  if (!existsSync(file)) return {};
  try {
    return JSON.parse(readFileSync(file, "utf8"));
  } catch {
    renameSync(file, `${file}.unreadable`);
    log("The waiting list could not be read. It was put aside and a new one is started.");
    return {};
  }
}

// The old list stays whole until the new one is on the disk.
function writeKept(file, text) {
  const next = `${file}.new`;
  const handle = openSync(next, "w", 0o600);
  try {
    writeFileSync(handle, text);
    fsyncSync(handle);
  } finally {
    closeSync(handle);
  }
  renameSync(next, file);
}

/** The payload as an object; null when it is not one. */
export function parse(payload) {
  try {
    const data = JSON.parse(payload.toString("utf8"));
    return data && typeof data === "object" ? data : null;
  } catch {
    return null;
  }
}

function main(env) {
  const { DURISENSE_BRIDGE_SOURCE: address, DURISENSE_BRIDGE_SOURCE_TOPIC: topic } = env;
  if (!address || !topic) {
    log("Fill in DURISENSE_BRIDGE_SOURCE and DURISENSE_BRIDGE_SOURCE_TOPIC in .env first");
    process.exit(1);
  }
  const told = {};
  const tell = (about, text) => { if (told[about] !== text) log(`${about}: ${told[about] = text}`); };

  const target = mqtt.connect({
    protocol: "mqtts", host: env.DURISENSE_MQTT_HOST, port: Number(env.DURISENSE_MQTT_PORT),
    ca: readFileSync(env.DURISENSE_MQTT_CA_FILE), username: env.DURISENSE_MQTT_USERNAME,
    password: readFileSync(env.DURISENSE_MQTT_PASSWORD_FILE, "utf8").trim(), reconnectPeriod: 5000,
  });
  // Only reads, and leaves nothing behind on that broker: no stored session.
  const source = mqtt.connect(address, {
    clientId: `durisense-bridge-${randomBytes(4).toString("hex")}`, clean: true, reconnectPeriod: 5000,
    username: env.DURISENSE_BRIDGE_SOURCE_USERNAME || undefined, password: env.DURISENSE_BRIDGE_SOURCE_PASSWORD || undefined,
  });

  const bridge = createBridge({
    settings: { DURISENSE_TOPIC: env.DURISENSE_BRIDGE_TOPIC, DURISENSE_SOIL_SENSOR: env.DURISENSE_BRIDGE_SOIL_SENSOR },
    file: env.DURISENSE_BRIDGE_FILE,
    publish: ({ topic: to, payload, qos, retain }, done) => {
      if (target.connected) target.publish(to, payload, { qos, retain }, (error) => { if (!error) done(); });
    },
    report: (text) => tell("values", text),
  });

  for (const [name, client] of [["DuriSense", target], ["sensors", source]]) {
    client.on("error", (error) => tell(name, `cannot connect: ${error.message || error.code}`));
    client.on("close", () => { if (told[name] === "connected") tell(name, "connection lost"); });
  }
  target.on("connect", () => { tell("DuriSense", "connected"); bridge.connected(); });
  source.on("connect", () => source.subscribe(topic, { qos: 0 }, (error) => {
    tell("sensors", error ? `may not read ${topic}: ${error.message}` : "connected");
  }));
  source.on("message", (_, payload) => {
    const data = parse(payload);
    if (data) bridge.receive({ payload: data });
    else tell("sensors", "sent something that is not a measurement");
  });

  setInterval(() => {
    bridge.receive({});
    if (target.connected && source.connected) writeFileSync(HEALTHY, "");
  }, TICK_MS);
  for (const signal of ["SIGTERM", "SIGINT"]) {
    process.on(signal, () => { source.end(true); target.end(false, () => process.exit(0)); setTimeout(() => process.exit(0), 3000); });
  }
}

if (process.argv[1] === fileURLToPath(import.meta.url)) main(process.env);
