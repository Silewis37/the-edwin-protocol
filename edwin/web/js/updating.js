// "Edwin is updating" — a full-screen progress view that follows an update through backup, install and restart,
// then reloads the HUD on the new version. Shown when you press Update, when you ask Edwin to update himself,
// and on page load if an update is already running.
import { h, api } from "./ui.js";

let active = null;

const LABELS = {
  backup: "Backing up the current version", fetch: "Downloading the new version", libs: "Updating libraries",
  plugins: "Updating plugin libraries", engine: "Refreshing the browser engine", icons: "Refreshing shortcuts and icons",
  restart: "Restarting Edwin", back: "Reconnecting",
};
const ORDER = Object.keys(LABELS);

export async function resumeIfUpdating() {
  try {
    const s = await api("/api/update/status");
    if (s.running) showUpdating({ from: s.version });
  } catch { /* older server or not signed in */ }
}

export function showUpdating({ from = "" } = {}) {
  if (active) return active;
  const t0 = Date.now();
  const rows = Object.fromEntries(ORDER.map((k) => [k, h("li", { class: "pending" }, h("span", { class: "dot" }), h("span", {}, LABELS[k]))]));
  const bar = h("div", { class: "upd-fill" });
  const title = h("h2", {}, "Edwin is updating");
  const sub = h("p", { class: "upd-sub" }, "Please keep this window open. This usually takes one to three minutes.");
  const clock = h("span", { class: "upd-clock" }, "0:00");
  const logPre = h("pre", { class: "upd-log" }, "");
  const actions = h("div", { class: "upd-actions" });
  // Cancel: stops the update; if files were already changed, Edwin puts the backed-up version back.
  let armed = false;
  const cancelBtn = h("button", { class: "btn", type: "button", onclick: async () => {
    if (!armed) {                                     // a second click confirms (a stray click can't cancel)
      armed = true;
      cancelBtn.textContent = "Click again to cancel the update";
      setTimeout(() => { if (armed && !stopped) { armed = false; cancelBtn.textContent = "Cancel update"; } }, 5000);
      return;
    }
    cancelBtn.disabled = true;
    cancelBtn.textContent = "Cancelling…";
    try {
      const r = await api("/api/update/cancel", { method: "POST", body: {} });
      cancelBtn.remove();
      fail(r.message || "Cancelled.");
      title.textContent = "Update cancelled";
    } catch (e) {
      cancelBtn.disabled = false; armed = false; cancelBtn.textContent = "Cancel update";
    }
  } }, "Cancel update");
  actions.append(cancelBtn);
  const box = h("div", { class: "upd-box", role: "status", "aria-live": "polite" },
    h("div", { class: "upd-core" }, h("div", { class: "upd-ring" }), h("div", { class: "upd-ring r2" }), h("div", { class: "upd-dot" }),
      h("div", { class: "upd-check", html: '<svg viewBox="0 0 96 96" aria-hidden="true"><circle class="c" cx="48" cy="48" r="40"/><path class="k" d="M30 49 l12 12 l24 -26"/></svg>' })),
    title, sub,
    h("div", { class: "upd-bar" }, bar),
    h("ol", { class: "upd-steps" }, ...ORDER.map((k) => rows[k])),
    h("div", { class: "upd-meta" }, clock, from ? h("span", {}, `from version ${from}`) : null),
    h("details", { class: "upd-details" }, h("summary", {}, "Show details"), logPre),
    actions);
  const el = h("div", { class: "updating", id: "updating" }, box);
  document.body.append(el);

  let phase = "server";      // server → offline → back
  let stopped = false;

  const setStep = (key, state) => {
    const i = ORDER.indexOf(key);
    ORDER.forEach((k, j) => {
      const r = rows[k];
      if (j < i) r.className = "done";
      else if (j === i) r.className = state;
      else if (r.className !== "done") r.className = "pending";
    });
    const pct = Math.round(((i + (state === "done" ? 1 : 0.5)) / ORDER.length) * 100);
    bar.style.width = `${Math.max(4, Math.min(100, pct))}%`;
  };

  const fail = (msg) => {
    stopped = true;
    cancelBtn.remove();
    el.classList.add("failed");
    title.textContent = "The update didn't finish";
    sub.textContent = (msg || "Something went wrong.") + " Your current version is still installed and your data is untouched.";
    actions.append(
      h("button", { class: "btn", onclick: () => close() }, "Close"),
      h("button", { class: "btn primary", onclick: () => { close(); showUpdating({ from }); api("/api/update", { method: "POST", body: {} }); } }, "Try again"));
    logPre.parentElement.open = true;
  };

  const finish = (version) => {
    stopped = true;
    setStep("back", "done");
    bar.style.width = "100%";
    el.classList.add("finished");
    title.textContent = version ? `Updated to Edwin ${version}` : "Edwin is back";
    sub.textContent = "Back online. Reloading…";
    setTimeout(() => location.reload(), 3000);   // time to see the check mark
  };

  const close = () => { stopped = true; el.remove(); active = null; };

  const tick = async () => {
    if (stopped) return;
    const secs = Math.round((Date.now() - t0) / 1000);
    clock.textContent = `${Math.floor(secs / 60)}:${String(secs % 60).padStart(2, "0")}`;
    if (secs > 420 && phase !== "back") {
      fail("It's taking much longer than usual.");
      sub.textContent += " If Edwin doesn't come back, right-click the tray icon → Restart Edwin. The update log is at data\\update.log.";
      return;
    }
    if (phase === "server") {
      try {
        const s = await api("/api/update/status");
        if (s.log) logPre.textContent = s.log;
        if (s.failed) return fail(s.error);
        if (s.current) setStep(s.current, "active");
        cancelBtn.hidden = !s.can_cancel && !armed;
        if (s.restarting || (s.done && !s.running)) { phase = "offline"; cancelBtn.remove(); setStep("restart", "active"); sub.textContent = "Restarting with the new version…"; }
      } catch {
        phase = "offline";       // server went down: it's restarting
        setStep("restart", "active");
        sub.textContent = "Restarting with the new version…";
      }
    } else if (phase === "offline") {
      try {
        const r = await fetch("/health", { cache: "no-store" });
        if (r.ok) {
          const hv = await r.json();
          if (hv.boot && boot0 && hv.boot === boot0) {
            // the old Edwin hasn't exited yet — keep watching for a failure
            const s = await api("/api/update/status").catch(() => null);
            if (s && s.failed) return fail(s.error);
          } else {
            phase = "back";
            setStep("back", "active");
            return finish(hv.version);
          }
        }
      } catch { /* still down */ }
    }
    setTimeout(tick, phase === "offline" ? 1500 : 1000);
  };
  let boot0 = null;   // identifies the running Edwin process; a new value means he restarted
  fetch("/health", { cache: "no-store" }).then((r) => r.json()).then((x) => { boot0 = x.boot || null; }).catch(() => {});
  setStep("backup", "active");
  setTimeout(tick, 600);
  active = { close };
  return active;
}
