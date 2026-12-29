// Runs the function node of a flow without Node-RED, for the tests.
import { buildFlow } from "./build.mjs";

export function bridgeFor(file, settings) {
  const code = buildFlow(file).find((node) => node.type === "function").func;
  const kept = new Map();
  const context = { get: (key) => kept.get(key), set: (key, value) => kept.set(key, value) };
  const env = { get: (name) => settings[name] };
  let id = 0;
  const RED = { util: { generateId: () => String(++id).padStart(16, "0") } };
  const state = { status: null, time: Date.UTC(2026, 5, 10, 5, 0) };
  const clock = class extends Date { static now() { return state.time; } };
  const run = new Function("msg", "context", "env", "node", "RED", "Date", code);
  state.receive = (msg) => run(msg, context, env, { status: (value) => { state.status = value; } }, RED, clock);
  state.tick = (minutes = 0) => { state.time += minutes * 60_000; return state.receive({ payload: state.time }); };
  return state;
}
