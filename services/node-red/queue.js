
// ---- The waiting list. build.mjs puts this part behind the part that knows the station. ----
// A message stays in the list until the "ส่งถึง DuriSense แล้ว" node confirms it, so an interrupted
// connection loses nothing. DuriSense ignores a message that arrives twice.
const RETRY_MS = 60 * 1000;
const LONGEST_LIST = 7 * 24 * 6 * MESSAGES_PER_TIME; // one week

const prefix = String(env.get("DURISENSE_TOPIC") || "").trim().replace(/\/+$/, "");
const place = prefix.split("/");
if (place.length !== 5 || place[0] !== "durian" || place.some((part) => !part || /[+#\s]/.test(part))) {
    node.status({ fill: "red", shape: "ring", text: "ยังไม่ได้ใส่ DURISENSE_TOPIC ให้ถูกต้อง" });
    return null;
}

const now = Date.now();
const waiting = context.get("waiting") || [];
let sentAt = context.get("sentAt") || 0;

const { fresh, note, problem } = collect(msg, now);
for (const { path, message } of fresh) {
    waiting.push({ path, message: { schema_version: "2.0", station_id: place[4], plot_id: place[3], ...message } });
}
while (waiting.length > LONGEST_LIST) waiting.shift();

if (msg.durisense_id) {
    // DuriSense has received this one.
    const index = waiting.findIndex(({ message }) => message.message_id === msg.durisense_id);
    if (index >= 0) {
        waiting.splice(index, 1);
        sentAt = 0;
    }
}

// One at a time, the oldest first.
const next = waiting[0];
let out = null;
if (next && now - sentAt >= RETRY_MS) {
    sentAt = now;
    out = { topic: `${prefix}/${next.path}`, payload: JSON.stringify(next.message), qos: 1, retain: false, durisense_id: next.message.message_id };
}

context.set("waiting", waiting);
context.set("sentAt", sentAt);
if (problem) node.status({ fill: "red", shape: "ring", text: problem });
else if (waiting.length) node.status({ fill: "yellow", shape: "dot", text: `รอส่ง ${waiting.length} ข้อความ` });
else node.status({ fill: "green", shape: "dot", text: `ส่งครบแล้ว ${note}` });
return out;
