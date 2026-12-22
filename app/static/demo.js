const $ = id => document.getElementById(id);
const seqs = {}; let attachments = [], lastNote = 0, recorder;
const who = () => { const [tenant, from] = $("who").value.split("|"); return { tenant, from }; };
const bubble = (text, side) => { const d = document.createElement("div"); d.className = "bubble " + side; d.textContent = text; $("chat").append(d); d.scrollIntoView({ block: "nearest" }); return d; };
const read = f => new Promise(ok => { const r = new FileReader(); r.onload = () => ok(r.result.split(",")[1]); r.readAsDataURL(f); });
async function attach(type, blob, mime) { attachments = attachments.filter(a => a.type !== type); attachments.push({ type, mime: mime || blob.type, data_b64: await read(blob) }); $("att").textContent = "Attached: " + attachments.map(a => a.type).join(", "); }
$("photo").onchange = e => e.target.files[0] && attach("image", e.target.files[0]);
$("voice").onchange = e => e.target.files[0] && attach("audio", e.target.files[0]);
$("rec").onclick = async () => {
  if (recorder?.state === "recording") return recorder.stop();
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true }), parts = [];
    recorder = new MediaRecorder(stream);
    recorder.ondataavailable = e => parts.push(e.data);
    recorder.onstop = async () => { stream.getTracks().forEach(t => t.stop()); $("rec").textContent = "Record"; await attach("audio", new Blob(parts, { type: recorder.mimeType.split(";")[0] })); };
    recorder.start(); $("rec").textContent = "Stop";
  } catch { $("att").textContent = "The microphone is not available. Choose a voice file instead."; }
};
$("who").onchange = async () => { $("chat").replaceChildren(); $("trace").textContent = "Send a message to see the decision."; lastNote = 0; await notes(true); };
$("f").onsubmit = async e => {
  e.preventDefault();
  const text = $("text").value.trim(); if (!text && !attachments.length) return;
  const w = who(), k = $("who").value;
  seqs[k] = seqs[k] ? seqs[k] + 1 : (await (await fetch(`/api/next-seq/${w.tenant}/${w.from}`)).json()).seq;
  const ev = { event_id: "demo-" + crypto.randomUUID(), ...w, seq: seqs[k], sent_at: new Date().toISOString(), text, attachments };
  const mine = bubble(text || "", "me");
  for (const a of attachments) { const m = document.createElement(a.type === "image" ? "img" : "audio"); if (a.type === "audio") m.controls = true; m.src = URL.createObjectURL(new Blob([Uint8Array.from(atob(a.data_b64), c => c.charCodeAt(0))], { type: a.mime })); mine.append(m); }
  $("text").value = ""; attachments = []; $("att").textContent = ""; $("photo").value = $("voice").value = "";
  const wait = bubble("...", "them");
  try { const r = await fetch("/webhook", { method: "POST", body: JSON.stringify(ev) }), d = await r.json(); wait.textContent = d.reply || d.error; show(d, ev); }
  catch { wait.textContent = "Could not reach the service. Nothing was changed. Please try again."; }
};
function show(d, ev) {
  const t = $("trace"); t.replaceChildren();
  const add = (k, v) => { const p = document.createElement("p"), b = document.createElement("strong"); b.textContent = k + ": "; p.append(b, v); t.append(p); };
  if (d.transcript) add("Heard", d.transcript);
  for (const a of d.actions || []) { add("Decision", `${a.type.replaceAll("_", " ")}: ${a.outcome.replaceAll("_", " ")}${a.order_id ? " (" + a.order_id + ")" : ""}`); for (const w of a.why || []) add("Because", w); }
  add("Policy version", String(d.policy_version ?? "-")); add("Understood by", d.read_by || "-"); add("Cost", "USD " + (d.cost_usd ?? 0).toFixed(6)); add("Time", ((d.latency_ms || 0) / 1000).toFixed(1) + " s");
  const a = document.createElement("a"); a.href = `/audit/${ev.tenant}/${ev.event_id}`; a.textContent = "Full history"; t.append(a);
}
async function notes(skip) {
  const w = who(); try { const r = await fetch(`/api/notifications/${w.tenant}/${w.from}?after=${lastNote}`); if (!r.ok) return;
    for (const n of await r.json()) { lastNote = n.id; if (!skip) bubble(n.text, "them"); } } catch { /* next tick */ }
}
notes(true).then(() => setInterval(() => document.hidden || notes(false), 3000));
