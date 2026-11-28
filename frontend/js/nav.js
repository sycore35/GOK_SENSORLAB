/**
 * GÖK SensorLab - tek gezinme sistemi: hash tabanlı yönlendirme (#/canli, #/osiloskop ...), tema, mobil menü, bildirimler.
 */
(function () {
    "use strict";
    const views = Array.from(document.querySelectorAll(".page-view"));
    const byRoute = {}; views.forEach((v) => { byRoute[v.dataset.route] = v; });
    const body = document.body;

    function closeNav() { body.classList.remove("nav-open"); const b = document.getElementById("nav-toggle"); if (b) b.setAttribute("aria-expanded", "false"); }
    function route() {
        let r = (location.hash || "").replace(/^#\/?/, "").split("?")[0] || "scope";
        if (!r.startsWith("m/") && !byRoute[r]) r = "scope";
        const key = r.startsWith("m/") ? "m" : r;
        const adv = document.getElementById("nav-adv"); if (adv && (r.startsWith("m/") || ["dogrulama", "gunlukler", "ayarlar"].includes(r))) adv.open = true;
        views.forEach((v) => v.classList.toggle("active", v === byRoute[key]));
        document.querySelectorAll(".nav-item").forEach((a) => { if (a.dataset.route === r) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current"); });
        const h = byRoute[key].querySelector("h1");
        document.title = (h ? h.firstChild.textContent.trim() + " — " : "") + "GOK_SENSORLAB";
        closeNav(); window.scrollTo(0, 0);
        window.dispatchEvent(new CustomEvent("gok:view", { detail: { id: byRoute[key].id, route: r } }));
    }
    window.addEventListener("hashchange", route);
    window.GOK = {
        reroute: route,
        route: () => (document.querySelector(".page-view.active") || {}).id || "",
        go: (r) => { location.hash = "#/" + r; },
        toast: function (msg, err) {
            const el = document.createElement("div"); el.className = "toast" + (err ? " err" : ""); el.textContent = msg;
            document.getElementById("toasts").appendChild(el); setTimeout(() => el.remove(), 4500);
        },
    };

    // tema
    const tb = document.getElementById("theme-toggle");
    function syncTheme() { tb.setAttribute("aria-pressed", document.documentElement.getAttribute("data-theme") === "light" ? "true" : "false"); }
    syncTheme();
    tb.addEventListener("click", () => {
        const n = document.documentElement.getAttribute("data-theme") === "light" ? "dark" : "light";
        document.documentElement.setAttribute("data-theme", n);
        try { localStorage.setItem("gok-theme", n); } catch (e) { /* depolama kapalı */ }
        syncTheme(); window.dispatchEvent(new Event("gok:theme")); window.dispatchEvent(new Event("gok:redraw"));
    });

    // mobil menü
    const nt = document.getElementById("nav-toggle");
    nt.addEventListener("click", () => { const open = body.classList.toggle("nav-open"); nt.setAttribute("aria-expanded", open ? "true" : "false"); });
    document.getElementById("scrim").addEventListener("click", closeNav);
    document.addEventListener("keydown", (e) => { if (e.key === "Escape") { closeNav(); document.querySelectorAll(".modal-overlay.active").forEach((m) => m.classList.remove("active")); const sm = document.getElementById("sim-menu"); if (sm) sm.open = false; } });
    // sanal olay menüsü: dışarı tıklayınca kapat
    document.addEventListener("click", (e) => { const sm = document.getElementById("sim-menu"); if (sm && sm.open && !sm.contains(e.target)) sm.open = false; });
    document.getElementById("sim-menu").addEventListener("click", (e) => { if (e.target.closest(".pop button")) e.currentTarget.open = false; });
    window.addEventListener("resize", () => { clearTimeout(window.__rz); window.__rz = setTimeout(() => window.dispatchEvent(new Event("gok:redraw")), 120); });

    route();
})();
