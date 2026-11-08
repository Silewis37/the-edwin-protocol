// Contacts panel (follows who's speaking; hidden for unknown voices) and the vault verification pop-up
// (webcam face check or PIN) that Edwin opens when someone asks him to fill a password.
import { $, h, api, toast } from "./ui.js";
import { assistantName } from "./brand.js";

let current = null;       // {name, role}
let pending = null;

// ── contacts panel ──
export function setSpeaker(name, role) {
  const next = !name || role === "guest" ? null : { name, role };
  if (JSON.stringify(next) === JSON.stringify(current)) return;
  current = next;
  refreshContacts();
}
export function contactsChanged() { if (current) refreshContacts(); }

async function refreshContacts() {
  const panel = $("#panel-contacts");
  if (!panel) return;
  if (!current) { panel.hidden = true; return; }            // unknown voice → no contact list at all
  let d;
  try { d = await api(`/api/contacts?person=${encodeURIComponent(current.name)}`); } catch { panel.hidden = true; return; }
  panel.hidden = false;
  $("#contacts-who").textContent = `${d.person}'s`;
  const q = $("#contacts-q");
  const list = $("#contacts-list");
  const draw = () => {
    const s = q.value.trim().toLowerCase();
    const rows = d.contacts.filter((c) => !s || [c.name, c.nickname, c.relation, c.company, ...c.phones, ...c.emails].join(" ").toLowerCase().includes(s));
    list.innerHTML = "";
    if (!rows.length) list.append(h("li", { class: "empty" }, d.contacts.length ? "No match." : `No contacts yet. Say “${assistantName()}, add Mom, 919 555 0110”.`));
    for (const c of rows.slice(0, 40)) {
      const more = h("div", { class: "ct-more", hidden: true },
        ...c.phones.map((p) => h("a", { href: `tel:${p}` }, `☎ ${p}`)), ...c.emails.map((e) => h("a", { href: `mailto:${e}` }, `✉ ${e}`)),
        c.address ? h("span", {}, c.address) : null, c.birthday ? h("span", {}, `🎂 ${c.birthday}`) : null,
        c.company ? h("span", {}, c.company) : null, c.notes ? h("span", { class: "tiny" }, c.notes) : null,
        h("button", { class: "btn small", onclick: (e) => { e.stopPropagation(); document.dispatchEvent(new CustomEvent("edwin-open-settings", { detail: "contacts" })); } }, "Edit"));
      list.append(h("li", { class: "ct", onclick: () => { more.hidden = !more.hidden; } },
        h("div", { class: "ct-top" }, h("b", {}, (c.favorite ? "★ " : "") + c.name), h("span", { class: "tiny" }, c.relation || c.phones[0] || "")), more));
    }
  };
  q.oninput = draw;
  draw();
}

// ── verification pop-up ──
export function showVerify(m, send) {
  pending?.close?.();
  const box = h("div", { class: "verify-card" });
  const ov = h("div", { class: "verify-ov", role: "dialog", "aria-modal": "true" }, box);
  let stream = null, done = false;
  const close = () => { done = true; stream?.getTracks().forEach((t) => t.stop()); ov.remove(); if (pending?.id === m.id) pending = null; };
  const answer = async (body) => { await api(`/api/vault/answer/${m.id}`, { method: "POST", body }).catch(() => {}); };
  pending = { id: m.id, close };
  const title = h("h3", {}, "Confirm it's you");
  const why = h("p", { class: "tiny" }, `${m.reason}. ${m.person}, ${m.method === "face" ? "look at the camera." : "enter your vault PIN."}`);
  const status = h("p", { class: "verify-status" });
  const cancel = h("button", { class: "btn small", onclick: () => { answer({ cancel: true }); close(); } }, "Cancel");
  box.append(title, why);
  if (m.method === "face") {
    const video = h("video", { autoplay: true, muted: true, playsinline: true, class: "verify-video" });
    const usePin = h("button", { class: "btn small", onclick: () => { stream?.getTracks().forEach((t) => t.stop()); pinUI(); } }, "Use PIN instead");
    box.append(h("div", { class: "verify-cam" }, video, h("div", { class: "verify-ring" })), status, h("div", { class: "row", style: "gap:8px" }, cancel, usePin));
    (async () => {
      try {
        stream = await navigator.mediaDevices.getUserMedia({ video: { width: 640, height: 480, facingMode: "user" }, audio: false });
        video.srcObject = stream; await video.play();
        status.textContent = "Hold still…";
        await new Promise((r) => setTimeout(r, 700));
        const frames = await grabFrames(video, 4, 450);
        if (done) return;
        status.textContent = "Checking…";
        stream.getTracks().forEach((t) => t.stop());
        await answer({ frames });
        status.textContent = "Sent. Edwin will confirm in a moment.";
        setTimeout(close, 1200);
      } catch (ex) {
        status.textContent = `Camera unavailable (${ex.name || ex.message}). Use your PIN instead.`;
      }
    })();
  } else pinUI();
  function pinUI() {
    box.innerHTML = "";
    const inp = h("input", { type: "password", inputmode: "numeric", autocomplete: "off", placeholder: "Vault PIN", class: "verify-pin" });
    const go = async () => { if (!inp.value) return; await answer({ pin: inp.value }); close(); };
    inp.addEventListener("keydown", (e) => { if (e.key === "Enter") go(); });
    box.append(title, why, inp, h("div", { class: "row", style: "gap:8px;margin-top:10px" }, h("button", { class: "btn primary small", onclick: go }, "Confirm"), cancel));
    setTimeout(() => inp.focus(), 50);
  }
  document.body.append(ov);
}

export async function grabFrames(video, n = 4, gap = 400) {
  const c = document.createElement("canvas");
  c.width = video.videoWidth || 640; c.height = video.videoHeight || 480;
  const g = c.getContext("2d");
  const out = [];
  for (let i = 0; i < n; i++) {
    g.drawImage(video, 0, 0, c.width, c.height);
    out.push(c.toDataURL("image/jpeg", 0.85));
    if (i < n - 1) await new Promise((r) => setTimeout(r, gap));
  }
  return out;
}

export async function openCamera() {
  return navigator.mediaDevices.getUserMedia({ video: { width: 640, height: 480, facingMode: "user" }, audio: false });
}

export { toast };
