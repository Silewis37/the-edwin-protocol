// Settings overlay: every option, every integration, people & voices, presence, VPN, protocols.
import { $, $$, h, api, toast, copyText, timeAgo } from "./ui.js";
import { md, esc } from "./md.js";
import { listDevices, INTERFACE_RE } from "./audio.js";
import { showUpdating } from "./updating.js";
import { grabFrames, openCamera, cameraHelp } from "./people_ui.js";
import { memoryTab, automationsTab, securityTab, liveOn, stopLive } from "./extras_ui.js";
import { openHudEditor } from "./hud_custom.js";

let C = null;          // app context
let draft = {};        // pending settings changes
let tab = "general";
const UI = {};          // small UI state kept between re-renders (e.g. whose memories are shown)

const TABS = [
  ["general", "General"], ["appearance", "HUD look"], ["local", "Local AI"], ["voice", "Voice"], ["people", "People & voices"], ["contacts", "Contacts"], ["passwords", "Passwords"], ["memory", "Memory"], ["presence", "Presence"],
  ["integrations", "Integrations"], ["apis", "API catalogue"], ["computers", "Computers & VPN"],
  ["protocols", "Protocols"], ["personas", "Personas"], ["automations", "Automations & brief"], ["schedule", "Schedule & alerts"], ["safety", "Powers & safety"], ["security", "Security"], ["updates", "Plugins & updates"], ["advanced", "Advanced"],
];

export function openSettings(ctx, which) {
  C = ctx; draft = {};
  if (which) tab = which;
  const nav = $("#settings-nav"); nav.innerHTML = "";
  for (const [id, label] of TABS) nav.append(h("button", { class: id === tab ? "on" : "", onclick: () => { tab = id; openSettings(C); } }, label));
  $("#settings").hidden = false;
  render();
}

async function render() {
  const body = $("#settings-body");
  body.innerHTML = "";
  await C.refresh();
  const H = { head, field, fields, saveBar, render, state: UI };
  const fn = { updates, personas, general, local: localAI, voice, people, contacts: contactsTab, passwords: passwordsTab, presence, integrations, apis, computers, protocols, schedule, safety, advanced,
    appearance, memory: (el, st) => memoryTab(el, st, H), automations: (el, st) => automationsTab(el, st, H), security: (el, st) => securityTab(el, st, H) }[tab];
  try { await fn(body, C.state); } catch (e) { body.append(h("p", { class: "empty" }, `Couldn't load this section: ${e.message}`)); }
}

// ── field helpers ────────────────────────────────────────────────
const S = () => C.state.settings;
function val(key) { return key in draft ? draft[key] : S()[key]; }
function set(key, v) { draft[key] = v; markDirty(); }
function markDirty() { const b = $("#save-btn"); if (b) { b.disabled = false; $("#save-status").textContent = "Unsaved changes"; } }

function field(key, label, type = "text", opts = {}) {
  const wrap = h("div", { class: "field" });
  const id = `f-${key}`;
  if (type === "bool") {
    const inp = h("input", { type: "checkbox", id, checked: !!val(key), onchange: (e) => set(key, e.target.checked) });
    wrap.append(h("label", { class: "switch", for: id }, inp, label));
  } else {
    wrap.append(h("label", { for: id }, label));
    let inp;
    if (type === "select") {
      inp = h("select", { id, onchange: (e) => set(key, e.target.value) },
        ...(opts.options || []).map((o) => { const [v, l] = Array.isArray(o) ? o : [o, o]; return h("option", { value: v, selected: String(val(key)) === String(v) }, l); }));
    } else if (type === "secret") {
      inp = h("input", { id, type: "password", autocomplete: "off", placeholder: S()[key] ? "Saved — type to replace" : "Not set", oninput: (e) => set(key, e.target.value) });
    } else if (type === "list") {
      inp = h("textarea", { id, class: "field", rows: 3, oninput: (e) => set(key, e.target.value.split("\n").map((x) => x.trim()).filter(Boolean)) });
      inp.value = (val(key) || []).join("\n");
    } else if (type === "number") {
      inp = h("input", { id, type: "number", step: opts.step || "any", value: val(key) ?? "", oninput: (e) => set(key, e.target.value === "" ? 0 : Number(e.target.value)) });
    } else {
      inp = h("input", { id, type: "text", value: val(key) ?? "", placeholder: opts.placeholder || "", oninput: (e) => set(key, e.target.value) });
    }
    wrap.append(inp);
  }
  if (opts.help) wrap.append(h("div", { class: "help" }, opts.help));
  return wrap;
}
function fields(...els) { return h("div", { class: "fields" }, ...els); }
function saveBar(extra) {
  return h("div", { class: "save-bar" },
    h("button", { class: "btn primary", id: "save-btn", disabled: true, onclick: save }, "Save changes"),
    h("span", { class: "status", id: "save-status" }, ""), extra || null);
}
async function save() {
  if (!Object.keys(draft).length) return;
  try {
    await api("/api/settings", { method: "POST", body: draft });
    draft = {};
    toast("Settings saved");
    render();
  } catch (e) { toast("Couldn't save", e.message, "high"); }
}
function head(title, lead) { return [h("h2", {}, title), lead ? h("p", { class: "lead" }, lead) : null]; }

// ── HUD look ─────────────────────────────────────────────────────
async function appearance(el, st) {
  el.append(...head("HUD look", "Colours, font, size, reactor style, layout, which panels show and in what order, and the quick buttons. Save a look for everyone, for one person (it follows them to any device), or just this device. You can also say “Edwin, make the HUD red” or “hide the map”."),
    h("button", { class: "btn primary", onclick: () => { $("#settings").hidden = true; openHudEditor(); } }, "Open the customizer"));
  const looks = Object.entries(st.settings.hud_layouts || {});
  el.append(h("h3", {}, "Saved looks"), looks.length ? h("table", { class: "list-table" },
    ...looks.map(([who, c]) => h("tr", {}, h("td", {}, who === "default" ? "Everyone (default)" : who),
      h("td", {}, h("span", { style: `display:inline-block;width:14px;height:14px;border-radius:50%;vertical-align:middle;background:${c.accent || "#8FE3FF"}` }), ` ${c.theme || "arc"} · ${c.font || "saira"} · ${Math.round((c.zoom || 1) * 100)}%`),
      h("td", {}, h("button", { class: "link", onclick: async () => { await api("/api/hud", { method: "POST", body: { scope: who === "default" ? "default" : "person", person: who, reset: true } }); toast("Reset"); render(); } }, "Reset")))))
    : h("p", { class: "empty" }, "Using Edwin's original look everywhere."));
}

// ── General ──────────────────────────────────────────────────────
function general(el, st) {
  const people = (st.people || []).map((p) => [p.name, `${p.name} (${p.role})`]);
  el.append(...head("General", "Who Edwin is, who he works for, and which Claude models power him."),
    h("h3", {}, "Claude"),
    fields(
      field("anthropic_api_key", "Anthropic API key", "secret", { help: "From platform.claude.com → API keys. Stored only on your Edwin machine." }),
      field("model", "Everyday model", "select", { options: [["claude-sonnet-5-5", "Sonnet 5.5 — fast and smart (recommended)"], ["claude-opus-5-5", "Opus 5.5 — strongest everyday"], ["claude-haiku-5-5", "Haiku 5.5 — fastest, cheapest"], ["claude-fable-5-1", "Fable 5.1 — top tier, slower"]] }),
      field("deep_model", "Deep mode model", "select", { options: [["claude-opus-5-5", "Opus 5.5"], ["claude-fable-5-1", "Fable 5.1"], ["claude-sonnet-5-5", "Sonnet 5.5"]] }),
      field("fast_model", "Background chores model", "select", { options: [["claude-haiku-5-5", "Haiku 5.5"], ["claude-sonnet-5-5", "Sonnet 5.5"]] }),
      field("effort", "Effort", "select", { options: [["low", "Low — snappiest"], ["medium", "Medium — balanced"], ["high", "High — more thorough"], ["xhigh", "Extra high"], ["max", "Max"]], help: "How hard Edwin thinks by default. Deep mode always uses high." }),
      field("daily_budget_usd", "Daily budget (USD)", "number", { help: "The HUD's power meter drains against this. It's a warning, not a hard stop." }),
    ),
    h("h3", {}, "Custom instructions"),
    (() => { const ta = h("textarea", { class: "field", rows: 4, placeholder: "Anything Edwin should always know or do. e.g. I run a landscaping company with 6 employees; keep answers short; use Fahrenheit.", oninput: (e) => set("custom_instructions", e.target.value) }); ta.value = val("custom_instructions") || ""; return ta; })(),
    fields(field("follow_up_suggestions", "Suggest follow-up questions under answers", "bool")),
    h("h3", {}, "Fresh chats"),
    fields(
      field("new_chat_on_open", "Start a new chat whenever Edwin is opened, refreshed or restarted", "bool"),
      field("new_chat_daily", "Start a new chat at midnight each day", "bool", { help: "Older chats stay in the conversation list, and Edwin's long-term memory carries over." })),
    h("h3", {}, "Standby"),
    fields(field("standby_wake_on_arrival", "Wake from standby when I get home (welcome home)", "bool",
      { help: "Standby: say “Edwin, standby” or press the power button at the top. “Edwin, wake up” brings him back." }),
      field("clap_wake", "Clap twice to wake him from standby", "bool",
      { help: "Two quick claps (about half a second apart). Needs the microphone on. Three or more claps, music and typing are ignored. If it misses claps, raise Listening sensitivity in Voice; if it wakes by itself, lower it." })),
    h("h3", {}, "Identity"),
    fields(
      field("assistant_name", "Assistant name", "text", { help: "Jarvis, Friday, Orion… He answers to it, uses it, and the whole HUD follows. The wake word changes with it." }),
      field("app_name", "Software name", "text", { placeholder: "Same as the assistant", help: "Shown in the window title, top bar, tray icon and desktop shortcut. Clear it to use the assistant's name." }),
      field("owner_name", "Your name"),
      field("honorific", "How Edwin addresses you", "text", { placeholder: "sir", help: "sir, ma'am, boss, your first name…" }),
      field("personality", "Personality", "select", { options: [["jarvis", "Composed British butler (default)"], ["concise", "Concise"], ["warm", "Warmer"]] }),
    ),
    h("h3", {}, "This device"),
    h("div", { class: "fields" }, h("div", { class: "field" }, h("label", {}, "Typed messages on this device come from"),
      h("select", { onchange: (e) => { C.setProfile(e.target.value); toast("Saved for this device"); } },
        h("option", { value: "" }, "The owner"), ...people.map(([v, l]) => h("option", { value: v, selected: C.LS.get("profile", "") === v }, l)))),
      computerPicker()),
    h("h3", {}, "Location & time"),
    fields(
      field("city", "City", "text", { placeholder: "Garner" }), field("region", "State / region", "text", { placeholder: "North Carolina" }),
      field("country", "Country code", "text", { placeholder: "US" }), field("timezone", "Time zone", "text", { placeholder: Intl.DateTimeFormat().resolvedOptions().timeZone }),
      field("units", "Units", "select", { options: [["imperial", "Imperial (°F, miles)"], ["metric", "Metric (°C, km)"]] }),
      field("home_lat", "Home latitude (optional)", "number", { help: "Exact home point for presence geofencing. Leave 0 to use the city." }),
      field("home_lon", "Home longitude (optional)", "number"),
    ),
    h("h3", {}, "Journal"),
    fields(field("daily_journal", "Write a daily journal file every evening", "bool"), field("journal_time", "Time", "text", { placeholder: "21:30" })),
    h("h3", {}, "Server"),
    remoteBox(),
    fields(field("public_base_url", "Public URL", "text", { placeholder: "https://your-pc.tail1234.ts.net", help: "The https address Edwin is reachable at from anywhere (Tailscale Funnel or Cloudflare Tunnel). Used for the phone app, phone calls, location tracking and Google/QuickBooks sign-in." })),
    saveBar(),
  );
  el.append(phoneAppBox());
}

// which Edwin computer this browser is on (logins are typed here; its Windows Hello / webcam is used)
function computerPicker() {
  const sel = h("select", { onchange: (e) => { C.setComputer(e.target.value); toast("Saved for this device"); } }, h("option", { value: "" }, "Not set (Edwin's main computer)"));
  api("/api/nodes").then((d) => { for (const c of d.computers) sel.append(h("option", { value: c.name, selected: C.LS.get("computer", "") === c.name }, c.name + (c.where === "local" ? " (runs Edwin)" : ""))); }).catch(() => {});
  return h("div", { class: "field" }, h("label", {}, "This device is the computer"), sel,
    h("small", { class: "help" }, "Logins are typed on this computer, and its Windows Hello or webcam confirms it's you."));
}

// ── Contacts (each person's own list) ────────────────────────────
let contactsFor = "";
async function contactsTab(el, st) {
  el.append(...head("Contacts", "Each person has their own list. Edwin uses the list of whoever he recognises by voice (or phone/PIN), and shows no list at all for unknown voices."));
  const people = (st.people || []).filter((p) => p.role !== "guest");
  if (!people.length) { el.append(h("p", {}, "Add people in People & voices first.")); return; }
  contactsFor = contactsFor || people.find((p) => p.role === "owner")?.name || people[0].name;
  const pick = h("select", { style: "width:auto", onchange: (e) => { contactsFor = e.target.value; render(); } }, ...people.map((p) => h("option", { value: p.name, selected: p.name === contactsFor }, p.name)));
  const q = h("input", { placeholder: "Search", style: "max-width:240px" });
  const list = h("div", { class: "ct-table" });
  const form = h("div");
  const file = h("input", { type: "file", accept: ".vcf,text/vcard", hidden: true, onchange: async (e) => {
    const f = e.target.files[0]; if (!f) return;
    const r = await api(`/api/contacts/import?person=${encodeURIComponent(contactsFor)}`, { method: "POST", body: await f.text() }).catch(() => ({}));
    toast("Imported", `${r.imported || 0} contacts`); render();
  } });
  el.append(h("div", { class: "row", style: "gap:10px;align-items:center;flex-wrap:wrap" }, h("span", { class: "tiny" }, "Whose contacts"), pick, q,
    h("button", { class: "btn small primary", onclick: () => edit({}) }, "Add contact"),
    h("button", { class: "btn small", onclick: () => file.click(), title: "From iPhone (iCloud.com → Contacts → Export vCard), Android or Google Contacts" }, "Import .vcf"), file), form, list);
  let rows = [];
  const draw = () => {
    const s = q.value.trim().toLowerCase();
    list.innerHTML = "";
    const shown = rows.filter((c) => !s || [c.name, c.nickname, c.relation, c.company, ...c.phones, ...c.emails].join(" ").toLowerCase().includes(s));
    if (!shown.length) list.append(h("p", { class: "tiny" }, rows.length ? "No match." : `${contactsFor} has no contacts yet.`));
    for (const c of shown) list.append(h("div", { class: "ct-row" },
      h("div", {}, h("b", {}, (c.favorite ? "★ " : "") + c.name), c.relation ? h("span", { class: "tiny" }, ` · ${c.relation}`) : null,
        h("div", { class: "tiny" }, [...c.phones, ...c.emails].join(" · ") || "No number or email")),
      h("div", { class: "row", style: "gap:6px" }, h("button", { class: "btn small", onclick: () => edit(c) }, "Edit"),
        h("button", { class: "btn small danger", onclick: async () => { if (!confirm(`Delete ${c.name}?`)) return; await api(`/api/contacts/${c.id}?person=${encodeURIComponent(contactsFor)}`, { method: "DELETE" }); load(); } }, "Delete"))));
  };
  q.oninput = draw;
  async function load() { rows = (await api(`/api/contacts?person=${encodeURIComponent(contactsFor)}`)).contacts; draw(); }
  function edit(c) {
    const v = { name: c.name || "", nickname: c.nickname || "", relation: c.relation || "", phones: (c.phones || []).join(", "), emails: (c.emails || []).join(", "),
      address: c.address || "", company: c.company || "", birthday: c.birthday || "", notes: c.notes || "", favorite: !!c.favorite };
    const inp = (k, label, ph = "") => h("div", { class: "field" }, h("label", {}, label), h("input", { value: v[k], placeholder: ph, oninput: (e) => v[k] = e.target.value }));
    form.innerHTML = "";
    form.append(h("div", { class: "ct-form" }, h("h3", {}, c.id ? `Edit ${c.name}` : `New contact for ${contactsFor}`),
      h("div", { class: "fields" }, inp("name", "Name"), inp("nickname", "Nickname"), inp("relation", "Relation", "mom, boss, plumber…"),
        inp("phones", "Phone numbers", "comma-separated"), inp("emails", "Emails", "comma-separated"), inp("company", "Company"),
        inp("address", "Address"), inp("birthday", "Birthday", "e.g. 1990-04-12")),
      h("div", { class: "field" }, h("label", {}, "Notes"), h("textarea", { rows: 2, class: "field", style: "width:100%", oninput: (e) => v.notes = e.target.value }, v.notes)),
      h("label", { class: "switch" }, h("input", { type: "checkbox", checked: v.favorite, onchange: (e) => v.favorite = e.target.checked }), "Favourite"),
      h("div", { class: "row", style: "gap:8px;margin-top:10px" },
        h("button", { class: "btn primary small", onclick: async () => {
          const r = await api("/api/contacts", { method: "POST", body: { ...v, id: c.id, person: contactsFor } });
          if (!r.ok) return toast("Couldn't save", r.error, "high");
          form.innerHTML = ""; toast("Saved", r.contact.name); load();
        } }, "Save"), h("button", { class: "btn small", onclick: () => { form.innerHTML = ""; } }, "Cancel"))));
  }
  load();
  el.append(savedAddresses());
}

// ── Saved addresses (each person's own; "route to Mom's") ───────
function savedAddresses() {
  const box = h("div", { style: "margin-top:22px" });
  const list = h("div", { class: "ct-table" }), form = h("div");
  const map = (a) => `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(a.lat != null ? `${a.lat},${a.lon}` : a.address)}`;
  async function load() {
    const d = await api(`/api/addresses?person=${encodeURIComponent(contactsFor)}`).catch(() => ({ addresses: [] }));
    list.innerHTML = "";
    if (!d.addresses.length) list.append(h("p", { class: "tiny" }, `${contactsFor} has no saved addresses yet. Add one here, or say “Edwin, save this address as the shop: 400 Main St, Raleigh” or “save where I am as Grandma's”.`));
    for (const a of d.addresses) list.append(h("div", { class: "ct-row" },
      h("div", {}, h("b", {}, a.name), h("div", { class: "tiny" }, a.address + (a.note ? ` · ${a.note}` : "") + (a.lat == null ? " · ⚠ not found on the map" : ""))),
      h("div", { class: "row", style: "gap:6px" },
        h("a", { class: "btn small", href: map(a), target: "_blank", rel: "noopener" }, "Map ↗"),
        h("button", { class: "btn small", onclick: () => edit(a) }, "Edit"),
        h("button", { class: "btn small danger", onclick: async () => { if (!confirm(`Remove ${a.name}?`)) return; await api("/api/addresses", { method: "POST", body: { person: contactsFor, name: a.name, remove: true } }); load(); } }, "Remove"))));
  }
  function edit(a) {
    const v = { name: a.name || "", address: a.address || "", note: a.note || "" };
    const inp = (k, label, ph) => h("div", { class: "field" }, h("label", {}, label), h("input", { value: v[k], placeholder: ph, oninput: (e) => v[k] = e.target.value }));
    form.innerHTML = "";
    form.append(h("div", { class: "ct-form" }, h("h3", {}, a.name ? `Edit ${a.name}` : `New address for ${contactsFor}`),
      h("div", { class: "fields" }, inp("name", "Name", "Mom's, the shop, Ana's school…"), inp("address", "Address", "12 Oak St, Cary NC"), inp("note", "Note (optional)", "gate code, which door, parking…")),
      h("div", { class: "row", style: "gap:8px;margin-top:10px" },
        h("button", { class: "btn primary small", onclick: async () => {
          const r = await api("/api/addresses", { method: "POST", body: { ...v, person: contactsFor, old_name: a.name } });
          if (!r.ok) return toast("Couldn't save", r.error, "high");
          form.innerHTML = ""; toast("Saved", r.found ? r.address.name : `${r.address.name} — not found on the map; check the spelling or add the town`, r.found ? "normal" : "high"); load();
        } }, "Save"), h("button", { class: "btn small", onclick: () => { form.innerHTML = ""; } }, "Cancel"))));
  }
  box.append(h("h3", {}, "Saved addresses"),
    h("p", { class: "tiny" }, "Named addresses for routes and directions: “route to Mom's”, “text me directions to the shop”. Contacts' addresses work too (“directions to John's”)."),
    h("button", { class: "btn small primary", onclick: () => edit({}) }, "Add address"), form, list);
  load();
  return box;
}

// ── Passwords (each person's own vault) ─────────────────────────
let vaultFor = "";
async function passwordsTab(el, st) {
  el.append(...head("Passwords", "Each person's own vault, encrypted on your computer. Edwin can type a login into the window you're using (“Edwin, log me in to Netflix”) after confirming it's you, but he never sees the passwords himself."));
  const people = (st.people || []).filter((p) => p.role !== "guest");
  if (!people.length) { el.append(h("p", {}, "Add people in People & voices first.")); return; }
  vaultFor = vaultFor || people.find((p) => p.role === "owner")?.name || people[0].name;
  const d = await api(`/api/vault?person=${encodeURIComponent(vaultFor)}`);
  const pick = h("select", { style: "width:auto", onchange: (e) => { vaultFor = e.target.value; render(); } }, ...people.map((p) => h("option", { value: p.name, selected: p.name === vaultFor }, p.name)));
  const here = C.LS.get("computer", "");
  el.append(h("div", { class: "row", style: "gap:10px;align-items:center;flex-wrap:wrap" }, h("span", { class: "tiny" }, "Whose vault"), pick,
    h("span", { class: `pill ${d.unlocked ? "on" : ""}` }, d.unlocked ? `Unlocked until ${new Date(d.unlocked_until * 1000).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })}` : `Locked · ${d.count} saved`),
    d.unlocked ? h("button", { class: "btn small", onclick: async () => { await api("/api/vault/lock", { method: "POST", body: { person: vaultFor } }); render(); } }, "Lock now") : null));

  // 1) how it's protected
  const prot = h("section", { class: "vault-box" }, h("h3", {}, "How it confirms it's " + (d.is_owner ? "you" : d.person)));
  el.append(prot);
  const locked = !d.setup_open && !d.unlocked;
  prot.append(h("p", { class: "tiny" }, `Face photos enrolled: ${d.face_photos} · Vault PIN: ${d.has_pin ? "set" : "not set"}.` +
    (locked ? " Unlock first to change these." : d.setup_open ? " Set a PIN and enroll your face to start." : "")));
  if (!locked) {
    const pin = h("input", { type: "password", inputmode: "numeric", placeholder: d.has_pin ? "New PIN" : "4–12 digits", style: "max-width:160px" });
    prot.append(h("div", { class: "row", style: "gap:8px;flex-wrap:wrap;align-items:center" }, pin,
      h("button", { class: "btn small", onclick: async () => { const r = await api("/api/vault/setup", { method: "POST", body: { person: vaultFor, pin: pin.value } }); if (!r.ok) return toast("Couldn't set PIN", r.error, "high"); toast("Vault PIN saved"); render(); } }, d.has_pin ? "Change PIN" : "Set PIN"),
      h("button", { class: "btn small primary", onclick: () => enrollCam(prot) }, "Enroll face with webcam"),
      h("button", { class: "btn small", onclick: () => upl.click() }, "Upload photos of " + (d.is_owner ? "me" : d.person)),
      d.face_photos ? h("button", { class: "btn small danger", onclick: async () => { if (!confirm("Remove all enrolled face photos?")) return; await api("/api/vault/setup", { method: "POST", body: { person: vaultFor, clear_faces: true } }); render(); } }, "Remove face photos") : null));
    const upl = h("input", { type: "file", accept: "image/*", multiple: true, hidden: true, onchange: async (e) => {
      const imgs = await Promise.all([...e.target.files].slice(0, 12).map((f) => new Promise((ok) => { const r = new FileReader(); r.onload = () => ok(r.result); r.readAsDataURL(f); })));
      enrollSend(imgs);
    } });
    prot.append(upl);
  }
  prot.append(h("p", { class: "tiny" }, "Face check: a few webcam frames must match the enrolled photos. A webcam can be fooled by a good photo of you; Windows Hello (infrared camera or fingerprint) can't, so use it where your computer has it. Only face prints are stored, never the photos."));

  // per computer
  const tbl = h("table", { class: "list-table" }, h("tr", {}, h("th", {}, "Computer"), h("th", {}, "Detected"), h("th", {}, "Use")));
  for (const c of d.computers) {
    const det = c.hello ? "Windows Hello ✓" : c.hello_state ? `No Windows Hello (${c.why || c.hello_state})` : "Not checked yet";
    const sel = h("select", { onchange: async (e) => { await api("/api/vault/setup", { method: "POST", body: { person: vaultFor, methods: { [c.name]: e.target.value } } }); toast("Saved", `${c.name}: ${e.target.selectedOptions[0].text}`); render(); } },
      ...d.methods.map((m) => h("option", { value: m.id, selected: c.method === m.id, disabled: m.id === "hello" && !c.hello }, m.id === "auto" ? `Best available (now: ${({ hello: "Windows Hello", face: "face", pin: "PIN" })[c.effective]})` : m.label)));
    tbl.append(h("tr", {}, h("td", {}, c.name + (here === c.name ? " · this device" : "")), h("td", { class: "tiny" }, det + (c.can_type === false ? " · can't type logins" : "")), h("td", {}, sel)));
  }
  prot.append(h("h4", {}, "Per computer"), tbl, h("button", { class: "btn small", onclick: async () => { toast("Checking computers…"); await api("/api/vault/setup", { method: "POST", body: { person: vaultFor, recheck: true } }); render(); } }, "Check again"),
    h("p", { class: "tiny" }, "Windows Hello confirms the Windows account on that PC, so it only unlocks the owner's vault; other people use their face or PIN."));

  // 2) unlock
  if (!d.unlocked) {
    const box = h("section", { class: "vault-box" }, h("h3", {}, "Unlock"));
    const pin = h("input", { type: "password", inputmode: "numeric", placeholder: "Vault PIN", style: "max-width:160px" });
    const st2 = h("span", { class: "tiny" });
    const helloPcs = d.is_owner ? d.computers.filter((c) => c.hello) : [];
    box.append(h("div", { class: "row", style: "gap:8px;flex-wrap:wrap;align-items:center" },
      d.face_photos ? h("button", { class: "btn small primary", onclick: () => faceUnlock(st2) }, "Unlock with my face") : null,
      ...helloPcs.map((c) => h("button", { class: "btn small primary", onclick: async () => { st2.textContent = `Look at ${c.name}'s Windows Hello prompt…`; const r = await api("/api/vault/unlock", { method: "POST", body: { person: vaultFor, hello: c.name } }); if (r.ok) render(); else st2.textContent = r.error; } }, `Windows Hello on ${c.name}`)),
      d.has_pin ? pin : null, d.has_pin ? h("button", { class: "btn small", onclick: async () => { const r = await api("/api/vault/unlock", { method: "POST", body: { person: vaultFor, pin: pin.value } }); if (r.ok) render(); else st2.textContent = r.error; } }, "Unlock with PIN") : null, st2));
    if (!d.face_photos && !d.has_pin) box.append(h("p", { class: "tiny" }, "Set a PIN or enroll a face above first."));
    el.append(box);
    return;
  }

  // 3) entries
  const list = h("div", { class: "ct-table" });
  const form = h("div");
  const csv = h("input", { type: "file", accept: ".csv,text/csv", hidden: true, onchange: async (e) => {
    const f = e.target.files[0]; if (!f) return;
    const r = await api(`/api/vault/import?person=${encodeURIComponent(vaultFor)}`, { method: "POST", body: await f.text() }).catch((x) => ({ error: x.message }));
    toast("Imported", `${r.imported ?? 0} logins. Delete the exported CSV file now — it isn't encrypted.`); render();
  } });
  el.append(h("section", { class: "vault-box" }, h("h3", {}, `Saved logins (${d.entries.length})`),
    h("div", { class: "row", style: "gap:8px;flex-wrap:wrap" }, h("button", { class: "btn small primary", onclick: () => edit({}) }, "Add login"),
      h("button", { class: "btn small", onclick: () => csv.click(), title: "Chrome: Settings → Passwords → ⋮ → Export. Edge, Firefox, Bitwarden and 1Password exports work too." }, "Import CSV from Chrome / Edge"), csv),
    form, list));
  for (const r of d.entries) {
    const shown = h("code", { class: "pw" }, "••••••••");
    list.append(h("div", { class: "ct-row" },
      h("div", {}, h("b", {}, r.site), h("div", { class: "tiny" }, [r.username, r.url].filter(Boolean).join(" · ") || "—"), shown),
      h("div", { class: "row", style: "gap:6px;flex-wrap:wrap" },
        h("button", { class: "btn small", onclick: async () => { if (shown.dataset.on) { shown.textContent = "••••••••"; delete shown.dataset.on; return; } const s = await api("/api/vault/reveal", { method: "POST", body: { person: vaultFor, id: r.id } }); shown.textContent = s.password || "(empty)"; shown.dataset.on = 1; setTimeout(() => { shown.textContent = "••••••••"; delete shown.dataset.on; }, 20000); } }, "Show"),
        h("button", { class: "btn small", onclick: async () => { const s = await api("/api/vault/reveal", { method: "POST", body: { person: vaultFor, id: r.id } }); copyText(s.password); toast("Copied", "Clears from view in 20 s; paste it now."); } }, "Copy"),
        h("button", { class: "btn small", onclick: async () => { const s = await api("/api/vault/reveal", { method: "POST", body: { person: vaultFor, id: r.id } }); edit(s); } }, "Edit"),
        h("button", { class: "btn small danger", onclick: async () => { if (!confirm(`Delete the ${r.site} login?`)) return; await api(`/api/vault/entry/${r.id}?person=${encodeURIComponent(vaultFor)}`, { method: "DELETE" }); render(); } }, "Delete"))));
  }
  function edit(e) {
    const v = { site: e.site || "", url: e.url || "", username: e.username || "", password: e.password || "", notes: e.notes || "" };
    const pw = h("input", { type: "password", value: v.password, oninput: (x) => v.password = x.target.value, autocomplete: "new-password" });
    const inp = (k, label, ph = "") => h("div", { class: "field" }, h("label", {}, label), h("input", { value: v[k], placeholder: ph, oninput: (x) => v[k] = x.target.value }));
    form.innerHTML = "";
    form.append(h("div", { class: "ct-form" }, h("h3", {}, e.id ? `Edit ${e.site}` : "New login"),
      h("div", { class: "fields" }, inp("site", "Name", "Netflix"), inp("url", "Web address", "netflix.com"), inp("username", "Username / email"),
        h("div", { class: "field" }, h("label", {}, "Password"), pw, h("div", { class: "row", style: "gap:6px;margin-top:4px" },
          h("button", { class: "btn small", onclick: async () => { const g = await api("/api/vault/generate?length=20"); v.password = g.password; pw.value = g.password; pw.type = "text"; } }, "Generate strong"),
          h("button", { class: "btn small", onclick: () => { pw.type = pw.type === "password" ? "text" : "password"; } }, "Show")))),
      h("div", { class: "field" }, h("label", {}, "Notes (encrypted)"), h("textarea", { rows: 2, class: "field", style: "width:100%", oninput: (x) => v.notes = x.target.value }, v.notes)),
      h("div", { class: "row", style: "gap:8px;margin-top:10px" },
        h("button", { class: "btn primary small", onclick: async () => { const r = await api("/api/vault/entry", { method: "POST", body: { ...v, id: e.id, person: vaultFor } }); if (!r.ok) return toast("Couldn't save", r.error, "high"); toast("Saved", v.site); render(); } }, "Save"),
        h("button", { class: "btn small", onclick: () => { form.innerHTML = ""; } }, "Cancel"))));
  }

  async function faceUnlock(st2) {
    st2.textContent = "Starting camera…";
    const { video, stop, error, busy } = await camBox(el);
    if (busy) return;
    if (!video) { st2.textContent = error ? `${error[0]}: ${error[1]}` : "Camera unavailable."; return; }
    st2.textContent = "Hold still…";
    await new Promise((r) => setTimeout(r, 800));
    const frames = await grabFrames(video, 4, 450); stop();
    st2.textContent = "Checking…";
    const r = await api("/api/vault/unlock", { method: "POST", body: { person: vaultFor, frames } });
    if (r.ok) render(); else st2.textContent = `${r.error || "Not recognised."}${r.score != null ? ` (match ${r.score})` : ""}`;
  }
  async function enrollCam(where) {
    const { video, stop, error, busy } = await camBox(where, "Look at the camera. Edwin takes 5 pictures; turn your head slightly between them.");
    if (busy) return;
    if (!video) return toast(error?.[0] || "Camera unavailable", (error?.[1] || "") + " You can also use “Upload photos” instead.", "high");
    await new Promise((r) => setTimeout(r, 900));
    const imgs = await grabFrames(video, 5, 700); stop();
    enrollSend(imgs);
  }
  async function enrollSend(images) {
    toast("Enrolling face…", "First time downloads the face model (about 40 MB).");
    const r = await api("/api/vault/setup", { method: "POST", body: { person: vaultFor, images } });
    if (!r.ok) return toast("Couldn't enroll", r.error, "high");
    const f = r.faces || {};
    toast(`Face photos: ${f.total}`, `${f.added} added${f.problems?.length ? ` · ${f.problems.join("; ")}` : ""}`, f.added ? "normal" : "high");
    render();
  }
}
let camBusy = false;
async function camBox(where, note = "") {
  if (camBusy) return { busy: true };                    // a second click while the camera is starting
  camBusy = true;
  if (liveOn()) { stopLive(true); await new Promise((r) => setTimeout(r, 400)); }   // Edwin's Live view had the webcam
  let stream;
  try { stream = await openCamera(); } catch (ex) { camBusy = false; return { error: cameraHelp(ex) }; }
  const video = h("video", { autoplay: true, muted: true, playsinline: true, class: "verify-video" });
  const box = h("div", { class: "verify-cam inline" }, video, h("div", { class: "verify-ring" }), note ? h("p", { class: "tiny" }, note) : null);
  where.append(box);
  video.srcObject = stream; await video.play().catch(() => {});
  return { video, stop: () => { stream.getTracks().forEach((t) => t.stop()); box.remove(); camBusy = false; } };
}

// ── Remote access (Tailscale Funnel watcher) ─────────────────────
function remoteBox() {
  const line = h("p", { class: "tiny" }, "");
  const show = (t) => {
    line.innerHTML = "";
    if (!t.managed) { line.append(t.host ? "Edwin keeps Funnel on only for a Tailscale (…ts.net) Public URL." : "Set a Public URL (your Tailscale Funnel address) to use Edwin, phone calls and location from anywhere."); return; }
    const ok = t.state === "ok" || t.state === "fixed";
    line.append(h("b", { style: `color:${ok ? "var(--ice)" : "var(--gold)"}` }, ok ? "● Remote access online" : t.state === "unknown" ? "● Checking…" : "● Remote access down"),
      ok ? ` · Funnel on for ${t.host}${t.fixed_at ? ` · last switched back on ${timeAgo(t.fixed_at)}` : ""}. Edwin checks every 5 minutes and turns it back on if it drops.`
         : t.detail ? ` · ${t.detail}` : "");
  };
  api("/api/tunnel").then(show).catch(() => {});
  return h("div", {}, h("div", { class: "row", style: "align-items:center;gap:10px" }, line,
    h("button", { class: "btn small", onclick: async () => { line.textContent = "Checking…"; show(await api("/api/tunnel", { method: "POST" })); } }, "Check now")),
    fields(field("auto_funnel", "Keep Tailscale Funnel switched on automatically", "bool")));
}

// ── Use Edwin on a phone (home-screen app) ───────────────────────
function phoneAppBox() {
  const box = h("section", { class: "phone-app" }, h("h3", {}, "Use Edwin on your phone"));
  const body = h("div", {});
  box.append(body);
  (async () => {
    const l = await api("/api/app_link").catch(() => null);
    if (!l) return;
    const qr = h("div", { class: "qr", "aria-label": "QR code with your sign-in link" });
    const linkBox = h("code", { class: "secret-link" }, "•••• hidden ••••");
    let shown = false;
    const reveal = h("button", { class: "btn small", onclick: () => { shown = !shown; linkBox.textContent = shown ? l.url : "•••• hidden ••••"; reveal.textContent = shown ? "Hide" : "Show"; } }, "Show");
    body.append(
      l.https ? "" : h("p", { class: "tiny", style: "color:var(--gold)" },
        "⚠ Set the Public URL above first: your Tailscale Funnel address (https://…ts.net). Save, then reopen Settings and this code will use it. Without https your phone can't reach Edwin away from home and won't allow the microphone."),
      h("div", { class: "qr-row" }, qr, h("ol", { class: "steps" },
        h("li", {}, "Point your phone's camera at the code (or copy the link and send it to yourself)."),
        h("li", {}, "iPhone: open it in Safari → Share (□↑) → Add to Home Screen. Android: open it in Chrome → ⋮ → Add to Home screen / Install app."),
        h("li", {}, "Open Edwin from the new icon and allow the microphone. You stay signed in, so you only need this once."))),
      h("div", { class: "row", style: "gap:8px;align-items:center;flex-wrap:wrap" }, linkBox, reveal,
        h("button", { class: "btn small", onclick: () => { copyText(l.url); toast("Sign-in link copied", "Keep it private: it's the key to Edwin."); } }, "Copy link")),
      h("p", { class: "tiny" }, "This code contains your access token. Don't share screenshots of it."));
    try {
      if (!window.qrcode) await new Promise((ok, fail) => { const sc = document.createElement("script"); sc.src = "https://unpkg.com/qrcode-generator@1.4.4/qrcode.js"; sc.onload = ok; sc.onerror = fail; document.head.append(sc); });
      const q = window.qrcode(0, "M"); q.addData(l.url); q.make();
      qr.innerHTML = q.createSvgTag({ cellSize: 4, margin: 3, scalable: true });
    } catch { qr.textContent = "QR code unavailable offline — use Copy link."; }
  })();
  return box;
}

// ── Voice ────────────────────────────────────────────────────────
function voice(el, st) {
  const voices = Object.entries(st.voices || {});
  el.append(...head("Voice", "How Edwin hears and speaks. Speech recognition and voiceprints run on the Edwin machine."));
  el.append(deviceSection());
  el.append(
    h("h3", {}, "Hearing"),
    fields(
      field("stt_provider", "Speech recognition", "select", { options: [["whisper", "Whisper on the Edwin machine (private, accurate)"], ["browser", "The browser's built-in recognition (Chrome/Edge)"]], help: st.stt_available ? "Whisper is ready." : "Whisper isn't available — the HUD will use the browser's recognition." }),
      field("whisper_model", "Whisper model", "select", { options: [["tiny.en", "tiny.en — fastest"], ["base.en", "base.en — good default"], ["small.en", "small.en — more accurate"], ["medium.en", "medium.en — needs a strong CPU/GPU"], ["large-v3", "large-v3 — best, needs a GPU"]] }),
      field("whisper_device", "Run Whisper on", "select", { options: [["auto", "Automatic"], ["cpu", "CPU"], ["cuda", "NVIDIA GPU"]] }),
      field("wake_word", "Wake words", "text", { help: "Names that get his attention in wake-word mode, separated by commas (e.g. Jarvis, Hey Jarvis). His name, and each person's own name for him (People & voices), always work too." }),
      field("follow_up_seconds", "Follow-up window (seconds)", "number", { help: "After Edwin finishes speaking you can reply without the wake word for this long." }),
      field("ambient_context", "Third person in the room", "bool", { help: "Keep the last few minutes of room conversation in memory (never saved) so “Edwin, what do you think?” has context." }),
      field("ambient_minutes", "Room memory (minutes)", "number"),
    ),
    h("h3", {}, "Speaking"),
    fields(
      field("tts_provider", "Voice engine", "select", { options: [["edge", "Microsoft neural voices (free, natural)"], ["browser", "Browser voice (offline)"], ["elevenlabs", "ElevenLabs (premium)"], ["openai", "OpenAI TTS"], ["none", "Silent"]] }),
      field("tts_voice", "Voice", "select", { options: voices.map(([k, v]) => [k, v]) }),
      field("tts_rate", "Speed", "text", { help: "e.g. +6%, -10%" }), field("tts_pitch", "Pitch", "text", { help: "e.g. -2Hz" }),
      field("elevenlabs_api_key", "ElevenLabs key", "secret"), field("elevenlabs_voice_id", "ElevenLabs voice ID"),
      field("elevenlabs_model", "ElevenLabs model", "select", { options: [["eleven_flash_v2_5", "Flash v2.5 — fastest, least steady"], ["eleven_turbo_v2_5", "Turbo v2.5 — fast and steady (default)"], ["eleven_multilingual_v2", "Multilingual v2 — steadiest, a little slower"]] }),
      field("elevenlabs_stability", "ElevenLabs stability", "number", { step: 0.05, help: "0–1. Higher keeps pitch and pacing even (stops the voice rising at the end of sentences); lower is more expressive. 0.6 default; try 0.7–0.8 for a calm J.A.R.V.I.S." }),
      field("elevenlabs_style", "ElevenLabs style", "number", { step: 0.05, help: "0–1. 0 keeps the delivery even; raise it for more drama." }),
      field("openai_api_key", "OpenAI key", "secret"), field("openai_tts_voice", "OpenAI voice", "select", { options: ["onyx", "ash", "echo", "fable", "sage", "alloy", "coral", "nova", "shimmer", "ballad"] }),
    ),
    voiceFxField(),
    browserVoiceField(),
    h("div", { class: "row", style: "margin-top:12px" }, h("button", { class: "btn", onclick: preview }, "Preview voice"),
      h("span", { class: "tiny" }, "Save first to preview a newly chosen voice.")),
    h("h3", {}, "Recognising who's speaking"),
    fields(
      field("speaker_id", "Recognise voices", "bool", { help: `Engine: ${st.speaker_backend}. Train voices under People & voices.` }),
      field("speaker_threshold", "Match threshold", "number", { step: 0.01, help: "0.40 lenient · 0.50 default · 0.60 strict. Raise it if Edwin confuses people." }),
      field("speaker_adapt", "Keep voiceprints fresh from confident matches", "bool"),
      field("guests_can_use_tools", "Unrecognised voices may use tools", "bool", { help: "Off: guests can chat and ask general questions only." }),
    ),
    saveBar(),
  );
}
async function preview() {
  C.player.unlock();
  const r = await fetch("/api/tts/preview", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({}) });
  if ((r.headers.get("content-type") || "").includes("json")) { C.player.enqueueText(`Good evening. ${S().assistant_name} at your service.`); C.player.endTurn(); return; }
  const buf = await r.arrayBuffer();
  let s = ""; const b = new Uint8Array(buf);
  for (let i = 0; i < b.length; i += 0x8000) s += String.fromCharCode.apply(null, b.subarray(i, i + 0x8000));
  C.player.enqueueAudio(btoa(s)); C.player.endTurn();
}

// ── People & voices ─────────────────────────────────────────────
function people(el, st) {
  el.append(...head("People & voices", "Everyone Edwin should know. Train each person's voice so Edwin knows who's talking, greets them by name, and keeps their memories and permissions separate."));
  const list = h("div");
  if (!st.people.length) list.append(h("p", { class: "empty" }, "No one yet. Add yourself as the owner first."));
  for (const p of st.people) {
    const card = h("div", { class: "person-card" },
      h("div", {}, h("div", { class: "n" }, p.name), h("div", { class: "meta" }, `${p.role} · ${p.sample_count ? `${p.sample_count} voice samples` : "voice not trained"}${p.last_seen ? ` · heard ${timeAgo(p.last_seen)}` : ""}`),
        h("label", { class: "own-name", "data-keep-name": "" }, h("span", {}, "Calls the assistant"),
          h("input", { value: p.assistant_name || "", placeholder: st.settings.assistant_name || "Edwin", "aria-label": `What ${p.name} calls the assistant`,
            title: "Their own name for the assistant (e.g. Friday). He answers to it and uses it with them. Leave empty for the usual name.",
            onchange: async (e) => { await api("/api/people", { method: "POST", body: { name: p.name, role: p.role, assistant_name: e.target.value.trim() } }); toast("Saved", e.target.value.trim() ? `${p.name} calls the assistant ${e.target.value.trim()}.` : `${p.name} uses the usual name.`); } }))),
      h("div", { class: "row" },
        h("button", { class: "btn small", onclick: () => enroll(card, p) }, p.sample_count ? "Add samples" : "Train voice"),
        h("button", { class: "btn small", onclick: () => testVoice(card) }, "Test"),
        h("select", { "aria-label": "Role", onchange: async (e) => { await api("/api/people", { method: "POST", body: { name: p.name, role: e.target.value } }); render(); } },
          ...["owner", "member", "guest"].map((r) => h("option", { value: r, selected: p.role === r }, r))),
        h("button", { class: "btn small danger", onclick: async () => { if (confirm(`Remove ${p.name}, their voiceprint and memories?`)) { await api(`/api/people/${encodeURIComponent(p.name)}`, { method: "DELETE" }); render(); } } }, "Remove")));
    list.append(card);
  }
  const name = h("input", { placeholder: "Name", "aria-label": "Name" });
  const role = h("select", { "aria-label": "Role" }, ...["owner", "member", "guest"].map((r) => h("option", { value: r, selected: r === (st.people.length ? "member" : "owner") }, r)));
  el.append(list, h("h3", {}, "Add someone"),
    h("div", { class: "row" }, name, role, h("button", { class: "btn primary", onclick: async () => {
      if (!name.value.trim()) return;
      await api("/api/people", { method: "POST", body: { name: name.value.trim(), role: role.value } }); render();
    } }, "Add")),
    h("p", { class: "tiny" }, "Owner: full control. Member: personal memories and most tools. Guest: conversation only (unless you allow tools). Give someone an access profile (below each person) to choose exactly what they can use, let them call Edwin, and set rules."));
  accessEditors(list, st);
}

// ── Access profiles: phone numbers, PIN, how calls are verified, areas, rules ──
async function accessEditors(list, st) {
  const a = await api("/api/access").catch(() => null);
  if (!a) return;
  const byName = Object.fromEntries(a.people.map((p) => [p.name, p]));
  [...list.querySelectorAll(".person-card")].forEach((card, i) => {
    const p = st.people[i];
    if (!p) return;
    if (p.role === "owner") { card.after(ownerPhoneBox(a)); return; }
    card.after(accessBox(p, byName[p.name] || {}, a));
  });
}
function ownerPhoneBox(a) {
  return h("details", { class: "access" }, h("summary", {}, "Your phone check"),
    h("p", { class: "tiny" }, "How Edwin makes sure it's really you when you call from your mobile (Settings → Integrations → Phone calls holds your number and PIN)."),
    fields(field("owner_phone_verify", "When I call Edwin", "select", { options: [["", "PIN if I've set one, otherwise my number"], ...a.verify.map((v) => [v.id, v.label])] }),
      field("phone_voice_threshold", "Voice match needed on calls (0.30 lenient – 0.60 strict)", "number", { step: "0.01" })),
    saveBar());
}
function accessBox(p, prof, a) {
  const has = Object.keys(prof).some((k) => ["allow", "preset", "verify"].includes(k));
  const box = h("details", { class: "access", open: false });
  const sum = h("summary", {}, has ? `Access · ${(a.presets.find((x) => x.id === prof.preset) || {}).label || "Custom"} · ${prof.allow?.length || 0} areas${prof.phones?.length ? " · can call" : ""}` : "Access: not set (uses their role)");
  box.append(sum);
  const cur = { preset: prof.preset || "", allow: [...(prof.allow || [])], verify: prof.verify || "pin", rules: prof.rules || "",
    phones: (prof.phones || []).join(", "), phone_access: prof.phone_access !== false, google: [...(prof.google || [])], reminder_calls: !!prof.reminder_calls, pin: null };
  const body = h("div", {});
  box.append(body);
  const draw = () => {
    body.innerHTML = "";
    const preset = h("select", { style: "width:auto", onchange: (e) => {
      const pr = a.presets.find((x) => x.id === e.target.value);
      if (pr) { cur.preset = pr.id; cur.allow = [...pr.allow]; cur.verify = pr.verify; if (!cur.rules.trim()) cur.rules = pr.rules; draw(); }
    } }, h("option", { value: "" }, "Choose a starting point…"), ...a.presets.map((x) => h("option", { value: x.id, selected: cur.preset === x.id }, x.label)));
    const areas = h("div", { class: "areas" }, ...a.areas.map((ar) => h("label", { class: "area", title: ar.desc },
      h("input", { type: "checkbox", checked: cur.allow.includes(ar.id), onchange: (e) => { cur.allow = e.target.checked ? [...new Set([...cur.allow, ar.id])] : cur.allow.filter((x) => x !== ar.id); cur.preset = cur.preset || "custom"; } }),
      h("span", {}, h("b", {}, ar.label), h("small", {}, ar.desc)))));
    const phones = h("input", { value: cur.phones, placeholder: "+1 919 555 0100, +1 919 555 0111", oninput: (e) => cur.phones = e.target.value });
    const pin = h("input", { type: "password", inputmode: "numeric", autocomplete: "off", placeholder: prof.has_pin ? "PIN set — type to change" : "4–10 digits", oninput: (e) => cur.pin = e.target.value });
    const verify = h("select", { onchange: (e) => cur.verify = e.target.value }, ...a.verify.map((v) => h("option", { value: v.id, selected: cur.verify === v.id }, v.label)));
    const rules = h("textarea", { rows: 3, class: "field", placeholder: "e.g. Work topics only. Don't discuss pay or my personal life. Only use the AP email account.", oninput: (e) => cur.rules = e.target.value });
    rules.value = cur.rules;
    const google = a.google.length > 1 ? h("div", { class: "row", style: "gap:12px;flex-wrap:wrap" }, h("span", { class: "tiny" }, "Google accounts they may use (none ticked = all):"),
      ...a.google.map((g) => h("label", { class: "switch" }, h("input", { type: "checkbox", checked: cur.google.includes(g), onchange: (e) => { cur.google = e.target.checked ? [...cur.google, g] : cur.google.filter((x) => x !== g); } }), g))) : "";
    body.append(
      h("div", { class: "row", style: "gap:10px;align-items:center" }, h("span", { class: "tiny" }, "Preset"), preset),
      h("p", { class: "tiny" }, "What they can use (hover for details). Settings, people, plugins and updates are always yours only."), areas, google,
      h("h4", {}, "Calling Edwin"),
      h("div", { class: "fields" },
        h("div", { class: "field" }, h("label", {}, "Their phone numbers"), phones, h("small", { class: "help" }, "Calls from these numbers are recognised as them.")),
        h("div", { class: "field" }, h("label", {}, "Their PIN"), pin, h("small", { class: "help" }, "Lets them prove it's them — also from a number Edwin doesn't know.")),
        h("div", { class: "field" }, h("label", {}, "How a call proves it's them"), verify, h("small", { class: "help" }, "Voice needs their voice trained above. Phone lines are lower quality than a mic, so “Voice, or PIN” is the safest voice option."))),
      h("div", { class: "row", style: "gap:16px;flex-wrap:wrap" },
        h("label", { class: "switch" }, h("input", { type: "checkbox", checked: cur.phone_access, onchange: (e) => cur.phone_access = e.target.checked }), "Can call Edwin"),
        h("label", { class: "switch" }, h("input", { type: "checkbox", checked: cur.reminder_calls, onchange: (e) => cur.reminder_calls = e.target.checked }), "Ring their phone for their reminders")),
      h("h4", {}, "Your rules for Edwin about them"), rules,
      h("div", { class: "row", style: "margin-top:10px;gap:8px" },
        h("button", { class: "btn primary small", onclick: async () => {
          const body = { ...cur, preset: cur.preset || "custom", apply_preset: false };
          if (cur.pin === null || cur.pin === "") delete body.pin;
          const r = await api(`/api/access/${encodeURIComponent(p.name)}`, { method: "POST", body });
          if (!r.ok) return toast("Couldn't save", r.error, "high");
          toast("Access saved", `${p.name}: ${r.profile.allow.length} areas${r.profile.has_pin ? ", PIN set" : ""}.`); render();
        } }, "Save access"),
        has ? h("button", { class: "btn small", onclick: async () => { if (!confirm(`Remove ${p.name}'s access profile? They go back to plain "${p.role}" permissions.`)) return; await api(`/api/access/${encodeURIComponent(p.name)}`, { method: "POST", body: { clear: true } }); render(); } }, "Remove profile") : null,
        prof.has_pin ? h("button", { class: "btn small", onclick: async () => { await api(`/api/access/${encodeURIComponent(p.name)}`, { method: "POST", body: { pin: "" } }); toast("PIN removed"); render(); } }, "Remove PIN") : null),
      a.phone_ready ? h("p", { class: "tiny" }, `They call Edwin on ${a.edwin_number}.`) : h("p", { class: "tiny" }, "Set up the phone line (Integrations → Phone calls) so they can call."));
  };
  draw();
  return box;
}
async function enroll(card, p) {
  $$(".enroll").forEach((e) => e.remove());
  const phrases = C.state.enroll_phrases;
  let i = 0;
  const prog = h("div", { class: "progress" }, ...phrases.map(() => h("i")));
  const phrase = h("p", { class: "phrase" });
  const status = h("p", { class: "tiny" });
  const go = h("button", { class: "btn primary" }, "Record");
  const box = h("div", { class: "enroll" }, h("b", {}, `Training ${p.name}'s voice`),
    h("p", { class: "tiny" }, "Read each line naturally, about arm's length from the mic. Six short takes; more helps later."), prog, phrase, h("div", { class: "row" }, go, h("button", { class: "btn", onclick: () => { box.remove(); render(); } }, "Done")), status);
  card.after(box);
  const show = () => { phrase.textContent = `“${phrases[i % phrases.length]}”`; [...prog.children].forEach((x, k) => x.className = k < i ? "done" : k === i ? "now" : ""); };
  show();
  go.onclick = async () => {
    try { await C.mic.start(); } catch { status.textContent = "Microphone blocked — allow it in the browser."; return; }
    go.disabled = true; go.textContent = "Recording…";
    const pcm = await C.mic.record(4.5);
    go.textContent = "Analysing…";
    const r = await api(`/api/people/${encodeURIComponent(p.name)}/enroll`, { method: "POST", body: { pcm16: pcm } });
    go.disabled = false; go.textContent = "Record";
    if (!r.ok) { status.textContent = r.error; return; }
    let note = `Saved (${r.samples} samples, engine ${r.backend}).`;
    if (r.consistency != null && r.consistency < 0.45) note += " That take sounded different from the earlier ones — if someone else spoke, use Reset voice.";
    if (r.closest_other > 0.7) note += " This voice is close to another person's; a few more samples will help.";
    status.textContent = note;
    i++; show();
    if (i >= phrases.length) { phrase.textContent = "All set. Edwin knows this voice now."; go.textContent = "Record another"; }
  };
  box.append(h("button", { class: "link", onclick: async () => { await api(`/api/people/${encodeURIComponent(p.name)}/reset_voice`, { method: "POST" }); status.textContent = "Voiceprint cleared."; } }, "Reset voice"));
}
async function testVoice(card) {
  try { await C.mic.start(); } catch { toast("Microphone blocked"); return; }
  toast("Speak now", "Say a sentence or two…", "normal", 4000);
  const pcm = await C.mic.record(4);
  const r = await api("/api/voice/identify", { method: "POST", body: { pcm16: pcm } });
  const scores = Object.entries(r.scores || {}).sort((a, b) => b[1] - a[1]).map(([n, s]) => `${n}: ${Math.round(s * 100)}%`).join(", ");
  toast(r.role === "guest" ? "Not recognised" : `That's ${r.name}`, scores ? `Scores — ${scores}` : r.mode, r.role === "guest" ? "high" : "normal", 9000);
}

// ── Presence ─────────────────────────────────────────────────────
async function presence(el, st) {
  const d = await api("/api/presence");
  const units = S().units;
  const toDisp = (m) => units === "imperial" ? (m >= 1609 ? `${(m / 1609.34).toFixed(2)} mi` : `${Math.round(m * 3.281)} ft`) : (m >= 1000 ? `${(m / 1000).toFixed(2)} km` : `${m} m`);
  el.append(...head("Presence", "Edwin knows where your phones are: GPS distance from home, Wi-Fi at home, and Bluetooth distance to this computer. Zones you define trigger greetings, protocols and reminders."));
  if (d.link_problem) el.append(h("div", { class: "integ", style: "border-color:var(--warn,#ffb547)" },
    h("p", {}, "⚠ ", d.link_problem),
    h("p", { class: "tiny" }, "Other devices still need the access token to use Edwin, so this is safe. When Windows asks, allow Python on Private networks."),
    h("button", { class: "btn primary small", onclick: async () => {
      await api("/api/settings", { method: "POST", body: { host: "0.0.0.0" } });
      await api("/api/shutdown", { method: "POST" });
      toast("Restarting Edwin…", "Reopen him from the tray icon in a few seconds; the phone links will then use this computer's network address.");
    } }, "Let phones connect")));
  for (const dev of d.devices) el.append(deviceCard(dev, d.public_url, toDisp, units));
  const name = h("input", { placeholder: "e.g. My iPhone" });
  const kind = h("select", {}, ...["iphone", "android", "watch", "tag", "other"].map((k) => h("option", { value: k }, k)));
  const owner = h("select", {}, h("option", { value: "" }, "Owner"), ...st.people.map((p) => h("option", { value: p.name }, p.name)));
  el.append(h("h3", {}, "Add a phone"), h("div", { class: "row" }, name, kind, owner,
    h("button", { class: "btn primary", onclick: async () => { if (!name.value.trim()) return; await api("/api/presence/devices", { method: "POST", body: { name: name.value.trim(), kind: kind.value, owner: owner.value } }); render(); } }, "Add")));
  // this device's location
  const keySel = h("select", {}, h("option", { value: "" }, "This browser isn't a tracked phone"), ...d.devices.map((x) => h("option", { value: x.webhook_key, selected: C.LS.get("deviceKey", "") === x.webhook_key }, x.name)));
  el.append(h("h3", {}, "Share this phone's location while the HUD is open"),
    h("p", { class: "tiny" }, "Optional extra source: when Edwin's HUD is open on your phone, it can report location directly (only while open)."),
    h("div", { class: "row" }, keySel, h("label", { class: "switch" }, h("input", { type: "checkbox", checked: C.LS.get("shareLocation", false), onchange: (e) => { C.LS.set("shareLocation", e.target.checked); C.LS.set("deviceKey", keySel.value); toast("Saved", "Reload the HUD to apply."); } }), "Share")));
  el.append(h("h3", {}, "Scanning"), fields(
    field("presence_lan_scan", "Wi-Fi presence (ping phones on the home network)", "bool"),
    field("presence_ble_scan", "Bluetooth distance (needs Bluetooth on the Edwin machine or a node)", "bool"),
    field("presence_interval", "Scan every (seconds)", "number"), field("away_after_minutes", "Count as away after unseen for (minutes)", "number")),
    h("div", { class: "row", style: "margin-top:12px" }, h("button", { class: "btn", onclick: () => bleScan(el) }, "Find Bluetooth devices nearby")),
    h("h3", {}, "Places & location history"),
    h("p", { class: "tiny" }, "Named places get arrive/leave alerts and appear on the map and in “Where was I yesterday?”. One per line: Name = address, radius in metres — or Name = latitude, longitude, radius. Example: Work = 400 Fayetteville St, Raleigh NC, 150. You can also say “Edwin, save this spot as the gym.”"),
    fields(
      field("places", "Named places", "list"),
      field("location_tracking", "Keep a location history (GPS fixes from tracked phones)", "bool"),
      field("location_history_days", "Keep history for (days)", "number"),
      field("place_alerts", "Notify me when someone arrives at or leaves a place", "bool")),
    h("div", { class: "row", style: "margin-top:8px" }, h("button", { class: "btn small danger", onclick: async () => {
      if (!confirm("Delete all saved location history? Current positions stay.")) return;
      await api("/api/locations", { method: "DELETE" }); toast("Location history deleted");
    } }, "Delete location history")),
    saveBar());
}
function deviceCard(dev, base, toDisp, units) {
  const url = `${base}/api/presence/${dev.webhook_key}`;
  const zones = dev.zones;
  const st = dev.state || {};
  const card = h("div", { class: "integ" });
  const maxR = Math.max(...zones.map((z) => z.max_m), 10);
  // rings visual (log scale)
  const scale = (m) => 18 + (Math.log10(1 + m) / Math.log10(1 + maxR)) * 172;
  let svg = `<svg class="zones-viz" viewBox="0 0 400 400" role="img" aria-label="Zones for ${esc(dev.name)}">`;
  for (const z of [...zones].sort((a, b) => b.max_m - a.max_m)) svg += `<circle class="ring" cx="200" cy="200" r="${scale(z.max_m)}"/><text x="200" y="${200 - scale(z.max_m) - 4}" text-anchor="middle">${esc(z.name)} · ${toDisp(z.max_m)}</text>`;
  svg += `<circle class="you" cx="200" cy="200" r="6"/>`;
  if (st.distance_m != null) svg += `<circle class="dev" cx="${200 + Math.min(scale(st.distance_m), 196) * 0.7071}" cy="${200 + Math.min(scale(st.distance_m), 196) * 0.7071}" r="7"><title>${esc(dev.name)}</title></circle>`;
  svg += `</svg>`;
  const zoneRows = zones.map((z, i) => h("tr", {},
    h("td", {}, inputCell(z, "name")),
    h("td", {}, h("input", { type: "number", value: units === "imperial" ? Math.round(z.max_m * 3.281) : z.max_m, style: "width:90px", oninput: (e) => z.max_m = units === "imperial" ? Number(e.target.value) / 3.281 : Number(e.target.value) }), units === "imperial" ? " ft" : " m"),
    h("td", {}, selectCell(z, "source", ["any", "ble", "lan", "gps"])),
    h("td", {}, inputCell(z, "on_enter")), h("td", {}, inputCell(z, "on_exit")),
    h("td", {}, h("button", { class: "link", onclick: () => { zones.splice(i, 1); saveZones(dev, zones); } }, "Remove"))));
  card.append(
    h("div", { class: "integ-name" }, dev.name, h("span", { class: `pill ${["desk", "room", "home"].includes(dev.zone) ? "on" : ""}` }, dev.zone), h("span", { class: "tiny" }, dev.summary)),
    h("div", { class: "integ-meta" }, `${dev.kind} · owner ${dev.owner || "owner"}`),
    h("details", { open: true },
      h("summary", {}, "Zones, sources & phone setup"),
      h("div", { html: svg }),
      h("table", { class: "list-table" }, h("thead", {}, h("tr", {}, ...["Zone", "Within", "Source", "On arrive", "On leave", ""].map((x) => h("th", {}, x)))), h("tbody", {}, ...zoneRows)),
      h("p", { class: "tiny" }, "Actions: greet · protocol:<name> · notify · say:<text> · lock · none. Sources: gps (phone location), lan (Wi-Fi), ble (Bluetooth), any."),
      h("div", { class: "row", style: "margin-top:8px" },
        h("button", { class: "btn small", onclick: () => { zones.push({ name: "new zone", max_m: 10, source: "any", on_enter: "none", on_exit: "none", cooldown_min: 30 }); saveZones(dev, zones); } }, "Add zone"),
        h("button", { class: "btn small primary", onclick: () => saveZones(dev, zones) }, "Save zones")),
      h("h3", {}, "Wi-Fi & Bluetooth identity"),
      fieldsInline(dev),
      h("h3", {}, "This phone's private location link"),
      h("div", { class: "copy" }, h("code", {}, url), h("button", { class: "btn small", onclick: () => copyText(url) }, "Copy")),
      h("p", { class: "tiny" }, "This private link is the key — anyone with it can report this phone's location, so keep it to yourself."),
      h("h3", {}, "Track anywhere in the world (OwnTracks)"),
      ownTracksSteps(url, dev, st),
      h("h3", {}, "Or: home arrive/leave only (Shortcuts / MacroDroid)"),
      dev.kind === "android" ? androidSteps(url) : iphoneSteps(url),
      h("div", { class: "row", style: "margin-top:10px" },
        h("button", { class: "btn small", onclick: async () => { const r = await api(`/api/presence/devices/${encodeURIComponent(dev.name)}/calibrate`, { method: "POST" }); toast(r.ok ? "Calibrated" : "Calibration failed", r.ok ? `1 m signal strength: ${r.tx_power} dBm` : r.error, r.ok ? "normal" : "high"); } }, "Calibrate Bluetooth (hold phone 3 ft away)"),
        h("button", { class: "btn small danger", onclick: async () => { if (confirm(`Remove ${dev.name}?`)) { await api(`/api/presence/devices/${encodeURIComponent(dev.name)}`, { method: "DELETE" }); render(); } } }, "Remove device"))));
  return card;
}
const inputCell = (z, k) => h("input", { value: z[k] ?? "", style: "min-width:90px", oninput: (e) => z[k] = e.target.value });
const selectCell = (z, k, opts) => h("select", { onchange: (e) => z[k] = e.target.value }, ...opts.map((o) => h("option", { value: o, selected: z[k] === o }, o)));
async function saveZones(dev, zones) { await api("/api/presence/devices", { method: "POST", body: { name: dev.name, zones } }); toast("Zones saved"); render(); }
function fieldsInline(dev) {
  const lan = h("input", { value: dev.lan_host || "", placeholder: "192.168.1.42 or phone hostname or MAC" });
  const bid = h("input", { value: dev.ble_id || "", placeholder: "Bluetooth address or iBeacon UUID" });
  const bname = h("input", { value: dev.ble_name || "", placeholder: "Bluetooth name (e.g. Pixel 8)" });
  return h("div", {}, h("div", { class: "fields" },
    h("div", { class: "field" }, h("label", {}, "Wi-Fi address"), lan, h("div", { class: "help" }, "Give the phone a reserved IP in your router, and turn off ‘private/rotating address’ for your home Wi-Fi on the phone.")),
    h("div", { class: "field" }, h("label", {}, "Bluetooth ID"), bid,
      dev.kind === "iphone" ? h("div", { class: "help" }, "iPhones broadcast a random address that changes every few minutes, so the Bluetooth address from the iPhone's settings never matches. Leave this blank and use the name, paired to this computer — or rely on Wi-Fi + GPS.") : ""),
    h("div", { class: "field" }, h("label", {}, "…or Bluetooth name"), bname)),
    h("button", { class: "btn small", style: "margin-top:8px", onclick: async () => { await api("/api/presence/devices", { method: "POST", body: { name: dev.name, lan_host: lan.value.trim(), ble_id: bid.value.trim(), ble_name: bname.value.trim() } }); toast("Saved"); } }, "Save identity"));
}
function ownTracksSteps(url, dev, st) {
  const https = url.startsWith("https://");
  const last = st.loc_ts ? `Last fix ${timeAgo(st.loc_ts)}: ${[st.place, st.street, st.city].filter(Boolean).join(", ") || `${st.lat?.toFixed(4)}, ${st.lon?.toFixed(4)}`}${st.batt != null ? ` · battery ${Math.round(st.batt)}%` : ""}` : "No location received yet.";
  const ios = dev.kind !== "android";
  return h("div", {},
    h("p", { class: "tiny" }, "Like Life360, but private: the free OwnTracks app sends this phone's location straight to Edwin from anywhere, with no account and no third party. ", h("b", {}, last)),
    https ? null : h("p", { class: "tiny", style: "color:var(--gold)" }, "⚠ This link only works on your home network. For tracking anywhere, set a Public URL (https) in Settings → General — Tailscale Funnel or Cloudflare Tunnel, as in the phone-calls guide."),
    h("ol", { class: "steps" },
      h("li", {}, `Install OwnTracks from the ${ios ? "App Store" : "Play Store"} (free).`),
      ios ? h("li", {}, "Open it → tap (i) → Settings → Mode: HTTP. URL: the link above. Leave user/password empty (the link is the key). Device ID: a short name, Tracker ID: two letters.")
          : h("li", {}, "Open it → ☰ → Preferences → Connection → Mode: HTTP → Host: the link above. Identification: leave username/password empty, set Device ID and Tracker ID."),
      ios ? h("li", {}, "Allow location access ‘Always’ and keep Precise Location on (iPhone Settings → OwnTracks → Location). Leave Background App Refresh on.")
          : h("li", {}, "Allow location ‘All the time’ and Precise. Phone Settings → Apps → OwnTracks → Battery → Unrestricted, so Android doesn't stop it."),
      h("li", {}, ios ? "Back on the map screen, tap the mode button and choose Significant changes: battery-friendly, updates roughly every 500 m or few minutes. Move gives live tracking but uses more battery."
                      : "On the map screen choose the Significant monitoring mode (battery-friendly). Move mode tracks continuously."),
      h("li", {}, "Tap the publish (↑) button once. This card shows the place within a few seconds, and the HUD map appears.")),
    frequencyBox(dev, ios),
    guideDetails("location", "Full guide: places, privacy, troubleshooting"));
}
const LEVELS = [
  ["", "The app's own setting", "Edwin doesn't change anything."],
  ["saver", "Battery saver", "About every 500 m or few minutes while moving (1–3% battery a day)."],
  ["balanced", "Balanced", "About every 100 m or 2 minutes while moving (roughly 5–10% a day)."],
  ["live", "Live", "About every 25 m or 30 seconds, like Life360's driving mode. Heavy on battery: best while charging or on a trip."],
];
function frequencyBox(dev, ios) {
  const desc = h("p", { class: "tiny" });
  const until = h("span", { class: "tiny" });
  const showDesc = () => { desc.textContent = (LEVELS.find((l) => l[0] === sel.value) || LEVELS[0])[2]; };
  const sel = h("select", { onchange: showDesc, style: "width:auto" }, ...LEVELS.map(([v, l]) => h("option", { value: v }, l)));
  const mins = h("select", { style: "width:auto" }, h("option", { value: "" }, "until I change it"), h("option", { value: "30" }, "for 30 minutes"),
    h("option", { value: "60" }, "for 1 hour"), h("option", { value: "180" }, "for 3 hours"), h("option", { value: "720" }, "for 12 hours"));
  api(`/api/locations`).then((d) => {
    const me = (d.devices || []).find((x) => x.name === dev.name);
    sel.value = me?.level || ""; showDesc();
    if (me?.level_until) until.textContent = ` · until ${new Date(me.level_until * 1000).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })}`;
  }).catch(showDesc);
  return h("div", {},
    h("h4", {}, "How often it updates"),
    h("div", { class: "row", style: "gap:8px;align-items:center;flex-wrap:wrap" }, sel, mins,
      h("button", { class: "btn small primary", onclick: async () => {
        const r = await api("/api/locations/frequency", { method: "POST", body: { device: dev.name, level: sel.value, minutes: mins.value ? Number(mins.value) : null } });
        if (!r.ok) return toast("Couldn't change it", r.error, "high");
        toast("Update rate saved", "The phone picks it up the next time it checks in.");
      } }, "Apply"),
      h("button", { class: "btn small", onclick: async () => { await api("/api/locations/request", { method: "POST", body: { device: dev.name } }); toast("Fresh location requested", "It arrives the next time the phone checks in."); } }, "Ask for a fresh location"), until),
    desc,
    h("p", { class: "tiny" }, "Edwin sends the new setting to OwnTracks when the phone next checks in. Allow it once in the app: ",
      ios ? "OwnTracks → (i) → Settings → turn on cmd and Remote configuration (shown in Expert mode)."
          : "OwnTracks → Preferences → Advanced → allow remote commands / remote configuration."),
    h("details", {}, h("summary", {}, "Or set it by hand in the app"),
      ios ? h("ol", { class: "steps" },
        h("li", {}, "Frequent updates: on the OwnTracks map tap the mode button and choose Move. It reports every 100 m or 5 minutes by default."),
        h("li", {}, "Faster still: iPhone Settings app → OwnTracks → set locatorInterval (seconds, e.g. 30) and locatorDisplacement (metres, e.g. 25)."),
        h("li", {}, "Battery tip: Move mode uses GPS constantly. Use it while driving or charging, and switch back to Significant changes afterwards."))
        : h("ol", { class: "steps" },
        h("li", {}, "Frequent updates: on the map choose Move mode. It takes a GPS fix every 10 seconds by default."),
        h("li", {}, "Gentler: stay in Significant mode and lower Preferences → Advanced → Locator interval (e.g. 2 minutes) and Locator displacement (e.g. 100 m)."),
        h("li", {}, "Keep OwnTracks' battery setting on Unrestricted, or Android will slow it down regardless."))));
}
function guideDetails(id, label) {
  const box = h("div", { class: "guide" });
  return h("details", { ontoggle: (e) => { if (e.target.open && !box.dataset.loaded) api(`/api/guides/${id}`).then((g) => { box.innerHTML = md(g.markdown); box.dataset.loaded = 1; }).catch(() => box.textContent = "Guide unavailable."); } },
    h("summary", {}, label), box);
}
function iphoneSteps(url) {
  return h("ol", { class: "steps" },
    h("li", {}, "Open the Shortcuts app → Automation → New Automation → Arrive. Choose your home address, Any Time, and Run Immediately."),
    h("li", {}, "Add action Get Current Location, then Get Contents of URL. URL: the link above. Method: POST. Request Body: JSON with keys lat = Current Location's Latitude, lon = Longitude, event = arrive."),
    h("li", {}, "Repeat with a Leave automation (event = leave)."),
    h("li", {}, "Optional distance rings (e.g. 3 miles out): add another Arrive automation using a larger radius on the map and event = update with the location."),
    h("li", {}, "Optional: Personal Automation → Time of Day every 15 min → same POST (event = update) for continuous distance."));
}
function androidSteps(url) {
  return h("ol", { class: "steps" },
    h("li", {}, "Install MacroDroid (free) → Add Macro → Trigger: Location → Geofence → draw a circle on home (Enter)."),
    h("li", {}, "Action: Web Interactions → HTTP Request → POST to the link above with body: {\"lat\":\"[lat]\",\"lon\":\"[lon]\",\"event\":\"arrive\"} (use the location magic text)."),
    h("li", {}, "Make a second macro for Exit (event = leave)."),
    h("li", {}, "For live distance, add a macro with trigger Regular Interval (15 min) → Get Location → same HTTP request with event = update."),
    h("li", {}, "Tasker and Home Assistant Companion can do the same — any app that can send an HTTP request works."));
}
async function bleScan(el) {
  toast("Scanning Bluetooth…", "About 6 seconds.");
  const r = await api("/api/presence/ble_scan?seconds=6");
  if (!r.available) return toast("Bluetooth unavailable", r.error, "high", 10000);
  const tbl = h("table", { class: "list-table" }, h("tr", {}, h("th", {}, "Name"), h("th", {}, "Address / iBeacon"), h("th", {}, "Signal")),
    ...r.devices.slice(0, 30).map((x) => h("tr", {}, h("td", {}, x.name || "—"), h("td", {}, x.ibeacon || x.address), h("td", {}, `${x.rssi} dBm`))));
  el.append(h("h3", {}, "Nearby Bluetooth devices"), h("p", { class: "tiny" }, "Strongest first. Hold your phone next to the computer and look for the strongest signal; copy its name or address into the device's Bluetooth fields."), tbl);
}

// ── Integrations ─────────────────────────────────────────────────
function integrations(el, st) {
  el.append(...head("Integrations", "Every plug-in Edwin can use. Each one can be switched on or off here, from the command line (edwin integrations enable <name>), or by asking Edwin."));
  const groups = {};
  for (const i of st.integrations) (groups[i.category] ||= []).push(i);
  for (const [cat, items] of Object.entries(groups)) {
    const g = h("div", { class: "integ-group" }, h("h3", {}, cat));
    for (const i of items) g.append(integCard(i, st));
    el.append(g);
  }
}
function integCard(i, st) {
  const pill = i.enabled ? h("span", { class: "pill on" }, "On") : i.switched_on ? h("span", { class: "pill needs" }, "Needs setup") : h("span", { class: "pill" }, "Off");
  const toggle = h("label", { class: "switch" }, h("input", { type: "checkbox", checked: i.switched_on, "aria-label": `Enable ${i.name}`, onchange: async (e) => {
    await api(`/api/integrations/${i.id}`, { method: "POST", body: { enabled: e.target.checked } }); render();
  } }));
  const local = {};
  const flds = h("div", { class: "fields" });
  for (const f of i.fields) {
    if (f.type === "categories" || f.type === "apikeys" || f.type.startsWith("apikey:")) continue;
    if (f.type === "discordagents") {
      const ta = h("textarea", { class: "field", rows: 3, placeholder: "123456789012345678 = Forge\n234567890123456789 = Ledger", oninput: (e) => {
        const m = {}; for (const line of e.target.value.split("\n")) { const [id, ...n] = line.split("="); if (id?.trim() && n.join("=").trim()) m[id.trim().replace(/[^0-9]/g, "")] = n.join("=").trim(); }
        local[f.key] = m; } });
      ta.value = Object.entries(st.settings[f.key] || {}).map(([k, v]) => `${k} = ${v}`).join("\n");
      flds.append(h("div", { class: "field", style: "grid-column:1/-1" }, h("label", {}, f.label), ta,
        h("div", { class: "help" }, "Channel ID = agent name (or Edwin). That agent answers every message in that channel, no trigger needed — e.g. a #coding channel for Forge. Get an ID: Developer Mode on, then right-click the channel → Copy Channel ID. Elsewhere, start a message with an agent's name: “Forge - …”.")));
      continue;
    }
    if (f.type === "discordusers") {
      const ta = h("textarea", { class: "field", rows: 3, placeholder: "123456789012345678 = Sam\n234567890123456789 = Alex", oninput: (e) => {
        const m = {}; for (const line of e.target.value.split("\n")) { const [id, ...n] = line.split("="); if (id?.trim() && n.join("=").trim()) m[id.trim()] = n.join("=").trim(); }
        local[f.key] = m; } });
      ta.value = Object.entries(st.settings[f.key] || {}).map(([k, v]) => `${k} = ${v}`).join("\n");
      flds.append(h("div", { class: "field", style: "grid-column:1/-1" }, h("label", {}, f.label), ta,
        h("div", { class: "help" }, "Discord user ID = the person's name in Edwin (People & voices). Get an ID: Discord → Settings → Advanced → Developer Mode on, then right-click a user → Copy User ID.")));
      continue;
    }
    const cur = st.settings[f.key];
    const w = h("div", { class: "field" });
    if (f.type === "bool") w.append(h("label", { class: "switch" }, h("input", { type: "checkbox", checked: !!cur, onchange: (e) => local[f.key] = e.target.checked }), f.label));
    else {
      w.append(h("label", {}, f.label));
      if (f.type === "select") w.append(h("select", { onchange: (e) => local[f.key] = e.target.value }, ...f.options.map((o) => h("option", { value: o, selected: cur === o }, o))));
      else if (f.type === "list") { const ta = h("textarea", { class: "field", rows: 3, oninput: (e) => local[f.key] = e.target.value.split("\n").map((x) => x.trim()).filter(Boolean) }); ta.value = (cur || []).join("\n"); w.append(ta); }
      else if (f.type === "secret") w.append(h("input", { type: "password", autocomplete: "off", placeholder: cur ? "Saved — type to replace" : "Not set", oninput: (e) => local[f.key] = e.target.value }));
      else if (f.type === "number") w.append(h("input", { type: "number", value: cur ?? "", oninput: (e) => local[f.key] = Number(e.target.value) }));
      else w.append(h("input", { type: "text", value: cur ?? "", oninput: (e) => local[f.key] = e.target.value }));
    }
    if (f.help) w.append(h("div", { class: "help" }, f.help));
    flds.append(w);
  }
  const guideBox = h("div", { class: "setup guide" }, "Loading the guide…");
  const guide = h("details", { ontoggle: (e) => { if (e.target.open && !guideBox.dataset.loaded) api(`/api/guides/${i.id}`).then((g) => { guideBox.innerHTML = md(g.markdown); guideBox.dataset.loaded = 1; }).catch(() => guideBox.textContent = i.setup); } }, h("summary", {}, "Full setup guide"), guideBox);
  const details = h("details", {}, h("summary", {}, "Setup & settings"), i.setup ? h("div", { class: "setup", html: md(i.setup) }) : null);
  if (flds.children.length) details.append(flds, h("button", { class: "btn small primary", style: "margin-top:10px", onclick: async () => {
    await api(`/api/integrations/${i.id}`, { method: "POST", body: { fields: local } }); toast(`${i.name} saved`); render();
  } }, "Save"));
  if (i.id === "github" || i.id === "ntfy") {
    const out = h("p", { class: "tiny", style: "margin-top:8px" });
    details.append(h("button", { class: "btn small", style: "margin-top:8px", onclick: async () => {
      out.textContent = "Checking…";
      const r = await api(`/api/integrations/${i.id}/test`, { method: "POST" });
      out.textContent = r.message + (r.repos?.length ? ` First few: ${r.repos.slice(0, 6).join(", ")}` : "");
      out.style.color = r.ok ? "var(--ok)" : "var(--alert)"; } }, "Test"), out);
  }
  if (i.id === "google") {
    const box = h("div", { class: "field", style: "margin-top:10px" },
      h("label", {}, "Authorized redirect URIs — your Google Cloud OAuth client must list each of these exactly"));
    details.append(box);
    api("/api/oauth/google/redirects").then((d) => {
      for (const u of d.uris) box.append(h("div", { class: "row", style: "gap:8px;margin-top:4px" },
        h("input", { value: u, readonly: true, style: "flex:1;min-width:0" }),
        h("button", { class: "btn small", onclick: () => copyText(u) }, "Copy")));
      box.append(h("div", { class: "help" }, "Google Cloud console → Google Auth Platform → Clients → your client → Authorized redirect URIs → + Add URI, paste, Save (it can take a few minutes to apply). Seeing “Error 400: redirect_uri_mismatch” means one of these is missing or differs (http vs https, port, a trailing slash)."));
    }).catch(() => {});
    details.append(googleAccounts(st.oauth.google_accounts || []));
  }
  if (i.id === "phone") details.append(phoneBox());
  if (i.id === "quickbooks") details.append(oauthBox("quickbooks", st.oauth.quickbooks, "Connect QuickBooks"), qbManual());
  if (i.id === "discord_bot") details.append(h("div", { class: "setup" }, h("b", {}, "Status: "), st.discord?.status || "off",
    st.discord?.invite ? h("div", { style: "margin-top:6px" }, h("a", { class: "btn small primary", href: st.discord.invite, target: "_blank", rel: "noopener" }, "Add Edwin to a server")) : null));
  if (i.id === "public_apis") details.append(h("p", { class: "tiny" }, "Manage categories and API keys in the API catalogue tab."));
  return h("div", { class: "integ" },
    h("div", { class: "integ-name" }, i.name, pill), toggle,
    h("div", { class: "integ-desc" }, i.description),
    h("div", { class: "integ-meta" }, `Cost: ${i.cost}${i.hint ? ` · Try: ${i.hint}` : ""}`),
    details, guide);
}
// Phone calls: the incoming-call address to paste into SignalWire/Twilio, status, test call
function phoneBox() {
  const box = h("div", { class: "setup", style: "margin-top:12px" }, h("b", {}, "Phone line"));
  api("/api/phone").then((p) => {
    if (p.missing) box.append(h("p", { class: "tiny" }, "⚠ " + p.missing));
    else box.append(h("p", { class: "tiny" }, "✓ Ready to make and take calls."));
    if (p.incoming_url) {
      const inp = h("input", { value: p.incoming_url, readonly: true, style: "width:100%" });
      box.append(h("div", { class: "field" }, h("label", {}, "Incoming call address — paste into your number's “a call comes in” webhook (POST)"), inp,
        h("button", { class: "btn small", style: "margin-top:6px", onclick: () => copyText(p.incoming_url) }, "Copy")));
    }
    if (p.sms_url) {
      const inp = h("input", { value: p.sms_url, readonly: true, style: "width:100%" });
      box.append(h("div", { class: "field" }, h("label", {}, "Text message address — paste into the number's “a message comes in” webhook (POST)"), inp,
        h("button", { class: "btn small", style: "margin-top:6px", onclick: () => copyText(p.sms_url) }, "Copy"),
        h("div", { class: "help" }, "US numbers: texts to US phones are only delivered after A2P 10DLC registration (Twilio console → Messaging → Regulatory compliance; the Sole Proprietor option is quickest).")));
    }
    if (p.blocked?.length) box.append(h("div", { class: "field" }, h("label", {}, "Blocked numbers"),
      ...p.blocked.map((n) => h("div", { class: "row", style: "gap:8px" }, h("span", {}, n), h("button", { class: "link", onclick: async () => { await api("/api/phone", { method: "POST", body: { action: "unblock", number: n } }); render(); } }, "Unblock")))));
    if (p.notes?.length) box.append(h("details", {}, h("summary", {}, `Call notes (${p.notes.length})`),
      ...p.notes.map((n) => h("div", { class: "note-row" }, h("b", {}, `${new Date(n.ts * 1000).toLocaleString()} · ${n.name || n.number}`),
        h("span", { class: "tiny" }, ` ${n.direction} · ${n.outcome}${n.language ? " · " + n.language : ""}`),
        n.summary ? h("p", {}, n.summary) : null, n.actions.length ? h("ul", {}, ...n.actions.map((x) => h("li", {}, x))) : null))));
    if (p.texts?.length) box.append(h("details", {}, h("summary", {}, `Recent texts (${p.texts.length})`),
      ...p.texts.map((t) => h("p", { class: "tiny" }, `${new Date(t.ts * 1000).toLocaleString()} ${t.direction === "in" ? "←" : "→"} ${t.number}${t.person ? " (" + t.person + ")" : ""}: ${t.body}${t.status && t.status !== "sent" ? " [" + t.status + "]" : ""}`))));
    box.append(h("div", { class: "row", style: "margin-top:8px;gap:8px" },
      h("button", { class: "btn small primary", disabled: !!p.missing, onclick: async () => {
        const r = await api("/api/phone", { method: "POST", body: { action: "test" } });
        toast(r.ok ? "Calling your phone" : "Couldn't call", r.ok ? "Answer and say hello." : r.error, r.ok ? "normal" : "high"); } }, "Test call (rings your mobile)"),
      h("a", { class: "btn small", href: "/api/phone/contact.vcf", download: "Edwin.vcf", title: "Open on your phone to add Edwin as a contact, with his number and photo" }, "Edwin's contact card"),
      h("a", { class: "btn small", href: "/static/edwin-contact.jpg", download: "Edwin.jpg" }, "Contact photo")));
    if (p.recent?.length) box.append(h("details", {}, h("summary", {}, `Recent calls (${p.recent.length})`),
      ...p.recent.map((r) => { const d = typeof r.data === "string" ? JSON.parse(r.data) : r.data;
        return h("p", { class: "tiny" }, `${new Date(r.ts * 1000).toLocaleString()} — ${d.name || d.number} · ${d.outcome}${d.summary ? " — " + d.summary : ""}`); })));
  }).catch(() => {});
  return box;
}

// Several Google accounts, each with a nickname ("Main office", "AP", "Personal")
function googleAccounts(list) {
  const box = h("div", { class: "setup", style: "margin-top:12px" });
  box.append(h("b", {}, list.length ? `Connected Google accounts (${list.length})` : "No Google accounts connected yet"));
  for (const a of list) {
    const label = h("input", { value: a.label, style: "max-width:180px", "aria-label": "Nickname" });
    box.append(h("div", { class: "row", style: "margin-top:8px;flex-wrap:wrap;gap:8px" },
      label, h("span", { class: "tiny" }, a.email || "email unknown"),
      a.expired ? h("span", { class: "pill", style: "border-color:var(--alert);color:var(--alert)", title: "Google expired or revoked this sign-in. Press Reconnect." }, "Sign-in expired") : null,
      a.default ? h("span", { class: "pill on" }, "Default") : h("button", { class: "btn small", onclick: async () => {
        await api("/api/oauth/google/accounts", { method: "POST", body: { action: "default", account: a.slug } }); render(); } }, "Make default"),
      h("button", { class: "btn small", onclick: async () => {
        const r = await api("/api/oauth/google/accounts", { method: "POST", body: { action: "rename", account: a.slug, label: label.value.trim() } });
        r.ok ? toast("Renamed", label.value) : toast("Couldn't rename", r.error, "high"); render(); } }, "Save name"),
      h("a", { class: a.expired ? "btn small primary" : "btn small", href: `/api/oauth/google/start?account=${encodeURIComponent(a.label)}` }, "Reconnect"),
      h("button", { class: "btn small danger", onclick: async () => {
        if (!confirm(`Disconnect ${a.label}${a.email ? ` (${a.email})` : ""}?`)) return;
        await api("/api/oauth/google/disconnect", { method: "POST", body: { account: a.slug } }); render(); } }, "Disconnect")));
  }
  const nick = h("input", { placeholder: list.length ? "Nickname, e.g. AP or Personal" : "Nickname, e.g. Main office", style: "max-width:240px" });
  box.append(
    h("div", { class: "row", style: "margin-top:12px;flex-wrap:wrap;gap:8px" }, nick,
      h("button", { class: "btn small primary", onclick: () => {
        if (!nick.value.trim()) { toast("Give the account a nickname first", "e.g. Main office, AP, Personal"); return; }
        location.href = `/api/oauth/google/start?account=${encodeURIComponent(nick.value.trim())}`; } }, list.length ? "Add another Google account" : "Connect Google")),
    h("p", { class: "tiny" }, "Google shows its account chooser — pick the account that matches the nickname. Searches and calendar views cover every account; sending and new events use the default unless you name one (\"send it from AP\"). Each extra account must be added as a test user on your Google consent screen (see the guide)."));
  return box;
}
function oauthBox(provider, connected, label) {
  return h("div", { class: "row", style: "margin-top:12px" },
    connected ? h("span", { class: "pill on" }, "Connected") : h("span", { class: "pill" }, "Not connected"),
    h("a", { class: "btn small primary", href: `/api/oauth/${provider}/start` }, connected ? "Reconnect" : label),
    connected ? h("button", { class: "btn small", onclick: async () => { await api(`/api/oauth/${provider}/disconnect`, { method: "POST" }); render(); } }, "Disconnect") : null);
}
function qbManual() {
  const rt = h("input", { type: "password", placeholder: "Refresh token" }), realm = h("input", { placeholder: "Company (realm) ID" });
  return h("div", { class: "setup" }, h("b", {}, "Alternative: paste a token from Intuit's OAuth 2.0 Playground"),
    h("p", { class: "tiny" }, "Useful when Edwin isn't reachable over https for the redirect. See INSTALL.md → QuickBooks."),
    h("div", { class: "row" }, rt, realm, h("button", { class: "btn small", onclick: async () => {
      const r = await api("/api/oauth/quickbooks/manual", { method: "POST", body: { refresh_token: rt.value, realm_id: realm.value } });
      toast(r.ok ? "QuickBooks connected" : "Didn't work", r.error || "", r.ok ? "normal" : "high"); render();
    } }, "Save")));
}

// ── API catalogue ────────────────────────────────────────────────
async function apis(el, st) {
  const cat = st.api_catalog;
  const off = new Set(st.settings.api_categories_off || []);
  el.append(...head("API catalogue", `${cat.total.toLocaleString()} public APIs from the community lists public-apis and public-api-lists. ${(cat.summary.free + (cat.summary.free_ua || 0)).toLocaleString()} are free with no account; ${cat.summary.key.toLocaleString()} need a free key; ${cat.summary.oauth} need an account login and are listed for reference.`),
    h("p", { class: "tiny" }, "Run `edwin apis verify` once on the Edwin machine to test every API and hide the ones that have gone offline."),
    h("h3", {}, "Categories (click to switch off/on)"));
  const grid = h("div", { class: "cat-grid" });
  for (const [c, n] of Object.entries(cat.categories).sort()) {
    grid.append(h("button", { class: `cat ${off.has(c) ? "off" : ""}`, onclick: async () => {
      if (off.has(c)) off.delete(c); else off.add(c);
      await api("/api/settings", { method: "POST", body: { api_categories_off: [...off] } }); render();
    } }, `${c} · ${n}`));
  }
  const q = h("input", { placeholder: "Search APIs: recipes, jokes, books, flights…", type: "text" });
  const tier = h("select", {}, h("option", { value: "free" }, "Free, no key"), h("option", { value: "key" }, "Free key needed"), h("option", { value: "" }, "All"));
  const results = h("div");
  const run = async () => {
    const d = await api(`/api/apis?q=${encodeURIComponent(q.value)}&tier=${tier.value}&limit=80`);
    results.innerHTML = "";
    for (const a of d.apis) results.append(h("div", { class: "api-row" },
      h("div", {}, h("a", { class: "n", href: a.docs, target: "_blank", rel: "noopener" }, a.name), h("span", { class: "tiny" }, `  ${a.category}${a.alive === false ? " · offline" : a.alive ? " · verified" : ""}`)),
      h("span", { class: `tier ${a.tier}` }, a.tier === "free" ? "free" : a.tier === "key" ? "free key" : a.tier),
      h("div", { class: "d" }, a.description)));
    if (!d.apis.length) results.append(h("p", { class: "empty" }, "No matches."));
  };
  q.oninput = () => { clearTimeout(q._t); q._t = setTimeout(run, 250); };
  tier.onchange = run;
  el.append(grid, h("h3", {}, "Browse"), h("div", { class: "row" }, q, tier), results);
  run();
  // keys
  const keys = await api("/api/apikeys");
  const host = h("input", { placeholder: "api.example.com" }), how = h("select", {}, h("option", { value: "param" }, "Query parameter"), h("option", { value: "header" }, "Header"));
  const name = h("input", { placeholder: "api_key or X-Api-Key" }), value = h("input", { type: "password", placeholder: "Key" });
  el.append(h("h3", {}, "API keys"), h("p", { class: "tiny" }, "When Edwin calls a host below, the key is attached automatically. Keys stay on the Edwin machine."),
    h("table", { class: "list-table" }, ...keys.hosts.map((k) => h("tr", {}, h("td", {}, k.host), h("td", {}, k.via), h("td", {}, h("button", { class: "link", onclick: async () => { await api("/api/apikeys", { method: "POST", body: { host: k.host, delete: true } }); render(); } }, "Remove"))))),
    h("div", { class: "row", style: "margin-top:8px;flex-wrap:wrap" }, host, how, name, value, h("button", { class: "btn small primary", onclick: async () => {
      if (!host.value || !value.value) return;
      await api("/api/apikeys", { method: "POST", body: { host: host.value, value: value.value, [how.value]: name.value || (how.value === "param" ? "api_key" : "X-Api-Key") } }); render();
    } }, "Add key")));
}

// ── Computers & VPN ──────────────────────────────────────────────
async function computers(el, st) {
  const d = await api("/api/nodes");
  el.append(...head("Computers & VPN", "Edwin can switch VPNs on this computer and on any computer running an Edwin node (your desktop, your laptop). Commands are defined on each computer in its node.json, so Edwin can only switch the profiles you listed there."));
  for (const c of d.computers) {
    if (c.where === "outdated") {
      el.append(h("div", { class: "integ" }, h("div", { class: "integ-name" }, c.name, h("span", { class: "pill", style: "color:var(--gold)" }, "Needs update")),
        h("div", { class: "integ-desc" }, c.fix === "main"
          ? `This PC is on v${c.version}, newer than this Edwin (v${c.main}). Update this Edwin (Settings → Plugins & updates) and it reconnects.`
          : `This PC is on v${c.version} and this Edwin on v${c.main}. Computers must run the same version, so it can't connect until it's updated. It updates itself (Edwin 1.23 and later); older ones: run the newest Setup.exe on it once.`)));
      continue;
    }
    const box = h("div", { class: "integ" }, h("div", { class: "integ-name" }, c.name, h("span", { class: "pill on" }, c.where === "local" ? "This computer" : "Node online"), c.version ? h("span", { class: "tiny" }, ` v${c.version}`) : null));
    const tbl = h("table", { class: "list-table" });
    box.append(h("div", { class: "integ-desc" }, tbl));
    box.append(appsBox(c.name));
    el.append(box);
    if (!c.vpn.length) { tbl.append(h("tr", {}, h("td", {}, c.where === "local" ? `No VPN profiles. Create ${d.node_config_path || "~/.edwin/node.json"} (see INSTALL.md → VPN).` : "No VPN profiles in this node's node.json."))); continue; }
    const res = await api(`/api/nodes/${encodeURIComponent(c.name)}/vpn`, { method: "POST", body: { action: "list" } }).catch(() => ({}));
    for (const p of res.profiles || c.vpn.map((n) => ({ name: n }))) {
      const mins = h("input", { type: "number", placeholder: "min", style: "width:70px", title: "Optional: switch back automatically after this many minutes" });
      const act = (a) => async () => {
        const r = await api(`/api/nodes/${encodeURIComponent(c.name)}/vpn`, { method: "POST", body: { action: a, profile: p.name, minutes: Number(mins.value) || 0 } });
        toast(r.ok ? `${p.name}: ${a}ed` : "VPN change failed", r.error || r.hint || (r.connected ? "Connected" : "Disconnected"), r.ok ? "normal" : "high", 9000); render();
      };
      tbl.append(h("tr", {}, h("td", {}, p.name, p.group ? h("span", { class: "tiny" }, ` · ${p.group}`) : null),
        h("td", {}, p.connected == null ? "unknown" : p.connected ? h("span", { class: "pill on" }, "Connected") : h("span", { class: "pill" }, "Off")),
        h("td", {}, h("div", { class: "row" }, h("button", { class: "btn small", onclick: act("connect") }, "Connect"), h("button", { class: "btn small", onclick: act("disconnect") }, "Disconnect"), mins))));
    }
  }
  el.append(h("h3", {}, "Add a computer"), addComputerBox(st),
    h("h3", {}, "Permissions & defaults"), fields(field("vpn_min_role", "Who may switch VPNs", "select", { options: [["owner", "Owner only"], ["member", "Owner and members"]] }),
      field("apps_min_role", "Who may launch/close apps", "select", { options: [["member", "Owner and members"], ["owner", "Owner only"]] }),
      field("default_computer", "Launch apps on (when no computer is named)", "text", { placeholder: "automatic", help: "e.g. desktop. Automatic = this computer if it has a screen, otherwise your only node." }),
      field("node_name", "Name of this computer", "text", { placeholder: "desktop" })), saveBar());
}

// ── Link another PC (laptop) as a node: the two things its Setup.exe asks for ──
function addComputerBox(st) {
  const box = h("div", { class: "add-computer" });
  const fill = async () => {
    box.replaceChildren(h("p", {}, "On the other PC, run The-EDWIN-Protocol-Setup.exe, choose “Link this PC to my main Edwin (node)”, and copy in these two:"));
    const l = await api("/api/node_link").catch(() => null);
    const server = l ? l.server : st.public_url;
    const tok = h("code", { class: "secret-link" }, "•••• hidden ••••");
    let shown = false;
    const reveal = h("button", { class: "btn small", onclick: () => { shown = !shown; tok.textContent = shown ? l.token : "•••• hidden ••••"; reveal.textContent = shown ? "Hide" : "Show"; } }, "Show");
    const share = l && l.can_share ? h("button", { class: "btn small", onclick: async () => {
      share.disabled = true; share.textContent = "Sharing…";
      const r = await api("/api/node_link/share", { method: "POST" }).catch((e) => ({ ok: false, error: String(e) }));
      if (r.ok) { toast("Edwin is shared on Tailscale", `https://${r.name} — only your own devices can reach it.`); fill(); }
      else { toast("Couldn't share over Tailscale", r.error || "", "high", 12000); share.disabled = false; share.textContent = "Share over Tailscale"; }
    } }, "Share over Tailscale") : null;
    box.append(
      l && l.problem ? h("div", { class: "row", style: "gap:8px;align-items:center;flex-wrap:wrap" },
        h("p", { class: "tiny", style: "color:var(--gold)" }, "⚠ " + l.problem), share) : "",
      h("div", { class: "row", style: "gap:8px;align-items:center;flex-wrap:wrap" }, h("b", {}, "Main Edwin's address"),
        h("code", {}, server),
        h("button", { class: "btn small", onclick: () => { copyText(server); toast("Address copied"); } }, "Copy")),
      l ? h("div", { class: "row", style: "gap:8px;align-items:center;flex-wrap:wrap;margin-top:6px" }, h("b", {}, "Access token"),
        tok, reveal,
        h("button", { class: "btn small", onclick: () => { copyText(l.token); toast("Access token copied", "Keep it private: it's the key to Edwin."); } }, "Copy")) : "",
      h("p", { class: "tiny" }, "Then give the PC a name (e.g. laptop) and allow the Windows administrator prompt at the end, so Edwin can switch its WireGuard VPN. It appears in this list once it's connected. On that PC, Edwin's shortcut opens this address; sign in once with the token."),
      h("details", {}, h("summary", { class: "tiny" }, "Mac / Linux, or by command"),
        h("div", { class: "copy" }, h("code", {}, `edwin node --server ${server} --token <access token> --name laptop --ble`))));
  };
  fill();
  return box;
}

// ── Protocols ────────────────────────────────────────────────────
function protocols(el, st) {
  el.append(...head("Protocols", "Named routines you trigger by voice — “Edwin, engage the morning protocol”. Steps are plain English; Edwin carries them out with his tools."));
  for (const p of st.protocols) {
    const ta = h("textarea", { class: "field", rows: Math.min(8, p.steps.length + 1) }); ta.value = p.steps.join("\n");
    const desc = h("input", { value: p.description });
    el.append(h("div", { class: "integ" },
      h("div", { class: "integ-name" }, p.name, p.builtin ? h("span", { class: "pill" }, "Built-in") : null),
      h("div", {}, h("button", { class: "btn small", onclick: () => C.send({ type: "chat", text: `Engage the ${p.name} protocol.` }) }, "Run now")),
      h("details", { class: "" }, h("summary", {}, "Edit steps"), h("div", { class: "field" }, h("label", {}, "Description"), desc), h("div", { class: "field" }, h("label", {}, "Steps (one per line)"), ta),
        h("div", { class: "row", style: "margin-top:8px" }, h("button", { class: "btn small primary", onclick: async () => { await api("/api/protocols", { method: "POST", body: { name: p.name, description: desc.value, steps: ta.value } }); toast("Protocol saved"); } }, "Save"),
          !p.builtin ? h("button", { class: "btn small danger", onclick: async () => { await api(`/api/protocols/${encodeURIComponent(p.name)}`, { method: "DELETE" }); render(); } }, "Delete") : null))));
  }
  const n = h("input", { placeholder: "Protocol name, e.g. house party" }), d = h("input", { placeholder: "What it's for" }), steps = h("textarea", { class: "field", rows: 5, placeholder: "One step per line, e.g.\nSet the living room lights to 40% warm white\nPlay my party playlist on Spotify\nTell guests the Wi-Fi password is on the fridge" });
  el.append(h("h3", {}, "New protocol"), fields(h("div", { class: "field" }, h("label", {}, "Name"), n), h("div", { class: "field" }, h("label", {}, "Description"), d)), h("div", { class: "field", style: "margin-top:10px" }, h("label", {}, "Steps"), steps),
    h("button", { class: "btn primary", style: "margin-top:10px", onclick: async () => { if (!n.value.trim()) return; await api("/api/protocols", { method: "POST", body: { name: n.value, description: d.value, steps: steps.value } }); render(); } }, "Create protocol"));
}

// ── Schedule & alerts ───────────────────────────────────────────
async function schedule(el, st) {
  const [jobs, ex] = await Promise.all([api("/api/jobs"), api("/api/extras")]);
  el.append(...head("Schedule & alerts", "Reminders, recurring tasks, watchers, monitors, metric alerts and location reminders. Create them by asking Edwin; manage them here."));
  el.append(h("h3", {}, "Scheduled"), jobs.jobs.length ? h("table", { class: "list-table" }, h("tr", {}, ...["When", "What", "Kind", ""].map((x) => h("th", {}, x))),
    ...jobs.jobs.map((j) => h("tr", {}, h("td", {}, j.when), h("td", {}, j.title), h("td", {}, j.kind), h("td", {}, h("button", { class: "link", onclick: async () => { await api(`/api/jobs/${j.id}`, { method: "DELETE" }); render(); } }, "Cancel")))))
    : h("p", { class: "empty" }, "Nothing scheduled. Try “Edwin, remind me every weekday at 8:45 to check the deposits.”"));
  el.append(h("h3", {}, "Location reminders"), ex.place_reminders.length ? h("table", { class: "list-table" },
    ...ex.place_reminders.map((r) => h("tr", {}, h("td", {}, `${r.direction === "enter" ? "Arriving at" : "Leaving"} ${r.zone}`), h("td", {}, r.message), h("td", {}, r.person),
      h("td", {}, h("button", { class: "link", onclick: async () => { await api("/api/extras", { method: "POST", body: { delete_place_reminder: r.id } }); render(); } }, "Remove")))))
    : h("p", { class: "empty" }, "None. Try “Edwin, when I get home remind me to take the trash out.”"));
  el.append(h("h3", {}, "Metric alerts"), ex.alerts.length ? h("table", { class: "list-table" },
    ...ex.alerts.map((a) => h("tr", {}, h("td", {}, a.metric), h("td", {}, `${a.op} ${a.value}`), h("td", {}, a.armed ? "armed" : "fired"),
      h("td", {}, h("button", { class: "link", onclick: async () => { await api("/api/extras", { method: "POST", body: { delete_alert: a.id } }); render(); } }, "Remove")))))
    : h("p", { class: "empty" }, "None. Try “Edwin, watch Bitcoin every 30 minutes and tell me if it drops below 50,000.”"));
  const lists = Object.entries(ex.lists || {});
  el.append(h("h3", {}, "Lists"), lists.length ? h("div", {}, ...lists.map(([n, items]) => h("p", {}, h("b", {}, `${n}: `), items.join(", ") || "empty")))
    : h("p", { class: "empty" }, "None. Try “Edwin, add eggs and coffee to the shopping list.”"));
}

// ── Powers & safety ─────────────────────────────────────────────
async function safety(el, st) {
  const ex = await api("/api/extras");
  el.append(...head("Powers & safety", "What Edwin is allowed to do on his own. Anything that sends, buys, deletes or changes things outside Edwin asks first unless you choose otherwise."),
    fields(
      field("autonomy", "Risky actions", "select", { options: [["ask", "Ask me first (recommended)"], ["auto", "Just do it (sending email, payments-like actions, deletes still always ask)"]] }),
      field("enable_browser", "Edwin's own web browser", "bool"), field("browser_headless", "Hide the browser window", "bool", { help: "Turn off to watch Edwin browse, or to log in to a site yourself in his browser." }),
      field("enable_python", "Run Python for analysis and charts", "bool"),
      field("enable_shell", "Run shell commands on the Edwin machine (owner only, always asks)", "bool"),
      field("guests_can_use_tools", "Unrecognised voices may use tools", "bool"),
      field("vpn_min_role", "Who may switch VPNs", "select", { options: [["owner", "Owner only"], ["member", "Owner and members"]] }),
    ),
    h("h3", {}, "Privacy lockdown"),
    h("label", { class: "switch" }, h("input", { type: "checkbox", checked: ex.privacy, onchange: async (e) => { await api("/api/extras", { method: "POST", body: { privacy: e.target.checked } }); toast(e.target.checked ? "Lockdown on" : "Lockdown off"); } }), "Mute every microphone and restrict Edwin to the owner"),
    saveBar());
}

// ── Advanced ────────────────────────────────────────────────────
async function advanced(el, st) {
  const mcp = h("textarea", { class: "field", rows: 8, spellcheck: false });
  mcp.value = JSON.stringify(st.settings.mcp_servers || [], null, 2);
  el.append(...head("Advanced", "MCP plug-ins, diagnostics and usage."),
    h("h3", {}, "MCP servers"),
    h("p", { class: "tiny" }, "Any Model Context Protocol server becomes part of Edwin's toolset. Restart Edwin after changing. Example: [{\"name\": \"files\", \"command\": \"npx\", \"args\": [\"-y\", \"@modelcontextprotocol/server-filesystem\", \"C:/Users/you/Documents\"]}]"),
    mcp, h("div", { class: "row", style: "margin-top:8px" }, h("button", { class: "btn small primary", onclick: async () => {
      try { await api("/api/settings", { method: "POST", body: { mcp_servers: JSON.parse(mcp.value || "[]") } }); toast("Saved", "Restart Edwin to connect."); } catch { toast("That isn't valid JSON", "", "high"); }
    } }, "Save MCP servers"), h("span", { class: "tiny" }, Object.entries(st.mcp || {}).map(([k, v]) => `${k}: ${v}`).join(" · "))));
  const diag = h("pre", { class: "body" }, "Running diagnostics…");
  el.append(h("h3", {}, "Diagnostics"), diag);
  api("/api/diagnostics").then((d) => diag.textContent = JSON.stringify(d, null, 2)).catch((e) => diag.textContent = e.message);
  const u = await api("/api/usage?days=14");
  el.append(h("h3", {}, "Spend, last 14 days"), u.days.length ? h("table", { class: "list-table" }, h("tr", {}, ...["Day", "Cost", "Tokens in", "Tokens out", "Searches"].map((x) => h("th", {}, x))),
    ...u.days.map((d) => h("tr", {}, h("td", {}, d.d), h("td", {}, `$${d.c.toFixed(3)}`), h("td", {}, d.i.toLocaleString()), h("td", {}, d.o.toLocaleString()), h("td", {}, d.w)))) : h("p", { class: "empty" }, "No usage yet."));
}

// J.A.R.V.I.S. voice: preset + optional effect (effect is per device)
function voiceFxField() {
  const cur = C.LS.get("voiceFx", "off");
  const sel = h("select", { "aria-label": "Voice effect" },
    h("option", { value: "off", selected: cur === "off" }, "None — the plain voice"),
    h("option", { value: "jarvis", selected: cur === "jarvis" }, "J.A.R.V.I.S. — crisp, faint shimmer, small room"));
  sel.onchange = () => { C.LS.set("voiceFx", sel.value); C.player.ensure(); C.player.setFx(sel.value); toast("Voice effect", sel.selectedOptions[0].textContent); };
  const preset = (voice, rate, pitch, label) => async () => {
    await api("/api/settings", { method: "POST", body: { tts_provider: "edge", tts_voice: voice, tts_rate: rate, tts_pitch: pitch } });
    C.LS.set("voiceFx", "jarvis"); C.player.ensure(); C.player.setFx("jarvis");
    toast(`${label} preset applied`, `${voice.replace("en-GB-", "").replace("Neural", "")}, speed ${rate}, pitch ${pitch}, J.A.R.V.I.S. effect. Press Preview voice.`);
    render();
  };
  return h("div", { class: "setup", style: "margin-top:12px" },
    h("b", {}, "J.A.R.V.I.S. voice"),
    h("p", { class: "tiny" }, "The closest free Microsoft voices to the films' J.A.R.V.I.S.: Ryan (crisp, precise — closest overall) or Thomas (lower and more mature). The effect adds the clean, slightly digital polish of an AI speaking through workshop speakers. It applies to Microsoft and other server voices, not the browser voice."),
    h("div", { class: "row", style: "gap:8px;flex-wrap:wrap;margin-top:6px" },
      h("button", { class: "btn small primary", onclick: preset("en-GB-RyanNeural", "+3%", "-3Hz", "J.A.R.V.I.S.") }, "Apply J.A.R.V.I.S. preset (Ryan)"),
      h("button", { class: "btn small", onclick: preset("en-GB-ThomasNeural", "+8%", "+2Hz", "J.A.R.V.I.S. (Thomas)") }, "Alternative (Thomas)"),
      h("button", { class: "btn small", onclick: preview }, "Preview voice")),
    h("div", { class: "field", style: "margin-top:10px" }, h("label", {}, "Voice effect (this device)"), sel));
}

// Browser voice (used when the voice engine is "Browser voice"): saved per device
function browserVoiceField() {
  const sel = h("select", { "aria-label": "Browser voice" });
  const fill = () => {
    const vs = (typeof speechSynthesis !== "undefined" ? speechSynthesis.getVoices() : []).filter((v) => /^en/i.test(v.lang));
    const cur = C.LS.get("browserVoice", "");
    sel.innerHTML = "";
    sel.append(h("option", { value: "" }, "Automatic (prefers an offline British voice)"),
      ...vs.sort((a, b) => (b.localService - a.localService) || a.name.localeCompare(b.name))
        .map((v) => h("option", { value: v.name, selected: v.name === cur }, `${v.name} — ${v.lang}${v.localService ? " (offline)" : " (online)"}`)));
  };
  sel.onchange = () => { C.LS.set("browserVoice", sel.value); C.player.synthVoice = null; toast("Browser voice", sel.value || "Automatic"); };
  fill();
  try { speechSynthesis.addEventListener("voiceschanged", fill); } catch {}
  return h("div", { class: "field", style: "margin-top:10px" }, h("label", {}, "Browser voice (this device)"), sel,
    h("div", { class: "help" }, "Used when the voice engine is “Browser voice”. Voices marked offline are installed on this computer and work without internet; add more in Windows Settings → Time & language → Speech."));
}

// ── Local AI (Ollama) ───────────────────────────────────────────
// ── live monitor: Ollama status, loaded models, requests, logs ─────────────
function monitorBox() {
  const box = h("section", { class: "llm-mon" });
  const head = h("div", { class: "mon-head" });
  const models = h("div", { class: "mon-models" });
  const reqs = h("table", { class: "mon-reqs" });
  const elog = h("pre", { class: "mon-log" });
  const slog = h("pre", { class: "mon-log" });
  const slogNote = h("p", { class: "tiny" });
  let follow = true;
  box.append(h("h3", {}, "AI engine monitor ", h("span", { class: "tiny" }, "· live")), head, models,
    h("h4", {}, "Requests Edwin sent to Ollama"), h("div", { class: "mon-scroll" }, reqs),
    h("details", { open: true }, h("summary", {}, "Ollama server log"), slogNote, slog),
    h("details", {}, h("summary", {}, "Edwin's local-AI log"), elog));
  const fmtT = (ts) => new Date(ts * 1000).toLocaleTimeString([], { hour: "numeric", minute: "2-digit", second: "2-digit" });
  const fill = (pre, lines) => {
    const atEnd = pre.scrollTop + pre.clientHeight >= pre.scrollHeight - 20;
    pre.textContent = (lines || []).join("\n") || "(nothing yet)";
    if (atEnd || follow) pre.scrollTop = pre.scrollHeight;
  };
  async function tick() {
    if (!box.isConnected) return;
    let d;
    try { d = await api("/api/local/monitor"); } catch { setTimeout(tick, 5000); return; }
    const st = d.status || {};
    const mode = { off: "Off — Claude only", helpers: "Helpers", smart: "Smart", fallback: "Fallback", local: "Local only" }[d.mode] || d.mode;
    head.innerHTML = "";
    head.append(
      h("span", { class: `mon-pill ${st.ok ? "ok" : "bad"}` }, st.ok ? `● Ollama ${st.version} online` : "● Ollama unreachable"),
      h("span", { class: "mon-pill" }, `Mode: ${mode}`),
      h("span", { class: "mon-pill" }, `Main: ${d.model || "—"}`),
      h("span", { class: "mon-pill" }, `Helper: ${d.helper || "—"}`),
      d.avg_tok_s ? h("span", { class: "mon-pill" }, `${d.avg_tok_s} tokens/s`) : "",
      h("span", { class: `mon-pill ${d.mode === "local" && d.claude_used_today ? "bad" : ""}`, title: "Replies and chores that went to Claude today" }, `Claude calls today: ${d.claude_used_today}`),
      d.errors ? h("span", { class: "mon-pill bad" }, `${d.errors} recent errors`) : "");
    if (!st.ok) head.append(h("p", { class: "tiny" }, st.error || ""));
    models.innerHTML = "";
    models.append(h("span", { class: "tiny" }, d.running.length ? "Loaded in memory now:" : "No model loaded right now (it loads on the next request, which takes a few seconds)."));
    for (const m of d.running) {
      const where = m.gpu_pct >= 99 ? "100% GPU" : m.gpu_pct <= 0 ? "CPU only (slow)" : `${m.gpu_pct}% GPU / ${100 - m.gpu_pct}% CPU`;
      models.append(h("div", { class: "mon-model" }, h("b", {}, m.name), ` ${m.params || ""} ${m.quant || ""} · ${m.size_gb} GB · `,
        h("span", { class: m.gpu_pct >= 99 ? "" : "warn" }, where), m.ctx ? ` · context ${m.ctx}` : "",
        m.until ? ` · unloads ${new Date(m.until).getFullYear() > 2100 ? "never" : new Date(m.until).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })}` : ""));
    }
    reqs.innerHTML = "";
    reqs.append(h("tr", {}, ...["Time", "Model", "For", "Status", "Wait", "Total", "Tokens in→out", "Speed", "Tools called"].map((x) => h("th", {}, x))));
    for (const r of d.requests) {
      reqs.append(h("tr", { class: r.status }, h("td", {}, fmtT(r.ts)), h("td", {}, r.model), h("td", {}, r.purpose),
        h("td", { title: r.error || "" }, r.status === "error" ? `✗ ${String(r.error || "").slice(0, 60)}` : r.status === "running" ? "…" : "✓"),
        h("td", {}, r.first_token != null ? `${r.first_token}s` : ""), h("td", {}, r.secs != null ? `${r.secs}s` : ""),
        h("td", {}, r.prompt_tokens != null ? `${r.prompt_tokens}→${r.output_tokens}` : ""),
        h("td", {}, r.tok_s ? `${r.tok_s}/s` : ""), h("td", {}, (r.tool_calls || []).join(", "))));
    }
    if (!d.requests.length) reqs.append(h("tr", {}, h("td", { colspan: 9, class: "tiny" }, "No requests yet. Ask Edwin something.")));
    fill(elog, d.edwin_log);
    const sl = d.server_log || {};
    slogNote.textContent = sl.available ? `From ${sl.source}` : (sl.hint || "");
    slog.hidden = !sl.available;
    if (sl.available) fill(slog, sl.lines);
    follow = false;
    setTimeout(tick, 3000);
  }
  setTimeout(tick, 0);          // after the box is on the page
  return box;
}

async function localAI(el, st) {
  el.append(...head("Local AI", "Run Edwin on your own hardware with Ollama. Everyday requests stay on your machine for free; Claude does the heavy lifting when it's needed."));
  const info = await api("/api/local").catch((e) => ({ ok: false, error: e.message, catalog: [] }));
  const installed = new Set((info.models || []).map((m) => m.name));
  const has = (tag) => installed.has(tag) || installed.has(tag + ":latest") || [...installed].some((n) => n === tag || n.startsWith(tag + "-"));
  el.append(monitorBox());
  el.append(info.ok
    ? h("p", { class: "tiny" }, `✓ Connected to Ollama ${info.version} at ${info.url} — ${info.models.length} model${info.models.length === 1 ? "" : "s"} installed${info.loaded?.length ? ` · loaded now: ${info.loaded.join(", ")}` : ""}.`)
    : h("div", { class: "setup" }, h("b", {}, "Ollama isn't reachable"), h("p", { class: "tiny" }, info.error || ""),
        h("p", { class: "tiny" }, "Install it on your server: curl -fsSL https://ollama.com/install.sh | sh — then let other computers reach it (see the guide below), and enter its address here, e.g. http://192.168.1.50:11434.")));

  const modelOpts = [["", "— choose —"], ...(info.models || []).map((m) => [m.name, `${m.name}  (${m.params || ""} ${m.size_gb} GB)`])];
  if (val("local_model") && !modelOpts.some(([v]) => v === val("local_model"))) modelOpts.push([val("local_model"), val("local_model") + " (not installed)"]);
  const helperOpts = [["", "Same as the main local model"], ...modelOpts.slice(1)];
  el.append(
    fields(
      field("local_mode", "Mode", "select", { options: [
        ["off", "Off — Claude only"],
        ["helpers", "Helpers — local model does background chores (titles, suggestions, summaries)"],
        ["smart", "Smart — everyday requests local, heavy lifting by Claude (recommended)"],
        ["fallback", "Fallback — Claude first, local when Claude is unavailable"],
        ["local", "Local only — never use Claude"]],
        help: "Smart: weather, briefings, diagnostics, situation reports, headlines, reminders, lists, apps, calendar and mail checks run locally; research, long writing, code, analysis and images go to Claude. The local model can also hand a request to Claude itself." }),
      field("ollama_url", "Ollama address", "text", { placeholder: "http://localhost:11434", help: "Where Ollama runs. On your server: http://<server-ip>:11434" }),
      field("local_model", "Main local model", "select", { options: modelOpts, help: "Download one below first." }),
      field("local_helper_model", "Helper model (background chores)", "select", { options: helperOpts, help: "A tiny model like qwen3.5:0.8b makes titles and suggestions instant." }),
      field("local_max_tools", "Tools offered per step", "number", { help: "Edwin picks the most relevant of his ~100 tools for each step. 32 suits most models; 0 = all (big models only)." }),
      field("local_num_ctx", "Context window (tokens)", "number", { help: "16384 is a good default. More = remembers longer chats but uses more memory." }),
      field("local_think", "Let thinking models reason before answering (smarter, slower)", "bool"),
      field("local_keep_alive", "Keep the model loaded for", "text", { placeholder: "30m", help: "e.g. 30m, 2h, or -1 to keep it loaded forever (instant replies, uses memory)." })),
    saveBar());

  // recommendation for this hardware
  const rec = info.recommendation;
  el.append(h("h3", {}, "Recommended for your server"));
  if (rec) {
    el.append(h("p", {}, `Detected: ${rec.hardware}${info.hardware?.gpu ? ` (${info.hardware.gpu})` : ""}. Best fit: `, h("b", {}, rec.main), ` — ${rec.why} Helper: `, h("b", {}, rec.helper), "."));
  } else {
    el.append(h("p", { class: "tiny" }, "Ollama runs on another machine, so Edwin can't see its hardware. On the server run  edwin ollama recommend  (or pick from the table): no GPU + 8–16 GB RAM → qwen3.5:4b · 8 GB GPU → qwen3.5:9b · 12 GB GPU → gemma4:12b · 16 GB GPU or 24 GB RAM → gpt-oss:20b · 24 GB GPU or 32 GB+ RAM → qwen3:30b. Always add qwen3.5:0.8b as the helper."));
  }

  // catalogue
  const rows = h("div");
  const progress = {};
  for (const m of info.catalog || []) {
    const bar = h("div", { class: "power-bar", style: "height:6px;margin-top:6px", hidden: true }, h("div", { class: "power-fill", style: "width:0%" }));
    const msg = h("span", { class: "tiny" });
    progress[m.tag] = { bar, msg };
    const isIn = has(m.tag);
    rows.append(h("div", { class: "integ" },
      h("div", { class: "integ-name" }, m.tag, isIn ? h("span", { class: "pill on" }, "Installed") : null,
        rec && m.tag === rec.main ? h("span", { class: "pill" }, "Best fit") : null, rec && m.tag === rec.helper ? h("span", { class: "pill" }, "Helper") : null),
      h("div", { class: "integ-desc" }, m.why),
      h("div", { class: "integ-meta" }, `${m.size_gb} GB download · ${m.active}B parameters active per word (lower = faster)`),
      h("div", { class: "row", style: "margin-top:8px;gap:8px;flex-wrap:wrap" },
        isIn ? null : h("button", { class: "btn small primary", disabled: !info.ok, onclick: async () => {
          const r = await api("/api/local", { method: "POST", body: { action: "pull", model: m.tag } });
          msg.textContent = r.message || r.error || ""; bar.hidden = false; } }, "Download"),
        isIn ? h("button", { class: "btn small", onclick: async () => {
          msg.textContent = "Testing…";
          const r = await api("/api/local", { method: "POST", body: { action: "test", model: m.tag } });
          msg.textContent = r.ok ? `${r.tokens_per_sec} words/s-ish (${r.seconds}s incl. loading) · tools: ${r.tools ? "yes" : "NO"} — “${r.reply}”` : r.error; } }, "Test speed") : null,
        isIn ? h("button", { class: "btn small", onclick: () => { set("local_model", m.tag); save(); } }, "Use as main") : null,
        isIn ? h("button", { class: "btn small", onclick: () => { set("local_helper_model", m.tag); save(); } }, "Use as helper") : null,
        isIn ? h("button", { class: "btn small danger", onclick: async () => { if (!confirm(`Remove ${m.tag} from the server?`)) return; await api("/api/local", { method: "POST", body: { action: "delete", model: m.tag } }); render(); } }, "Remove") : null,
        msg), bar));
  }
  const other = h("input", { placeholder: "Any other Ollama model, e.g. llama3.3:70b", style: "max-width:300px" });
  el.append(h("h3", {}, "Models"), rows,
    h("div", { class: "row", style: "margin-top:10px;gap:8px" }, other, h("button", { class: "btn small", disabled: !info.ok, onclick: async () => {
      if (!other.value.trim()) return; const r = await api("/api/local", { method: "POST", body: { action: "pull", model: other.value.trim() } }); toast(r.ok ? "Downloading" : "Couldn't download", r.message || r.error || ""); } }, "Download")));
  const onPull = (ev) => {
    const m = ev.detail; const p = progress[m.model];
    if (p) { p.bar.hidden = false; p.bar.firstChild.style.width = `${m.pct || 0}%`; p.msg.textContent = m.error ? `✗ ${m.status}` : m.done ? "✓ Downloaded" : `${m.status} ${m.pct ? m.pct + "%" : ""}`; }
    if (m.done && !m.error) setTimeout(() => { if (tab === "local") render(); }, 800);
  };
  if (window._edwinOnPull) document.removeEventListener("local_pull", window._edwinOnPull);
  window._edwinOnPull = onPull;
  document.addEventListener("local_pull", onPull);
  el.append(h("details", { class: "guide", style: "margin-top:16px" }, h("summary", {}, "Setup guide: Ollama on your Ubuntu server"),
    h("div", { class: "body", html: md(LOCAL_GUIDE) })));
}

const LOCAL_GUIDE = `
**Running everything on this PC (Windows), no Claude at all:** install Ollama from ollama.com/download, run \`ollama pull qwen3.5:9b\` (or the best fit above) and \`ollama pull qwen3.5:0.8b\`, leave the address as \`http://localhost:11434\`, choose the models here, set Mode to **Local only**, Save. The full walkthrough is **LOCAL_AI.md** in the Edwin folder.

**Ollama on your Ubuntu server instead:**

1. **Install Ollama on the server:** \`curl -fsSL https://ollama.com/install.sh | sh\` (sets up a service that starts at boot; NVIDIA/AMD GPUs are used automatically when their drivers are installed).
2. **Let your desktop reach it** (Ollama listens only on the server itself by default): \`sudo systemctl edit ollama\` → add
   \`[Service]\` and \`Environment="OLLAMA_HOST=0.0.0.0"\` → save → \`sudo systemctl restart ollama\`. If you use ufw: \`sudo ufw allow from 192.168.1.0/24 to any port 11434\`. Don't expose port 11434 to the internet; use Tailscale for access away from home.
3. **Optional speed settings** (same \`systemctl edit\`): \`Environment="OLLAMA_KEEP_ALIVE=30m"\`, \`Environment="OLLAMA_FLASH_ATTENTION=1"\`, \`Environment="OLLAMA_KV_CACHE_TYPE=q8_0"\` (halves context memory).
4. **Find the best model for the server:** on the server, \`edwin ollama recommend\` (if Edwin is installed there) or use the table above.
5. **Here:** enter \`http://<server-ip>:11434\` as the address → Save → **Download** the recommended main model and **qwen3.5:0.8b** → **Test speed** → **Use as main** / **Use as helper** → choose **Smart** mode → Save.
6. **Check it:** ask "what's the weather?" — the reply is marked as coming from the local model; "research the best heat pumps for my climate" goes to Claude.
`;

// ── Personas ────────────────────────────────────────────────────
function personas(el, st) {
  const list = JSON.parse(JSON.stringify(st.settings.personas || []));
  el.append(...head("Personas", "Like custom GPTs or Gems: named instruction sets you can switch on per conversation (thread header), or by saying “Edwin, switch to Tutor”."));
  const box = h("div");
  const draw = () => {
    box.innerHTML = "";
    list.forEach((p, i) => {
      const n = h("input", { value: p.name, oninput: (e) => p.name = e.target.value });
      const ins = h("textarea", { class: "field", rows: 3, oninput: (e) => p.instructions = e.target.value }); ins.value = p.instructions;
      box.append(h("div", { class: "integ" }, h("div", { class: "field" }, h("label", {}, "Name"), n),
        h("button", { class: "link", onclick: () => { list.splice(i, 1); draw(); } }, "Remove"),
        h("div", { class: "field", style: "grid-column:1/-1" }, h("label", {}, "Instructions"), ins)));
    });
  };
  draw();
  el.append(box, h("div", { class: "row", style: "margin-top:12px" },
    h("button", { class: "btn", onclick: () => { list.push({ name: "New persona", instructions: "" }); draw(); } }, "Add persona"),
    h("button", { class: "btn primary", onclick: async () => { await api("/api/settings", { method: "POST", body: { personas: list.filter((p) => p.name.trim()) } }); toast("Personas saved"); render(); } }, "Save personas")));
}

// ── Plugins & updates ───────────────────────────────────────────
async function updates(el, st) {
  const d = await api("/api/plugins");
  el.append(...head("Plugins & updates", `Edwin ${d.version}. Updating never touches your settings, memories, voiceprints or plugins, and Edwin keeps a backup so you can roll back.`));

  // weekly update alert
  const chk = h("span", { class: "tiny" });
  el.append(h("h3", {}, "Update alerts"),
    fields(field("update_alerts", "Tell me once a week when a new version is available", "bool"),
      field("update_alert_day", "Day", "select", { options: ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"].map((d) => [d, d[0].toUpperCase() + d.slice(1)]) }),
      field("update_alert_hour", "Hour (24 h)", "number", { help: "e.g. 10 for 10 am. The alert comes as a notification (and to your phone if push is set up)." })),
    h("div", { class: "row", style: "gap:10px;align-items:center" }, h("button", { class: "btn small", onclick: async () => {
      chk.textContent = "Checking…";
      const r = await api("/api/update/check", { method: "POST" }).catch((e) => ({ error: e.message }));
      chk.textContent = r.available ? `v${r.latest} is available (you're on v${r.current}): ${(r.changes || []).slice(0, 4).join(" · ")}` : r.error ? r.error : `You're on the latest version (v${r.current}).`;
    } }, "Check for updates now"), chk),
    saveBar());

  // update
  const file = h("input", { type: "file", accept: ".zip" });
  const url = h("input", { type: "text", placeholder: "https://…/New-Edwin.zip (optional)", value: st.settings.update_source || "" });
  const status = h("p", { class: "tiny" });
  const start = async (body) => {
    const r = await api("/api/update", { method: "POST", body });
    status.textContent = r.message || r.error || "";
    if (r.error) status.style.color = "var(--alert)"; else status.style.color = "";
    if (r.ok) showUpdating({ from: r.from || d.version });
  };
  el.append(h("h3", {}, "Update Edwin"),
    h("p", {}, "Choose whichever is easiest:"),
    h("ol", { class: "steps" },
      h("li", {}, "Upload The-EDWIN-Protocol-Update.zip (from a release's downloads — not “Source code”): ", file, " ", h("button", { class: "btn small primary", onclick: () => { if (!file.files[0]) return toast("Choose the .zip first"); const fd = new FormData(); fd.append("file", file.files[0]); start(fd); } }, "Install update")),
      h("li", {}, "Or from a link to a .zip: ", url, " ", h("button", { class: "btn small", onclick: () => { if (!url.value.trim()) return; api("/api/settings", { method: "POST", body: { update_source: url.value.trim() } }); start({ url: url.value.trim() }); } }, "Update from link")),
      h("li", {}, d.git ? "Or pull the latest from your git repository: " : "Or get the latest version straight from GitHub: ", h("button", { class: "btn small", onclick: () => start({ latest: true }) }, d.git ? "Update from git" : "Update from GitHub")),
      h("li", {}, "Or by voice: “Edwin, update yourself.” — or on the Edwin machine: ", h("code", {}, "edwin update --zip New-Edwin.zip"))),
    h("div", { class: "row" }, h("button", { class: "btn small", disabled: !d.backups.length, onclick: () => { if (confirm("Restore the version before the last update?")) start({ rollback: true }); } }, "Roll back last update"),
      h("span", { class: "tiny" }, d.backups.length ? `${d.backups.length} backup(s) kept` : "No backups yet")),
    status,
    d.update_log ? h("details", {}, h("summary", {}, "Last update log"), h("pre", { class: "body" }, d.update_log)) : null);

  // plugins
  el.append(h("h3", {}, "Plugins"),
    h("p", { class: "lead" }, `A plugin is one Python file that gives Edwin new tools, an integration card with its own settings, and/or protocols. Plugins live in ${d.dir}, so updates never overwrite them. Only install plugins you wrote or trust.`));
  if (!d.plugins.length) el.append(h("p", { class: "empty" }, "No plugins yet."));
  for (const p of d.plugins) {
    el.append(h("div", { class: "integ" },
      h("div", { class: "integ-name" }, p.name || p.id, h("span", { class: `pill ${p.status === "loaded" ? "on" : p.status === "error" ? "needs" : ""}` }, p.status || "off")),
      h("label", { class: "switch" }, h("input", { type: "checkbox", checked: p.status !== "off", onchange: async (e) => { await api("/api/plugins", { method: "POST", body: { action: "toggle", id: p.id, enabled: e.target.checked } }); render(); } })),
      h("div", { class: "integ-desc" }, p.description || ""),
      h("div", { class: "integ-meta" }, `${p.file}${p.tools?.length ? " · tools: " + p.tools.join(", ") : ""}${p.error ? " · " + p.error : ""}`),
      h("div", {}, h("button", { class: "link", onclick: async () => { if (confirm(`Remove plugin ${p.id}?`)) { await api("/api/plugins", { method: "POST", body: { action: "remove", id: p.id } }); render(); } } }, "Remove"))));
  }
  const pf = h("input", { type: "file", accept: ".py", multiple: true });
  el.append(h("div", { class: "row", style: "margin-top:12px;flex-wrap:wrap" },
    h("span", {}, "Install plugin file(s): "), pf,
    h("button", { class: "btn small primary", onclick: async () => {
      if (!pf.files.length) return; const fd = new FormData(); for (const f of pf.files) fd.append("file", f);
      const r = await api("/api/plugins/upload", { method: "POST", body: fd });
      toast(r.ok ? "Plugin installed" : "Plugin rejected", r.error || (r.installed || []).join(", "), r.ok ? "normal" : "high"); render(); } }, "Install"),
    h("button", { class: "btn small", onclick: async () => { await api("/api/plugins", { method: "POST", body: { action: "reload" } }); toast("Plugins reloaded"); render(); } }, "Reload plugins")));
  el.append(h("h3", {}, "Let Edwin build his own plugins"),
    fields(field("plugins_allow_create", "Allow Edwin to write plugins when you ask (you approve the full code every time)", "bool")),
    h("p", { class: "tiny" }, "Then say e.g. “Edwin, make yourself a plugin that checks my county's trash pickup schedule.” He writes it, shows you the code, and loads it once you approve."),
    saveBar());
}

// ── This device: microphone & speakers ─────────────────────────
function deviceSection() {
  const box = h("div");
  const prefs = { ...C.mic.prefs };
  const save = async (restart = true) => {
    C.mic.prefs = { ...prefs };
    C.LS.set("micPrefs", prefs);
    if (restart) await C.mic.restart().catch(() => {});
  };
  const micSel = h("select", { "aria-label": "Microphone" });
  const spkSel = h("select", { "aria-label": "Speaker" });
  const meter = h("div", { class: "power", style: "margin-top:8px" }, h("div", { class: "power-fill", style: "width:0%" }));
  const status = h("p", { class: "tiny" });
  const fill = async () => {
    let { inputs, outputs } = await listDevices();
    if (inputs.length && !inputs[0].label) {
      // device names stay hidden until the page has microphone permission once
      try { const t = await navigator.mediaDevices.getUserMedia({ audio: true }); t.getTracks().forEach((x) => x.stop()); ({ inputs, outputs } = await listDevices()); } catch {}
    }
    micSel.innerHTML = ""; spkSel.innerHTML = "";
    micSel.append(h("option", { value: "" }, "System default"), ...inputs.filter((d) => d.deviceId !== "default" && d.deviceId !== "communications")
      .map((d) => h("option", { value: d.deviceId, selected: d.deviceId === prefs.deviceId }, d.label || "Microphone")));
    spkSel.append(h("option", { value: "" }, "System default"), ...outputs.filter((d) => d.deviceId !== "default" && d.deviceId !== "communications")
      .map((d) => h("option", { value: d.deviceId, selected: d.deviceId === (C.LS.get("speakerId", "")) }, d.label || "Speaker")));
    if (!outputs.length) spkSel.disabled = true;
  };
  const checkIface = () => {
    const label = micSel.selectedOptions[0]?.textContent || "";
    ifaceHint.textContent = INTERFACE_RE.test(label) && (prefs.channel || "auto") === "auto"
      ? "This looks like an audio interface — Edwin listens to whichever input is louder (1 or 2). You can pin a specific input below." : "";
  };
  micSel.addEventListener("change", checkIface);
  setTimeout(checkIface, 1500);
  micSel.onchange = async () => { prefs.deviceId = micSel.value; await save(); toast("Microphone changed", micSel.selectedOptions[0].textContent); };
  spkSel.onchange = async () => {
    C.LS.set("speakerId", spkSel.value);
    C.player.unlock();
    const ok = await C.player.setSink(spkSel.value);
    toast(ok || !spkSel.value ? "Speaker changed" : "This browser can't choose speakers", ok || !spkSel.value ? spkSel.selectedOptions[0].textContent : "Use Chrome or Edge, or change the default in your system sound settings.");
  };
  const chanSel = h("select", { "aria-label": "Interface input", onchange: async (e) => { prefs.channel = e.target.value; await save(); toast("Input changed", e.target.selectedOptions[0].textContent); } },
    ...[["auto", "Automatic (recommended)"], ["1", "Input 1 only (left)"], ["2", "Input 2 only (right)"], ["mix", "Mix inputs 1 + 2"]]
      .map(([v, l]) => h("option", { value: v, selected: (prefs.channel || "auto") === v }, l)));
  const ifaceHint = h("p", { class: "tiny" });
  const duplexSel = h("select", { "aria-label": "While Edwin is speaking", onchange: async (e) => { prefs.duplex = e.target.value; await save(false); C.mic.prefs.duplex = e.target.value; showEcho(); } },
    ...[["auto", "Automatic: stop listening if echo isn't cancelled (recommended)"], ["half", "Don't listen while he talks (speakers)"], ["full", "Keep listening, so I can interrupt by voice (headphones)"]]
      .map(([v, l]) => h("option", { value: v, selected: (prefs.duplex || "auto") === v }, l)));
  const echoLine = h("p", { class: "tiny" });
  const showEcho = () => {
    if (!C.mic.stream) { echoLine.textContent = ""; return; }
    echoLine.textContent = (C.mic.echoCancelled ? "✓ Echo cancellation is active on this mic." : "Echo cancellation is OFF on this mic (raw interface input).") +
      (C.mic.halfDuplex ? " Edwin stops listening while he talks, so he won't hear himself." : " Edwin keeps listening while he talks — use headphones to avoid him hearing himself.");
  };
  setTimeout(showEcho, 1500);
  const sw = (key, label) => h("label", { class: "switch" }, h("input", { type: "checkbox", checked: prefs[key], onchange: async (e) => { prefs[key] = e.target.checked; await save(); } }), label);
  const sens = h("input", { type: "range", min: -5, max: 5, step: 1, value: prefs.sensitivity || 0, style: "width:100%", "aria-label": "Sensitivity",
    oninput: (e) => { prefs.sensitivity = Number(e.target.value); save(false); } });
  const pauseSel = h("select", { "aria-label": "Pause before Edwin answers", onchange: (e) => { prefs.endPause = Number(e.target.value); save(false); } },
    ...[[400, "0.4 s — snappiest (may cut you off mid-thought)"], [550, "0.55 s — quick"], [760, "0.75 s — normal"], [1100, "1.1 s — relaxed"], [1500, "1.5 s — for long pauses"]]
      .map(([v, l]) => h("option", { value: v, selected: (Number(prefs.endPause) || 760) === v }, l)));
  let testing = null;
  const testBtn = h("button", { class: "btn small", onclick: async () => {
    if (testing) { clearInterval(testing); testing = null; testBtn.textContent = "Test microphone"; if (C.micMode() === "off") C.mic.stop(); return; }
    try { await C.mic.start(); } catch { status.textContent = "Microphone blocked — allow it in the browser (padlock icon in the address bar)."; return; }
    status.textContent = `Listening on: ${C.mic.deviceLabel || "default microphone"}${C.mic.channels > 1 ? ` (${C.mic.channels} channels)` : ""}. Speak — the bar should jump.`;
    showEcho();
    const orig = C.mic.onLevel;
    testBtn.textContent = "Stop test";
    let lv = 0; C.mic.onLevel = (v) => { lv = v; orig(v); };
    testing = setInterval(() => { meter.firstChild.style.width = `${Math.round(lv * 100)}%`; if (!testing) C.mic.onLevel = orig; }, 60);
  } }, "Test microphone");
  const playBtn = h("button", { class: "btn small", onclick: () => { C.player.unlock(); C.player.enqueueText("Testing, one two three. Can you hear me, sir?"); C.player.endTurn(); preview(); } }, "Test speaker");
  box.append(
    h("h3", {}, "This device's microphone and speakers"),
    h("p", { class: "tiny" }, "Saved per device and browser — each computer or phone can use a different mic. Edwin on a server uses whichever mic the device you're on has."),
    h("div", { class: "fields" },
      h("div", { class: "field" }, h("label", {}, "Microphone"), micSel),
      h("div", { class: "field" }, h("label", {}, "Speaker / headset for Edwin's voice"), spkSel),
      h("div", { class: "field" }, h("label", {}, "Audio interface input"), chanSel,
        h("div", { class: "help" }, "For 2-input interfaces (Maono, Focusrite, Behringer…): choose the input your mic is plugged into. Input 1 keeps echo cancellation. Input 2, Mix and Automatic need the raw signal, so the browser can't cancel Edwin's voice — the setting below handles that.")),
      h("div", { class: "field" }, h("label", {}, "While Edwin is speaking"), duplexSel,
        h("div", { class: "help" }, "With speakers and no echo cancellation, Edwin hears himself. \"Don't listen\" prevents that; interrupt him with the Stop button, the reactor or push-to-talk. Choose \"Keep listening\" only with headphones."))),
    ifaceHint, echoLine,
    h("div", { class: "row", style: "margin-top:10px;flex-wrap:wrap" }, testBtn, playBtn, h("button", { class: "link", onclick: fill }, "Refresh list")),
    meter, status,
    h("div", { class: "fields", style: "margin-top:12px" },
      h("div", { class: "field" }, h("label", {}, "Listening sensitivity (left = needs louder speech, right = picks up quieter speech)"), sens),
      h("div", { class: "field" }, h("label", {}, "Pause before Edwin answers"), pauseSel,
        h("div", { class: "help" }, "How long you have to be quiet before what you said is sent to Whisper. Shorter = faster replies.")),
      h("div", { class: "field" }, sw("echo", "Echo cancellation (stops Edwin hearing himself)"), sw("noise", "Noise suppression"), sw("agc", "Automatic gain (levels your volume)"))),
    clapBox(),
    h("p", { class: "tiny" }, "Tips: a USB conference mic or a headset works best in noisy rooms. If Edwin triggers on TV or music, lower the sensitivity. If he misses quiet speech, raise it. With speakers near the mic, keep echo cancellation on or use headphones."));
  function clapBox() {
    const wrap = h("div", { class: "setup", style: "margin-top:14px" });
    const info = h("p", { class: "tiny" });
    const live = h("p", { class: "tiny", "aria-live": "polite" });
    const showInfo = () => {
      const pr = prefs.clapProfile;
      info.textContent = pr ? `Trained on ${pr.claps} of your claps (${new Date(pr.trained).toLocaleDateString()}). Edwin listens for claps like yours, ${pr.minGap}–${pr.maxGap} ms apart.`
        : "Not trained yet: Edwin uses general clap settings. Training makes him better at picking out your claps.";
    };
    const stopMicIfOff = () => { if (C.micMode() === "off") C.mic.stop(); };
    const train = h("button", { class: "btn small primary", onclick: async () => {
      try { await C.mic.start(); } catch { live.textContent = "Microphone blocked — allow it first."; return; }
      train.disabled = true;
      let left = 12, heard = 0;
      const tick = () => { live.textContent = `Listening… clap twice, pause a second, clap twice again — 4 times. ${left}s left · claps heard: ${heard}`; };
      C.mic.claps.startTraining((n) => { heard = n; tick(); });
      tick();
      const timer = setInterval(() => { left--; tick(); if (left > 0) return;
        clearInterval(timer); train.disabled = false;
        const r = C.mic.claps.finishTraining();
        live.textContent = r.message;
        if (r.ok) { prefs.clapProfile = r.profile; save(false); toast("Claps learned", r.message); showInfo(); }
        stopMicIfOff();
      }, 1000);
    } }, "Train my claps");
    const test = h("button", { class: "btn small", onclick: async () => {
      try { await C.mic.start(); } catch { return; }
      const orig = C.mic.onDoubleClap;
      C.mic.onDoubleClap = () => { live.textContent = "✓ Double clap heard!"; toast("Double clap heard ✓", "On standby, this wakes Edwin."); };
      live.textContent = "Testing for 15 seconds: clap twice.";
      setTimeout(() => { C.mic.onDoubleClap = orig; if (live.textContent.startsWith("Testing")) live.textContent = "No double clap heard. Try training, or raise Listening sensitivity."; stopMicIfOff(); }, 15000);
    } }, "Test double clap");
    const reset = h("button", { class: "link", onclick: () => { delete prefs.clapProfile; save(false); showInfo(); live.textContent = "Back to general clap settings."; } }, "Reset");

    // Clap monitor: every sharp sound and why it did / didn't count
    const log = h("ol", { class: "clap-log" });
    let monitoring = null;
    const addLine = (txt, cls) => { log.prepend(h("li", { class: cls }, `${new Date().toLocaleTimeString()} — ${txt}`)); while (log.children.length > 12) log.lastChild.remove(); };
    const monitor = h("button", { class: "btn small", onclick: async () => {
      if (monitoring) { clearTimeout(monitoring); monitoring = null; C.mic.claps.onDebug = null; monitor.textContent = "Clap monitor"; stopMicIfOff(); return; }
      try { await C.mic.start(); } catch { live.textContent = "Microphone blocked — allow it first."; return; }
      monitor.textContent = "Stop monitor";
      addLine(`Monitoring ${C.mic.deviceLabel || "the microphone"}${C.mic.channels > 1 ? ` (${C.mic.channels} channels)` : ""} — clap twice.`, "info");
      C.mic.claps.onDebug = (ev) => {
        if (ev.kind === "clap") addLine(`clap ${ev.n} heard (${ev.peak} dB, faded in ${ev.decay} ms)`, "ok");
        else if (ev.kind === "double") addLine("✓ DOUBLE CLAP — this would wake Edwin", "ok big");
        else addLine(`✗ ${ev.why}`, "bad");
      };
      const keep = C.mic.onDoubleClap; if (!keep) C.mic.onDoubleClap = () => {};
      monitoring = setTimeout(() => monitor.click(), 120000);
    } }, "Clap monitor");

    // 10-second recording of exactly what Edwin hears (to send for tuning)
    const rec = h("button", { class: "btn small", onclick: async () => {
      try { await C.mic.start(); } catch { return; }
      rec.disabled = true; C.mic.recorder = [];
      let left = 10; live.textContent = `Recording what Edwin hears — clap twice a few times. ${left}s`;
      const iv = setInterval(() => { left--; live.textContent = `Recording what Edwin hears — clap twice a few times. ${left}s`; if (left > 0) return;
        clearInterval(iv); rec.disabled = false;
        const frames = C.mic.recorder || []; C.mic.recorder = null;
        const n = frames.reduce((a, f) => a + f.length, 0), buf = new ArrayBuffer(44 + n * 2), v = new DataView(buf);
        const w = (o, str) => [...str].forEach((c, i) => v.setUint8(o + i, c.charCodeAt(0)));
        w(0, "RIFF"); v.setUint32(4, 36 + n * 2, true); w(8, "WAVE"); w(12, "fmt "); v.setUint32(16, 16, true); v.setUint16(20, 1, true);
        v.setUint16(22, 1, true); v.setUint32(24, 16000, true); v.setUint32(28, 32000, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true);
        w(36, "data"); v.setUint32(40, n * 2, true);
        let o = 44; for (const f of frames) for (const x of f) { v.setInt16(o, Math.max(-1, Math.min(1, x)) * 32767, true); o += 2; }
        const a = h("a", { href: URL.createObjectURL(new Blob([buf], { type: "audio/wav" })), download: "edwin-claps.wav" }); document.body.append(a); a.click(); a.remove();
        live.textContent = "Saved edwin-claps.wav to your Downloads — you can send it to Claude to tune clap detection for your mic.";
        stopMicIfOff();
      }, 1000);
    } }, "Record 10 s for tuning");
    showInfo();
    wrap.append(h("b", {}, "Clap to wake (from standby)"), info,
      h("div", { class: "row", style: "margin-top:8px;flex-wrap:wrap;gap:8px" }, train, test, monitor, rec, reset), live, log);
    return wrap;
  }
  fill();
  navigator.mediaDevices?.addEventListener?.("devicechange", fill);
  return box;
}

function appsBox(computer) {
  const out = h("div", { style: "grid-column:1/-1" });
  const list = h("div");
  const q = h("input", { type: "text", placeholder: "Search apps and games on " + computer + "…" });
  const kind = h("select", {}, h("option", { value: "" }, "All"), h("option", { value: "game" }, "Games"), h("option", { value: "app" }, "Apps"));
  const load = async (force) => {
    list.textContent = force ? "Scanning… (first scan can take ~20 s)" : "Loading…";
    if (force) await api(`/api/nodes/${encodeURIComponent(computer)}/apps`, { method: "POST", body: { action: "rescan" } });
    const r = await api(`/api/nodes/${encodeURIComponent(computer)}/apps`, { method: "POST", body: { action: "list", query: q.value, kind: kind.value } });
    list.innerHTML = "";
    if (!r.ok) { list.textContent = r.error || "Couldn't list apps."; return; }
    list.append(h("p", { class: "tiny" }, `${r.count} found${r.count > 300 ? " (showing 300)" : ""}`));
    for (const a of r.apps) list.append(h("div", { class: "api-row" },
      h("div", {}, h("span", { class: "n" }, a.name), h("span", { class: "tiny" }, `  ${a.kind} · ${a.source}`)),
      h("button", { class: "btn small", onclick: async () => {
        const x = await api(`/api/nodes/${encodeURIComponent(computer)}/apps`, { method: "POST", body: { action: "launch", name: a.name } });
        toast(x.ok ? x.message : "Couldn't launch", x.error || "", x.ok ? "normal" : "high"); } }, "Launch")));
  };
  q.oninput = () => { clearTimeout(q._t); q._t = setTimeout(() => load(false), 300); };
  kind.onchange = () => load(false);
  const det = h("details", { ontoggle: (e) => { if (e.target.open && !det.dataset.loaded) { det.dataset.loaded = 1; load(false); } } },
    h("summary", {}, "Apps & games"),
    h("p", { class: "tiny" }, "Say “Edwin, launch Phasmophobia” or “open Roblox on the desktop”. Edwin finds Steam and Epic games, Microsoft Store apps and everything in the Start menu."),
    h("div", { class: "row", style: "margin:6px 0" }, q, kind, h("button", { class: "btn small", onclick: () => load(true) }, "Rescan")), list);
  out.append(det);
  return out;
}
