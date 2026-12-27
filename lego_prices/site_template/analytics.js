// Counts clicks to shops as GoatCounter events, so we can see which shops and buttons people use.
document.addEventListener("click", (e) => {
  const a = e.target.closest("a[href^='http']");
  if (!a || new URL(a.href).hostname === location.hostname || !window.goatcounter || !window.goatcounter.count) return;
  window.goatcounter.count({ path: `klik: ${a.textContent.trim().slice(0, 60)}`, title: location.pathname, event: true });
});

// Offer links point at the plain shop page and carry the affiliate link in data-aff (see affiliate_fields in
// site.py). It replaces href only when a person acts on the link, so crawlers that open every href on a page
// do not show up as affiliate clicks without sales. Pointer and key events come before the browser follows
// the link; contextmenu covers "open in a new tab" from the menu.
const useAffiliate = (e) => {
  const a = e.target.closest && e.target.closest("a[data-aff]");
  if (a) a.href = a.dataset.aff;
};
for (const type of ["pointerdown", "mousedown", "touchstart", "contextmenu", "click", "auxclick"]) {
  document.addEventListener(type, useAffiliate, { capture: true, passive: true });
}
document.addEventListener("keydown", (e) => { if (e.key === "Enter") useAffiliate(e); }, true);
