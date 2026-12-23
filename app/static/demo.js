const $ = id => document.getElementById(id);
const seqs = {}; let attachments = [], lastNote = 0, recorder, clock;
const who = () => { const [tenant, from] = $("who").value.split("|"); return { tenant, from }; };
const icon = n => { const s = document.createElementNS("http://www.w3.org/2000/svg", "svg"), u = document.createElementNS("http://www.w3.org/2000/svg", "use"); s.setAttribute("class", "i"); s.setAttribute("aria-hidden", "true"); u.setAttribute("href", "/static/icons.svg#" + n); s.append(u); return s; };
const make = (tag, cls, ...kids) => { const e = document.createElement(tag); if (cls) e.className = cls; e.append(...kids); return e; };
const recording = on => { clearInterval(clock); if (on) { const t0 = Date.now(), show = () => { const n = Math.floor((Date.now() - t0) / 1000); $("att").textContent = `Recording ${Math.floor(n / 60)}:${String(n % 60).padStart(2, "0")}`; }; show(); clock = setInterval(show, 250); } $("rec").className = on ? "live" : ""; if ($("rec").textContent.trim()) $("rec").lastElementChild.textContent = on ? "Stop" : "Record"; $("rec").firstElementChild.firstElementChild.setAttribute("href", "/static/icons.svg#" + (on ? "square" : "mic")); };
const bubble = (text, side) => { const d = document.createElement("div"); d.className = "bubble " + side; d.textContent = text; $("chat").append(d); $("chat").scrollTo({ top: 1e6, behavior: "smooth" }); return d; };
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
    recorder.onstop = async () => { stream.getTracks().forEach(t => t.stop()); recording(false); await attach("audio", new Blob(parts, { type: recorder.mimeType.split(";")[0] })); };
    recorder.start(); recording(true);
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
  for (const a of attachments) { const m = document.createElement(a.type === "image" ? "img" : "audio"); if (a.type === "audio") m.controls = true; m.src = URL.createObjectURL(new Blob([Uint8Array.from(atob(a.data_b64), c => c.charCodeAt(0))], { type: a.mime })); if (a.type === "image") m.onload = () => $("chat").scrollTo({ top: 1e6, behavior: "smooth" }); mine.prepend(m); }
  $("text").value = ""; attachments = []; $("att").textContent = ""; $("photo").value = $("voice").value = "";
  const wait = bubble("", "them"); wait.append(make("span", "typing", make("i"), make("i"), make("i"))); wait.setAttribute("aria-label", "Writing a reply");
  try { const r = await fetch("/webhook", { method: "POST", body: JSON.stringify(ev) }), d = await r.json(); wait.removeAttribute("aria-label"); wait.textContent = d.reply || d.error; if (!d.error) show(d, ev); $("chat").scrollTo({ top: 1e6, behavior: "smooth" }); }
  catch { wait.textContent = "Could not reach the service. Nothing was changed. Please try again."; }
};
function show(d, ev) {
  const list = make("ol", "line-t"), facts = make("div", "facts"), words = s => String(s).replaceAll("_", " ");
  const add = (ic, cls, title, text) => { const li = make("li", "", make("span", "ic " + cls, icon(ic)), make("strong", "", title)); li.style.setProperty("--n", list.children.length); if (text) li.append(make("div", "soft", text)); list.append(li); };
  if (d.transcript) add("audio-lines", "model", "Heard", d.transcript);
  add("cpu", "model", "Read the message", "By " + (d.read_by || "nobody") + ". It returns a request type, never a decision.");
  for (const a of d.actions || []) { const human = /human|pending|handed|handover/.test(a.outcome + a.type), no = /refus|not_|superseded|blocked|denied|no_orders/.test(a.outcome), asked = /ask|awaiting|which/.test(a.outcome);
    add(asked ? "message-circle" : (human ? "headset" : no ? "circle-x" : "circle-check"), human || asked ? "human" : no ? "stop" : "go", `${words(a.type)}: ${words(a.outcome)}`, [a.order_id, ...(a.why || [])].filter(Boolean).join(". ")); }
  add("send", "", "Replied");
  for (const [k, v] of [["Policy", d.policy_version ? "version " + d.policy_version : "-"], ["Cost", "$" + (d.cost_usd ?? 0).toFixed(6)], ["Time", ((d.latency_ms || 0) / 1000).toFixed(1) + " s"]]) facts.append(make("div", "", make("small", "", k), make("b", "", v)));
  const a = make("a", "", "Open the full record"); a.href = `/audit/${ev.tenant}/${ev.event_id}`;
  $("trace").classList.remove("soft"); $("trace").replaceChildren(list, facts, make("div", "row", a));
}
async function notes(skip) {
  const w = who(); try { const r = await fetch(`/api/notifications/${w.tenant}/${w.from}?after=${lastNote}`); if (!r.ok) return;
    for (const n of await r.json()) { lastNote = n.id; if (!skip) bubble(n.text, "them"); } } catch { /* next tick */ }
}
const mob = () => { if ($("mob")) { const w = who(); $("mob").href = `/demo/phone/${w.tenant}/${w.from}`; } };
$("who").addEventListener("change", mob); mob();
notes(true).then(() => setInterval(() => document.hidden || notes(false), 3000));
