/**
 * GOK_SENSORLAB — Türkçe / English dil seçimi.
 * Kaynak dil Türkçe; İngilizce sözlük /js/i18n_en.json (TR -> EN birebir eşleme).
 * Metin düğümleri ve title/placeholder/aria-label öznitelikleri çevrilir; sonradan eklenen içerik
 * MutationObserver ile anında çevrilir. Türkçeye dönüşte özgün metin geri yüklenir.
 */
window.I18N = (function () {
    "use strict";
    const KEY = "gok-lang", ATTRS = ["title", "placeholder", "aria-label"];
    let lang = "tr", dict = {}, ready = null, obs = null, busy = false;
    try { lang = new URLSearchParams(location.search).get("lang") || localStorage.getItem(KEY) || "tr"; } catch (e) { /* */ }
    if (lang !== "en" && lang !== "tr") lang = "tr";
    const ORIG = new WeakMap();      // Text -> özgün metin
    const ORIG_A = new WeakMap();    // Element -> {attr: özgün}
    const WROTE = new WeakMap();     // Text -> motorun yazdığı son değer (kendi değişikliğimizi tanımak için)

    function t(s) {
        if (lang !== "en" || s == null) return s;
        const k = String(s), v = dict[k] || dict[k.trim()];
        return v == null ? s : v;
    }
    function skip(el) { return !el || /^(SCRIPT|STYLE|CODE|TEXTAREA|CANVAS|svg|use)$/i.test(el.nodeName) || (el.closest && el.closest("[data-no-i18n]")); }

    function trText(node) {
        const cur = node.data, raw = ORIG.has(node) ? ORIG.get(node) : cur;
        if (lang === "en") {
            const k = raw.trim(); if (!k) return;
            let v = dict[k];
            if (v == null) {   // "1332 uygulandı", "Kalan: 12 gün" gibi sayı önek/sonekli metinler
                const m = /^([-+±]?[\d.,%/:]+\s+)?(.*?)(\s*[:]?\s*[-+±]?[\d.,%/]+)?$/.exec(k);
                if (m && m[2] && dict[m[2]] != null && (m[1] || m[3])) v = (m[1] || "") + dict[m[2]] + (m[3] || "");
            }
            if (v == null) {   // "İvmeölçer X (yatak) (g)" gibi: ad + parantezli birim/kimlik
                const m = /^(.+?) (\([^()]*\))$/.exec(k);
                if (m && dict[m[1]] != null) v = dict[m[1]] + " " + m[2];
            }
            if (v == null && k.includes(" · ")) {   // "Sanal · Sinüs" gibi birleşik etiketler: parça parça
                const parts = k.split(" · "), tr = parts.map((p) => (dict[p] != null ? dict[p] : p));
                if (tr.some((x, i) => x !== parts[i])) v = tr.join(" · ");
            }
            if (v == null) { if (ORIG.has(node) && cur !== raw && dict[raw.trim()] == null) ORIG.delete(node); return; }
            if (!ORIG.has(node)) ORIG.set(node, cur);
            const out = raw.replace(k, v);
            if (cur !== out) { node.data = out; WROTE.set(node, out); }
        } else if (ORIG.has(node)) {
            if (cur !== raw) { node.data = raw; WROTE.set(node, raw); }
            ORIG.delete(node);
        }
    }
    function trAttrs(el) {
        let o = ORIG_A.get(el);
        for (const a of ATTRS) {
            if (!el.hasAttribute || !el.hasAttribute(a)) continue;
            const cur = el.getAttribute(a), raw = o && a in o ? o[a] : cur;
            if (lang === "en") {
                const v = dict[raw.trim()]; if (v == null) continue;
                if (!o) { o = {}; ORIG_A.set(el, o); } if (!(a in o)) o[a] = cur;
                if (cur !== v) el.setAttribute(a, v);
            } else if (o && a in o) { if (cur !== o[a]) el.setAttribute(a, o[a]); delete o[a]; }
        }
    }
    function apply(root) {
        root = root || document.body; if (!root) return;
        busy = true;
        try {
            if (root.nodeType === 3) { if (!skip(root.parentNode)) trText(root); return; }
            if (skip(root)) return;
            if (root.nodeType === 1) trAttrs(root);
            const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT, {
                acceptNode: (n) => (n.nodeType === 1 ? (skip(n) ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT) : NodeFilter.FILTER_ACCEPT),
            });
            let n; while ((n = w.nextNode())) { if (n.nodeType === 3) trText(n); else trAttrs(n); }
        } finally { busy = false; }
    }
    function observe() {
        if (obs) return;
        obs = new MutationObserver((muts) => {
            if (busy || lang !== "en") return;
            for (const m of muts) {
                if (m.type === "childList") m.addedNodes.forEach((n) => apply(n));
                else if (m.type === "characterData") { if (WROTE.get(m.target) === m.target.data) continue; busy = true; try { ORIG.delete(m.target); if (!skip(m.target.parentNode)) trText(m.target); } finally { busy = false; } }
                else if (m.type === "attributes" && ATTRS.includes(m.attributeName)) { const o = ORIG_A.get(m.target); if (o && dict[o[m.attributeName]] === m.target.getAttribute(m.attributeName)) continue; if (o) delete o[m.attributeName]; busy = true; try { trAttrs(m.target); } finally { busy = false; } }
            }
        });
        obs.observe(document.body, { childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: ATTRS });
    }
    function load() {
        if (!ready) ready = fetch("/js/i18n_en.json").then((r) => (r.ok ? r.json() : {})).catch(() => ({})).then((d) => { dict = d || {}; });
        return ready;
    }
    async function set(l) {
        lang = l === "en" ? "en" : "tr";
        try { localStorage.setItem(KEY, lang); } catch (e) { /* */ }
        document.documentElement.lang = lang;
        if (lang === "en") await load();
        apply(document.body); if (lang === "en") observe();
        document.title = t(document.title.split(" — ")[0]) + " — GOK_SENSORLAB";
        syncBtn();
        window.dispatchEvent(new Event("gok:lang"));
    }
    function syncBtn() {
        document.querySelectorAll("[data-lang-btn]").forEach((b) => b.setAttribute("aria-pressed", b.dataset.langBtn === lang ? "true" : "false"));
    }
    function init() {
        document.querySelectorAll("[data-lang-btn]").forEach((b) => b.addEventListener("click", () => set(b.dataset.langBtn)));
        syncBtn();
        if (lang === "en") set("en");
    }
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init); else init();
    return { t, set, get lang() { return lang; }, apply, load };
})();
