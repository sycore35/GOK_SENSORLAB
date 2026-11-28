/**
 * GOK_SENSORLAB — System Dashboard (Modül 01) özel kontrol paneli.
 * Canlı kanal izleri (/api/lab/snapshot, 4 Hz), sistem KPI'ları (Modül 01 overview, 3 s),
 * 12 kategori kapsam matrisi, alarm/etkinlik özetleri ve hızlı eylemler.
 */
window.SuiteDash = (function () {
    "use strict";
    const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
    const fmt = (x) => (typeof x === "number" ? (window.LabCore ? LabCore.fmt(x) : String(+x.toPrecision(4))) : x == null ? "—" : String(x));
    const T = (s) => (window.I18N ? I18N.t(s) : s);
    const css = (n) => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
    const run = (tool, body) => fetch(`/api/suite/modules/dashboard/run/${tool}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) }).then((r) => r.json());
    let timers = [], host = null, alive = false;

    function stop() { alive = false; timers.forEach(clearInterval); timers = []; }

    function render(el, CAT) {
        stop(); host = el; alive = true;
        const mods = CAT.modules, feat = mods.reduce((a, m) => ({ t: a.t + m.features_total, i: a.i + m.features_implemented, h: a.h + m.features_hardware, p: a.p + m.features_planned }), { t: 0, i: 0, h: 0, p: 0 });
        const tools = mods.reduce((a, m) => a + m.tools, 0), cov = feat.i / Math.max(1, feat.t);
        el.innerHTML = `
        <section class="dash-hero">
            <div class="dh-main">
                <div class="dh-kicker"><span class="led ok pulse" id="dh-led"></span><span id="dh-state">Sistem çalışıyor</span><span class="dh-sep">·</span><span class="mono" id="dh-clock"></span></div>
                <div class="dh-title">Universal Data Acquisition<br>&amp; Measurement Engineering</div>
                <div class="dh-stats">
                    <div><b class="num">${mods.length}</b><span>modül</span></div>
                    <div><b class="num">${CAT.categories.length}</b><span>kategori</span></div>
                    <div><b class="num">${tools}</b><span>analiz aracı</span></div>
                    <div><b class="num">${feat.t}</b><span>özellik</span></div>
                </div>
            </div>
            <div class="dh-ring" title="Uygulanan özellik oranı">
                <svg viewBox="0 0 120 120" aria-hidden="true"><circle cx="60" cy="60" r="52" class="r-bg"/><circle cx="60" cy="60" r="52" class="r-hw" style="stroke-dasharray:${(feat.i + feat.h) / feat.t * 326.7} 326.7"/><circle cx="60" cy="60" r="52" class="r-ok" style="stroke-dasharray:${cov * 326.7} 326.7"/></svg>
                <div class="dh-ring-txt"><b class="num">${(cov * 100).toFixed(0)}%</b><span>uygulandı</span></div>
                <ul class="dh-legend"><li><i class="ok"></i>${feat.i} uygulandı</li><li><i class="hw"></i>${feat.h} donanım/SDK</li><li><i class="pl"></i>${feat.p} planlı</li></ul>
            </div>
        </section>

        <div class="dash-actions">
            <a class="btn primary" href="#/osiloskop"><svg class="ic"><use href="#i-scope"/></svg>Osiloskop</a>
            <button class="btn" type="button" data-q="measure"><svg class="ic"><use href="#i-play"/></svg>Hızlı ölçüm</button>
            <button class="btn" type="button" data-q="scan"><svg class="ic"><use href="#i-refresh"/></svg>Cihazları tara</button>
            <a class="btn" href="#/m/fft"><svg class="ic"><use href="#i-bars"/></svg>FFT</a>
            <a class="btn" href="#/m/vibration"><svg class="ic"><use href="#i-gauge"/></svg>Titreşim</a>
            <a class="btn" href="#/dogrulama"><svg class="ic"><use href="#i-check"/></svg>Doğrulama</a>
            <span class="dash-qres muted small" id="dash-qres" aria-live="polite"></span>
        </div>

        <section class="dash-live" aria-label="Canlı kanallar"><div class="dl-head"><h2>Canlı kanallar</h2><span class="sub" id="dl-sub">son 2 s</span><span class="push"><a class="btn small ghost" href="#/m/hardware">Donanım</a><a class="btn small ghost" href="#/m/channels">Kanallar</a></span></div><div class="dl-grid" id="dl-grid"></div></section>

        <div class="kpis dash-kpis" id="dash-kpis"></div>

        <section class="dash-cats" aria-label="Kategori kapsamı"><div class="dl-head"><h2>Platform haritası</h2><span class="sub">12 kategori · 70 modül · özellik kapsamı</span></div>
            <div class="dc-grid">${CAT.categories.map((c) => {
                const ms = [...new Set(c.items.map((i) => i.module_id))].map((id) => mods.find((m) => m.id === id)).filter(Boolean);
                const t = ms.reduce((a, m) => a + m.features_total, 0), ok = ms.reduce((a, m) => a + m.features_implemented, 0), hw = ms.reduce((a, m) => a + m.features_hardware, 0);
                return `<a class="dc" href="#/${c.items[0].route}"><div class="dc-top"><span class="dc-num">${c.num}</span><span class="dc-n num">${ms.length}</span></div><div class="dc-name">${esc(c.name)}</div><div class="dc-tr">${esc(c.tr)}</div>
                    <div class="dc-bar"><i class="ok" style="width:${ok / t * 100}%"></i><i class="hw" style="width:${hw / t * 100}%"></i></div><div class="dc-foot"><span>${ok}/${t}</span><span>${ms.map((m) => String(m.id).padStart(2, "0")).slice(0, 6).join(" ")}${ms.length > 6 ? " …" : ""}</span></div></a>`;
            }).join("")}</div></section>

        <div class="dash-two">
            <section class="panel"><div class="panel-h"><h2>Alarm merkezi</h2><span class="push" id="dash-alarm-sum"></span></div><div id="dash-alarms" class="dash-list"><p class="muted">Yükleniyor…</p></div></section>
            <section class="panel"><div class="panel-h"><h2>Son etkinlik</h2></div><div id="dash-activity" class="dash-list"><p class="muted">Yükleniyor…</p></div></section>
        </div>`;
        el.querySelectorAll("[data-q]").forEach((b) => b.addEventListener("click", () => quick(b.dataset.q, b)));
        tickClock(); timers.push(setInterval(tickClock, 1000));
        refreshOverview(); timers.push(setInterval(refreshOverview, 3000));
        refreshLive(); timers.push(setInterval(refreshLive, 333));
        refreshLists(); timers.push(setInterval(refreshLists, 10000));
    }

    function tickClock() { const c = document.getElementById("dh-clock"); if (c) c.textContent = new Date().toLocaleTimeString("tr-TR"); }

    async function quick(action, btn) {
        btn.disabled = true; const out = document.getElementById("dash-qres"); out.textContent = "Çalışıyor…";
        try { const r = await run("quick", { action }); out.textContent = (r.kpis || []).slice(0, 4).map((k) => `${k.label}: ${fmt(k.value)} ${k.unit || ""}`).join(" · ") || (r.notes || [])[0] || "Tamam"; refreshOverview(); }
        catch (e) { out.textContent = "Hata: " + e.message; } finally { btn.disabled = false; }
    }

    async function refreshOverview() {
        if (!alive) return;
        try {
            const r = await run("overview");
            const box = document.getElementById("dash-kpis"); if (!box) return;
            box.innerHTML = r.kpis.map((k) => `<div class="kpi ${k.status || ""}"><span class="k">${esc(k.label)}</span><span class="v num">${esc(fmt(k.value))}<small>${esc(k.unit || "")}</small></span></div>`).join("");
            const bad = r.kpis.some((k) => k.status === "alarm"), warn = r.kpis.some((k) => k.status === "warn");
            const led = document.getElementById("dh-led"); led.className = "led pulse " + (bad ? "alarm" : warn ? "warn" : "ok");
            document.getElementById("dh-state").textContent = bad ? "Alarm var" : warn ? "Uyarı var" : "Sistem çalışıyor";
        } catch (e) { /* sunucu yeniden başlıyor olabilir */ }
    }

    const spark = {}; let META = null, metaAt = 0;
    async function refreshLive() {
        if (!alive || document.hidden) return;
        if (!META || Date.now() - metaAt > 3000) {
            try { META = {}; (await fetch("/api/lab/channels").then((r) => r.json())).channels.forEach((c) => { META[c.id] = c; }); metaAt = Date.now(); } catch (e) { META = META || {}; }
        }
        const active = Object.values(META).filter((c) => c.active !== false).map((c) => c.id);
        let s = { channels: {} };
        if (active.length) { try { s = await fetch("/api/lab/snapshot?window=2&max_points=300&channels=" + encodeURIComponent(active.join(","))).then((r) => r.json()); } catch (e) { return; } }
        Object.keys(spark).forEach((id) => { if (!(s.channels || {})[id]) { spark[id].el.remove(); delete spark[id]; } });
        const grid = document.getElementById("dl-grid"); if (!grid) return;
        const ids = Object.keys(s.channels || {}).sort((a, b) => ((META[a] || {}).sensor || "~").localeCompare((META[b] || {}).sensor || "~") || a.localeCompare(b));
        if (!ids.length) { if (!grid.querySelector(".dash-nosrc")) {
                grid.innerHTML = `<div class="dash-nosrc"><svg class="ic"><use href="#i-link"/></svg><div><b>${T("Veri kaynağı bağlı değil")}</b><p>${T("Sensör verisi için ESP32, Arduino, STM32, datalogger, Modbus RTU, ağ akışı veya NI-DAQ bağlayın. Donanım yoksa test için sanal sensörü başlatabilirsiniz.")}</p></div>
                    <div class="dn-act"><a class="btn primary" href="#/kaynak">${T("Sensör bağla")}</a><button class="btn" type="button" id="dn-virt">${T("Sanal sensörü başlat")}</button></div></div>`;
                document.getElementById("dn-virt").addEventListener("click", () => window.GOKSources && GOKSources.toggleVirtual());
                Object.keys(spark).forEach((k) => delete spark[k]);
            }
            const sub0 = document.getElementById("dl-sub"); if (sub0) sub0.textContent = T("kaynak yok");
            return; }
        if (grid.querySelector(".dash-nosrc")) grid.innerHTML = "";
        const types = new Set(ids.map((i) => (META[i] || {}).sensor || "Diğer"));
        const sub = document.getElementById("dl-sub"); if (sub) sub.textContent = `${ids.length} ${T("kanal")} · ${types.size} ${T("sensör türü")} · ${T("son 2 s")}`;
        ids.forEach((id, k) => {
            let card = spark[id]; const m = META[id] || {};
            if (!card || !card.el.isConnected) {
                const el = document.createElement("div"); el.className = "dl-card";
                el.innerHTML = `<div class="dl-top"><span class="dl-sw" style="background:var(--ch${(k % 6) + 1})"></span><span class="dl-name" title="${esc(id)}">${esc(m.name || id)}</span><span class="dl-fs mono"></span></div><div class="dl-sensor" lang="en">${esc(m.sensor || "")}${m.simulated ? " · sanal" : ""}</div><div class="dl-val num"><b></b><small></small></div><canvas></canvas><div class="dl-meta mono"></div>`;
                grid.appendChild(el); card = spark[id] = { el, col: `--ch${(k % 6) + 1}` };
            }
            const ch = s.channels[id], st = ch.stats || {};
            card.el.querySelector(".dl-fs").textContent = ch.fs ? fmt(ch.fs) + " Hz" : "";
            card.el.querySelector(".dl-val b").textContent = fmt(ch.v.length ? ch.v[ch.v.length - 1] : null);
            card.el.querySelector(".dl-val small").textContent = ch.unit || "";
            card.el.querySelector(".dl-meta").textContent = `Vpp ${fmt(st.peak_to_peak)}  RMS ${fmt(st.rms)}  CF ${fmt(st.crest_factor)}`;
            draw(card.el.querySelector("canvas"), ch, css(card.col));
        });
    }
    function draw(cv, ch, col) {
        const dpr = devicePixelRatio || 1, W = cv.clientWidth || 260, H = 64;
        if (cv.width !== W * dpr) { cv.width = W * dpr; cv.height = H * dpr; }
        const g = cv.getContext("2d"); g.setTransform(dpr, 0, 0, dpr, 0, 0); g.clearRect(0, 0, W, H);
        const v = ch.v, t = ch.t; if (v.length < 2) return;
        let lo = Infinity, hi = -Infinity; v.forEach((x) => { if (x < lo) lo = x; if (x > hi) hi = x; }); if (hi === lo) { hi += 1; lo -= 1; }
        const t0 = t[0], t1 = t[t.length - 1] || t0 + 1, px = (x) => (x - t0) / (t1 - t0 || 1) * W, py = (y) => H - 4 - (y - lo) / (hi - lo) * (H - 8);
        g.strokeStyle = css("--plot-grid"); g.beginPath(); g.moveTo(0, H / 2 + .5); g.lineTo(W, H / 2 + .5); g.stroke();
        const grd = g.createLinearGradient(0, 0, 0, H); grd.addColorStop(0, col + "55"); grd.addColorStop(1, col + "00");
        g.beginPath(); v.forEach((y, i) => (i ? g.lineTo(px(t[i]), py(y)) : g.moveTo(px(t[i]), py(y))));
        g.strokeStyle = col; g.lineWidth = 1.4; g.stroke();
        g.lineTo(W, H); g.lineTo(0, H); g.closePath(); g.fillStyle = grd; g.fill();
    }

    async function refreshLists() {
        if (!alive) return;
        try {
            const [al, ac] = await Promise.all([run("alarms"), run("activity")]);
            const rowsOf = (r) => r.tables.flatMap((t) => t.rows.slice(0, 4).map((row) => ({ t: t.title, row })));
            const A = rowsOf(al), B = rowsOf(ac);
            document.getElementById("dash-alarm-sum").innerHTML = al.kpis.map((k) => `<span class="chip ${k.status === "alarm" ? "err" : k.status === "warn" ? "warn" : "ok"}">${esc(k.label)}: ${fmt(k.value)}</span>`).join("");
            document.getElementById("dash-alarms").innerHTML = A.length ? A.map((x) => `<div class="dl-row"><span class="chip warn plain">${esc(x.t)}</span>${x.row.map((c) => `<span>${esc(fmt(c))}</span>`).join("")}</div>`).join("") : '<div class="dash-empty"><span class="led ok"></span>Etkin alarm, vadesi geçen kalibrasyon veya donanım hatası yok.</div>';
            document.getElementById("dash-activity").innerHTML = (ac.kpis.length ? `<div class="dash-mini">${ac.kpis.map((k) => `<div><b class="num">${fmt(k.value)}</b><span>${esc(k.label)}</span></div>`).join("")}</div>` : "") +
                (B.length ? B.map((x) => `<div class="dl-row"><span class="chip plain">${esc(x.t)}</span>${x.row.slice(0, 3).map((c) => `<span>${esc(fmt(c))}</span>`).join("")}</div>`).join("") : '<p class="muted">Henüz kayıt, deney veya rapor yok.</p>');
        } catch (e) { /* */ }
    }

    window.addEventListener("gok:sources", () => { META = null; refreshLive(); });
    window.addEventListener("gok:redraw", () => { Object.keys(spark).forEach((k) => delete spark[k]); const g = document.getElementById("dl-grid"); if (g) g.innerHTML = ""; });
    return { render, stop };
})();
