// The assistant can be called anything (Jarvis, Friday, Orion…). The HUD's own wording says "Edwin" in many places,
// so this swaps the word for the chosen name everywhere on screen — titles, buttons, tooltips, settings, toasts —
// while leaving conversations, contacts, code and form values exactly as they are.
let current = "Edwin";
let observer = null;
// whole areas left exactly as they are (conversations, contacts, code, logs)
const SKIP = "#messages, #contacts-list, .ct-table, .ct-form, code, pre, .mon-log, .md-body, [data-keep-name]";
// form fields: only their hint text and tooltips change, never what's typed or selected
const FIELD = "textarea, input, select, option";
const ATTRS = ["title", "placeholder", "aria-label", "alt"];

function swap(s) { return s.replace(/\bEdwin\b/g, current); }

function fixNode(n) {
  if (n.nodeType === 3) {
    const p = n.parentElement;
    if (!p || p.closest(SKIP) || p.closest(FIELD)) return;
    if (n.nodeValue.includes("Edwin")) n.nodeValue = swap(n.nodeValue);
    return;
  }
  if (n.nodeType !== 1 || n.closest(SKIP)) return;
  for (const a of ATTRS) { const v = n.getAttribute(a); if (v && v.includes("Edwin")) n.setAttribute(a, swap(v)); }
  const w = document.createTreeWalker(n, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT);
  for (let x = w.nextNode(); x; x = w.nextNode()) {
    if (x.nodeType === 1) {
      if (x.closest(SKIP)) continue;
      for (const a of ATTRS) { const v = x.getAttribute(a); if (v && v.includes("Edwin")) x.setAttribute(a, swap(v)); }
    } else fixNode(x);
  }
}

export function applyBrand(settings) {
  const name = (settings?.assistant_name || "Edwin").trim() || "Edwin";
  const app = (settings?.app_name ?? "The E.D.W.I.N. Protocol").trim() || name;
  document.title = app;
  const b = document.getElementById("brand-name");
  if (b) b.textContent = app;
  if (name === current) return;
  if (current !== "Edwin") { location.reload(); return; }     // renamed again: start from the original wording
  current = name;
  fixNode(document.body);
  observer?.disconnect();
  observer = new MutationObserver((muts) => {
    for (const m of muts) {
      if (m.type === "characterData") fixNode(m.target);
      else for (const n of m.addedNodes) fixNode(n);
    }
  });
  observer.observe(document.body, { childList: true, subtree: true, characterData: true });
}
export const assistantName = () => current;
