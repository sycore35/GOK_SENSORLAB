/**
 * GOK SensorScope — dijital osiloskop ekranı (#/scope).
 * 10×8 bölmeli ekran, 4 kanal (CH1 sarı, CH2 camgöbeği, CH3 macenta, CH4 yeşil), V/div + ofset + AC/DC,
 * zaman tabanı (s/div), tetik (kaynak, kenar, seviye, Auto/Normal/Single), RUN/STOP, AUTO SET,
 * zaman/gerilim imleçleri, kalıcılık, otomatik ölçümler, PNG/CSV dışa aktarma.
 * Veri: /api/lab/snapshot (canlı halka tampon). Tetik hizalama ve ölçümler tarayıcıda yapılır.
 */
(function () {
    "use strict";
    const $ = (s, r) => (r || document).querySelector(s);
    const T = (s) => (window.I18N ? I18N.t(s) : s);
    const css = (n) => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
    const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
    const DIVX = 10, DIVY = 8, COLORS = ["--ch1", "--ch2", "--ch3", "--ch4"];
    const STEPS = [];      // 1-2-5 dizisi
    for (let e = -6; e <= 4; e++) for (const m of [1, 2, 5]) STEPS.push(+(m * 10 ** e).toPrecision(3));
    const TDIV = STEPS.filter((x) => x >= 50e-6 && x <= 5);
    const VDIV = STEPS.filter((x) => x >= 1e-3 && x <= 1e4);

    const S = {
        run: true, single: false, armed: true, tdiv: 0.002, pre: 0.5, persist: false, cursor: "off",
        trig: { src: 0, edge: "rising", level: 0, mode: "auto" },
        ch: [0, 1, 2, 3].map((i) => ({ on: i < 2, id: "", vdiv: 0.5, off: 0, ac: false })),
        channels: [], frame: null, timer: null, cur: { td: [-2, 2], v: [1, -1] }, drag: null, trigd: false, lastTrig: 0,
    };
    try { Object.assign(S, JSON.parse(localStorage.getItem("gok-scope") || "{}"), { run: true, frame: null, channels: [], timer: null, drag: null }); } catch (e) { /* */ }
    try {   // paylaşılabilir ayar bağlantısı: ?trig=normal&tdiv=0.005
        const q = new URLSearchParams(location.search);
        if (["auto", "normal", "single"].includes(q.get("trig"))) S.trig.mode = q.get("trig");
        if (q.get("tdiv") && TDIV.includes(+q.get("tdiv"))) S.tdiv = +q.get("tdiv");
    } catch (e) { /* */ }
    if (!S.cur || !Array.isArray(S.cur.td)) S.cur = { td: [-2, 2], v: [1, -1] };   // eski kayıtlı biçim
    const save = () => { try { const { frame, channels, timer, drag, ...k } = S; localStorage.setItem("gok-scope", JSON.stringify(k)); } catch (e) { /* */ } };

    // ------------------------------------------------------------- biçim yardımcıları
    function eng(x, unit) {
        if (x == null || !isFinite(x)) return "—";
        const a = Math.abs(x), P = [[1e6, "M"], [1e3, "k"], [1, ""], [1e-3, "m"], [1e-6, "µ"], [1e-9, "n"]];
        if (unit && !/^(V|A|s|Hz|Pa|g)$/.test(unit)) return (+x.toPrecision(4)).toString() + " " + unit;
        for (const [f, p] of P) if (a >= f || f === 1e-9) return (+(x / f).toPrecision(4)) + " " + p + (unit || "");
        return x.toPrecision(4);
    }
    const chUnit = (c) => (S.channels.find((x) => x.id === c.id) || {}).display_unit || "V";
    const chName = (c) => (S.channels.find((x) => x.id === c.id) || {}).name || c.id;

    // ------------------------------------------------------------- ölçümler
    function measure(t, v) {
        const n = v.length; if (n < 4) return null;
        let mx = -Infinity, mn = Infinity, s = 0, s2 = 0;
        for (let i = 0; i < n; i++) { const x = v[i]; if (x > mx) mx = x; if (x < mn) mn = x; s += x; s2 += x * x; }
        const mean = s / n, rms = Math.sqrt(s2 / n), acrms = Math.sqrt(Math.max(0, s2 / n - mean * mean)), pp = mx - mn;
        const mid = (mx + mn) / 2, hy = pp * 0.1; let st = v[0] > mid ? 1 : -1; const ups = [], downs = [];
        for (let i = 1; i < n; i++) {
            if (st < 0 && v[i] > mid + hy) { st = 1; ups.push(t[i - 1] + (t[i] - t[i - 1]) * ((mid - v[i - 1]) / ((v[i] - v[i - 1]) || 1))); }
            else if (st > 0 && v[i] < mid - hy) { st = -1; downs.push(t[i]); }
        }
        let per = null, duty = null, rise = null;
        if (ups.length >= 2 && pp > 1e-12) {
            per = (ups[ups.length - 1] - ups[0]) / (ups.length - 1);
            let hi = 0; for (let i = 0; i < n; i++) if (v[i] > mid) hi++;
            duty = hi / n * 100;
            const lo10 = mn + 0.1 * pp, hi90 = mn + 0.9 * pp; let a = null;      // ilk yükselen kenarın 10–90 %
            for (let i = 1; i < n; i++) { if (a == null && v[i - 1] <= lo10 && v[i] > lo10) a = t[i]; if (a != null && v[i] >= hi90) { rise = t[i] - a; break; } }
        }
        return { max: mx, min: mn, pp, mean, rms, acrms, freq: per ? 1 / per : null, per, duty, rise, crest: rms ? Math.max(Math.abs(mx), Math.abs(mn)) / rms : null };
    }

    // ------------------------------------------------------------- tetik
    function findTrigger(t, v, level, edge, tMin, tMax) {
        // tMax'tan geriye doğru, [tMin, tMax] aralığındaki en son geçiş (en yeni görüntü)
        for (let i = v.length - 1; i > 0; i--) {
            if (t[i] > tMax) continue; if (t[i] < tMin) break;
            const a = v[i - 1], b = v[i];
            if ((edge === "rising" && a < level && b >= level) || (edge === "falling" && a > level && b <= level)) {
                return t[i - 1] + (t[i] - t[i - 1]) * ((level - a) / ((b - a) || 1));
            }
        }
        return null;
    }

    // ------------------------------------------------------------- veri döngüsü
    async function tick() {
        if (!S.run || document.hidden || GOK.route() !== "view-scope") return;
        const on = S.ch.filter((c) => c.on && c.id);
        if (!on.length) { S.frame = null; draw(); return; }
        const span = DIVX * S.tdiv, win = Math.min(60, Math.max(span * 2.2, 0.6));   // seyrek olayları (darbe) yakalamak için ≥0,6 s geçmişte tetik ara
        let snap;
        try {
            const ids = [...new Set(on.map((c) => c.id).concat(S.ch[S.trig.src].id ? [S.ch[S.trig.src].id] : []))];
            snap = await fetch(`/api/lab/snapshot?window=${win}&max_points=5000&channels=${encodeURIComponent(ids.join(","))}`).then((r) => r.json());
        } catch (e) { return; }
        const tc = S.ch[S.trig.src], tsig = tc && snap.channels[tc.id];
        let t0 = null;
        if (tsig && tsig.t.length > 8 && S.trig.mode !== "free") {
            const post = (1 - S.pre) * span, pre = S.pre * span, tEnd = tsig.t[tsig.t.length - 1];
            t0 = findTrigger(tsig.t, tsig.v, S.trig.level, S.trig.edge, tEnd - win + pre, tEnd - post);
        }
        S.trigd = t0 != null;
        if (t0 == null) {
            if (S.trig.mode === "normal" || (S.trig.mode === "single")) { draw(); return; }   // tetik bekle, son kareyi tut
            if (S.frame && Date.now() - S.lastTrig < 1500) { S.trigd = true; draw(); return; }  // AUTO: son tetikli kareyi kısa süre tut
            const ends = Object.values(snap.channels).map((c) => (c.t.length ? c.t[c.t.length - 1] : 0));
            t0 = Math.min(...ends) - (1 - S.pre) * span;                                     // AUTO: serbest koşu
        } else S.lastTrig = Date.now();
        const fr = { t0, span, ch: {} };
        for (const c of on) {
            const d = snap.channels[c.id]; if (!d) continue;
            const a = t0 - S.pre * span, b = t0 + (1 - S.pre) * span, tt = [], vv = [];
            for (let i = 0; i < d.t.length; i++) if (d.t[i] >= a && d.t[i] <= b) { tt.push(d.t[i] - t0); vv.push(d.v[i]); }
            fr.ch[c.id] = { t: tt, v: vv, fs: d.fs, m: measure(tt, vv) };
        }
        S.frame = fr;
        if (S.trig.mode === "single" && S.trigd) { S.run = false; syncRun(); }
        draw(); renderMeas();
    }

    // ------------------------------------------------------------- çizim
    let cv, g, W, H, box;
    function draw() {
        if (!cv) return;
        const dpr = devicePixelRatio || 1; W = cv.clientWidth; H = Math.round(W * 0.6);
        if (cv.width !== Math.round(W * dpr) || cv.height !== Math.round(H * dpr)) { cv.width = W * dpr; cv.height = H * dpr; cv.style.height = H + "px"; }
        g.setTransform(dpr, 0, 0, dpr, 0, 0);
        box = { x: 26, y: 28, w: W - 52, h: H - 56 };
        const bg = css("--plot-bg") || "#0c0c0d";
        if (S.persist && S.frame) { g.fillStyle = bg + "40"; g.fillRect(0, 0, W, H); } else { g.fillStyle = bg; g.fillRect(0, 0, W, H); }
        const dx = box.w / DIVX, dy = box.h / DIVY;
        // ızgara: noktalı bölmeler + orta eksen çentikleri
        g.strokeStyle = css("--plot-grid"); g.lineWidth = 1; g.setLineDash([1, 3]);
        for (let i = 1; i < DIVX; i++) { const x = Math.round(box.x + i * dx) + .5; g.beginPath(); g.moveTo(x, box.y); g.lineTo(x, box.y + box.h); g.stroke(); }
        for (let j = 1; j < DIVY; j++) { const y = Math.round(box.y + j * dy) + .5; g.beginPath(); g.moveTo(box.x, y); g.lineTo(box.x + box.w, y); g.stroke(); }
        g.setLineDash([]); g.strokeStyle = css("--plot-grid-major");
        const cx = box.x + box.w / 2, cy = box.y + box.h / 2;
        for (let i = 0; i <= DIVX * 5; i++) { const x = Math.round(box.x + i * dx / 5) + .5; g.beginPath(); g.moveTo(x, cy - 3); g.lineTo(x, cy + 3); g.stroke(); }
        for (let j = 0; j <= DIVY * 5; j++) { const y = Math.round(box.y + j * dy / 5) + .5; g.beginPath(); g.moveTo(cx - 3, y); g.lineTo(cx + 3, y); g.stroke(); }
        g.strokeRect(box.x + .5, box.y + .5, box.w, box.h);
        const span = DIVX * S.tdiv, px = (t) => box.x + (t / span + S.pre) * box.w;
        // izler
        g.save(); g.beginPath(); g.rect(box.x, box.y, box.w, box.h); g.clip();
        S.ch.forEach((c, k) => {
            if (!c.on || !c.id || !S.frame || !S.frame.ch[c.id]) return;
            const d = S.frame.ch[c.id], mean = c.ac && d.m ? d.m.mean : 0;
            const py = (v) => cy - ((v - mean) / c.vdiv + c.off) * dy;
            g.strokeStyle = css(COLORS[k]); g.lineWidth = 1.4; g.shadowColor = css(COLORS[k]); g.shadowBlur = 4;
            g.beginPath(); d.t.forEach((t, i) => { const x = px(t), y = py(d.v[i]); i ? g.lineTo(x, y) : g.moveTo(x, y); }); g.stroke();
            g.shadowBlur = 0;
        });
        g.restore();
        // kanal toprak işaretleri (sol) ve tetik seviyesi (sağ), tetik konumu (üst)
        g.font = "600 10px " + css("--font-mono");
        S.ch.forEach((c, k) => {
            if (!c.on || !c.id) return; const y = cy - c.off * dy;
            if (y < box.y || y > box.y + box.h) return;
            g.fillStyle = css(COLORS[k]); g.beginPath(); g.moveTo(box.x - 2, y); g.lineTo(box.x - 14, y - 7); g.lineTo(box.x - 24, y - 7); g.lineTo(box.x - 24, y + 7); g.lineTo(box.x - 14, y + 7); g.closePath(); g.fill();
            g.fillStyle = "#000"; g.fillText(String(k + 1), box.x - 21, y + 4);
        });
        const tc = S.ch[S.trig.src];
        if (tc && tc.on && tc.id) {
            const y = cy - ((S.trig.level - (tc.ac && S.frame && S.frame.ch[tc.id] && S.frame.ch[tc.id].m ? S.frame.ch[tc.id].m.mean : 0)) / tc.vdiv + tc.off) * dy;
            if (y >= box.y && y <= box.y + box.h) {
                g.fillStyle = css(COLORS[S.trig.src]); g.beginPath(); g.moveTo(box.x + box.w + 2, y); g.lineTo(box.x + box.w + 14, y - 6); g.lineTo(box.x + box.w + 14, y + 6); g.closePath(); g.fill();
                g.strokeStyle = css(COLORS[S.trig.src]); g.globalAlpha = .35; g.setLineDash([4, 4]); g.beginPath(); g.moveTo(box.x, y); g.lineTo(box.x + box.w, y); g.stroke(); g.setLineDash([]); g.globalAlpha = 1;
            }
        }
        const xt = box.x + S.pre * box.w; g.fillStyle = css("--warn"); g.beginPath(); g.moveTo(xt, box.y - 2); g.lineTo(xt - 6, box.y - 10); g.lineTo(xt + 6, box.y - 10); g.closePath(); g.fill();
        // imleçler
        if (S.cursor !== "off") {
            g.strokeStyle = css("--text"); g.lineWidth = 1; g.setLineDash([5, 4]); g.globalAlpha = .8;
            if (S.cursor === "time") S.cur.td.forEach((d) => { const x = Math.round(px(d * S.tdiv)) + .5; g.beginPath(); g.moveTo(x, box.y); g.lineTo(x, box.y + box.h); g.stroke(); });
            else S.cur.v.forEach((dv) => { const y = Math.round(cy - dv * dy) + .5; g.beginPath(); g.moveTo(box.x, y); g.lineTo(box.x + box.w, y); g.stroke(); });
            g.setLineDash([]); g.globalAlpha = 1;
        }
        // ekran üstü durum satırı
        g.font = "600 11px " + css("--font-mono"); g.textBaseline = "middle";
        const runTxt = !S.run ? "STOP" : S.trig.mode === "single" ? (S.trigd ? "STOP" : "SINGLE") : S.trigd ? "TRIG'D" : S.trig.mode === "normal" ? "READY" : "AUTO";
        const runCol = !S.run ? css("--alarm") : S.trigd ? css("--ok") : css("--warn");
        g.fillStyle = runCol; g.fillRect(box.x, 6, 64, 16); g.fillStyle = "#000"; g.fillText(runTxt, box.x + 6, 14.5);
        g.fillStyle = css("--plot-text");
        g.fillText(`${eng(S.tdiv, "s")}/div`, box.x + 76, 14.5);
        const fs = S.frame && Object.values(S.frame.ch)[0] ? Object.values(S.frame.ch)[0].fs : null;
        if (fs) g.fillText(`${eng(fs, "Sa/s")}`, box.x + 176, 14.5);
        if (tc && tc.id) { g.fillStyle = css(COLORS[S.trig.src]); g.textAlign = "right"; g.fillText(`CH${S.trig.src + 1} ${S.trig.edge === "rising" ? "↑" : "↓"} ${eng(S.trig.level, chUnit(tc))}  ${S.trig.mode.toUpperCase()}`, box.x + box.w, 14.5); g.textAlign = "left"; }
        // alt satır: kanal ölçekleri
        let xx = box.x; S.ch.forEach((c, k) => {
            if (!c.on || !c.id) return; const txt = `CH${k + 1} ${eng(c.vdiv, chUnit(c))}/div${c.ac ? " AC" : ""}`;
            g.fillStyle = css(COLORS[k]); g.fillRect(xx, H - 22, 3, 14); g.fillStyle = css("--plot-text"); g.fillText(txt, xx + 8, H - 15); xx += g.measureText(txt).width + 26;
        });
        if (!S.frame) {
            g.fillStyle = css("--plot-axis"); g.textAlign = "center"; g.font = "13px " + css("--font-sans");
            g.fillText(T(S.channels.length ? (S.trig.mode === "normal" ? "Tetik bekleniyor…" : "Sinyal bekleniyor…") : "Veri kaynağı bağlı değil — Bağlantı ekranından bir kart bağlayın veya sanal sensörü başlatın"), W / 2, H / 2);
            g.textAlign = "left";
        }
        renderCursorRead();
    }

    // ------------------------------------------------------------- panel
    function opt(list, v, f) { return list.map((x) => `<option value="${x}"${+x === +v ? " selected" : ""}>${f(x)}</option>`).join(""); }
    function chanOpts(sel) {
        return `<option value="">—</option>` + S.channels.filter((c) => c.active !== false).map((c) => `<option value="${esc(c.id)}"${c.id === sel ? " selected" : ""}>${esc(c.name)} (${esc(c.display_unit || c.unit)})</option>`).join("");
    }
    function panel() {
        const p = $("#scope-panel"); if (!p) return;
        p.innerHTML = `
        <div class="sp-row sp-run">
            <button class="sp-big ${S.run ? "run" : "stop"}" id="sc-run" type="button">${S.run ? "RUN" : "STOP"}</button>
            <button class="sp-btn" id="sc-single" type="button">SINGLE</button>
            <button class="sp-btn acc" id="sc-auto" type="button">AUTO SET</button>
        </div>
        <fieldset class="sp-group"><legend>${T("Yatay")}</legend>
            <label>${T("Zaman / bölme")}<select id="sc-tdiv">${opt(TDIV, S.tdiv, (x) => eng(x, "s") + "/div")}</select></label>
            <label>${T("Tetik konumu")}<input type="range" id="sc-pre" min="0.1" max="0.9" step="0.1" value="${S.pre}"></label>
        </fieldset>
        <fieldset class="sp-group"><legend>${T("Tetik")}</legend>
            <div class="sp-2">
                <label>${T("Kaynak")}<select id="sc-tsrc">${[0, 1, 2, 3].map((i) => `<option value="${i}"${i === S.trig.src ? " selected" : ""}>CH${i + 1}</option>`).join("")}</select></label>
                <label>${T("Kenar")}<select id="sc-edge"><option value="rising"${S.trig.edge === "rising" ? " selected" : ""}>↑ ${T("Yükselen")}</option><option value="falling"${S.trig.edge === "falling" ? " selected" : ""}>↓ ${T("Düşen")}</option></select></label>
            </div>
            <label>${T("Seviye")}<input class="form-control" type="number" step="any" id="sc-level" value="${+S.trig.level.toPrecision(4)}"></label>
            <div class="sp-seg" role="group">${["auto", "normal", "single"].map((m) => `<button type="button" data-tmode="${m}" aria-pressed="${S.trig.mode === m}">${m.toUpperCase()}</button>`).join("")}</div>
        </fieldset>
        ${S.ch.map((c, k) => `
        <fieldset class="sp-group sp-ch" style="--c:var(${COLORS[k]})"><legend><label class="sp-on"><input type="checkbox" data-k="${k}" data-f="on"${c.on ? " checked" : ""}> CH${k + 1}</label></legend>
            <label>${T("Sinyal")}<select data-k="${k}" data-f="id">${chanOpts(c.id)}</select></label>
            <div class="sp-2">
                <label>${T("Ölçek")}<select data-k="${k}" data-f="vdiv">${opt(VDIV, c.vdiv, (x) => eng(x, chUnit(c)) + "/div")}</select></label>
                <label>${T("Ofset (div)")}<input class="form-control" type="number" step="0.5" min="-4" max="4" data-k="${k}" data-f="off" value="${c.off}"></label>
            </div>
            <label class="sp-chk"><input type="checkbox" data-k="${k}" data-f="ac"${c.ac ? " checked" : ""}> ${T("AC kuplaj")}</label>
        </fieldset>`).join("")}
        <fieldset class="sp-group"><legend>${T("Ekran")}</legend>
            <div class="sp-seg" role="group">${[["off", "İmleç yok"], ["time", "Zaman"], ["volt", "Gerilim"]].map(([m, l]) => `<button type="button" data-cur="${m}" aria-pressed="${S.cursor === m}">${T(l)}</button>`).join("")}</div>
            <label class="sp-chk"><input type="checkbox" id="sc-persist"${S.persist ? " checked" : ""}> ${T("Kalıcılık (persistence)")}</label>
            <div class="sp-2"><button class="sp-btn" type="button" id="sc-png">PNG</button><button class="sp-btn" type="button" id="sc-csv">CSV</button></div>
        </fieldset>`;
        bindPanel(p);
    }
    function bindPanel(p) {
        p.querySelector("#sc-run").onclick = () => { S.run = !S.run; if (S.run && S.trig.mode === "single") S.trig.mode = "auto"; syncRun(); panel(); };
        p.querySelector("#sc-single").onclick = () => { S.trig.mode = "single"; S.run = true; S.frame = null; panel(); };
        p.querySelector("#sc-auto").onclick = autoset;
        p.querySelector("#sc-tdiv").onchange = (e) => { S.tdiv = +e.target.value; save(); draw(); };
        p.querySelector("#sc-pre").oninput = (e) => { S.pre = +e.target.value; save(); draw(); };
        p.querySelector("#sc-tsrc").onchange = (e) => { S.trig.src = +e.target.value; save(); };
        p.querySelector("#sc-edge").onchange = (e) => { S.trig.edge = e.target.value; save(); };
        p.querySelector("#sc-level").onchange = (e) => { S.trig.level = +e.target.value || 0; save(); draw(); };
        p.querySelectorAll("[data-tmode]").forEach((b) => (b.onclick = () => { S.trig.mode = b.dataset.tmode; S.run = true; save(); panel(); }));
        p.querySelectorAll("[data-cur]").forEach((b) => (b.onclick = () => { S.cursor = b.dataset.cur; save(); panel(); draw(); }));
        p.querySelector("#sc-persist").onchange = (e) => { S.persist = e.target.checked; save(); };
        p.querySelector("#sc-png").onclick = () => { const a = document.createElement("a"); a.href = cv.toDataURL("image/png"); a.download = "gok_scope.png"; a.click(); };
        p.querySelector("#sc-csv").onclick = exportCSV;
        p.querySelectorAll("[data-k]").forEach((el) => (el.onchange = () => {
            const c = S.ch[+el.dataset.k], f = el.dataset.f;
            c[f] = el.type === "checkbox" ? el.checked : f === "id" ? el.value : +el.value;
            if (f === "id" && el.value) c.on = true;
            save(); if (f === "id" || f === "on") panel(); draw();
        }));
    }
    function syncRun() { const b = $("#sc-run"); if (b) { b.textContent = S.run ? "RUN" : "STOP"; b.className = "sp-big " + (S.run ? "run" : "stop"); } draw(); }

    async function autoset() {
        const on = S.ch.filter((c) => c.on && c.id); if (!on.length) return;
        let snap; try { snap = await fetch(`/api/lab/snapshot?window=2&max_points=5000&channels=${encodeURIComponent(on.map((c) => c.id).join(","))}`).then((r) => r.json()); } catch (e) { return; }
        let fmax = null;
        on.forEach((c, k) => {
            const d = snap.channels[c.id]; if (!d || !d.v.length) return; const m = measure(d.t, d.v); if (!m) return;
            const n = on.length, band = DIVY / n, slot = DIVY / 2 - band * (k + 0.5);      // ekranı kanal sayısına göre eşit bantlara böl
            const span = Math.max(m.pp, 1e-9);
            c.vdiv = VDIV.find((x) => x * band * 0.8 >= span) || VDIV[VDIV.length - 1];
            const mid = c.ac ? 0 : (m.max + m.min) / 2;                                      // izi bant ortasına yerleştir
            c.off = Math.round((slot - mid / c.vdiv) * 2) / 2;
            if (m.freq && (fmax == null || S.ch.indexOf(c) === S.trig.src)) fmax = m.freq;
        });
        const tc = S.ch[S.trig.src];
        if (!tc.on || !tc.id) S.trig.src = S.ch.indexOf(on[0]);
        const td = snap.channels[S.ch[S.trig.src].id]; const tm = td && measure(td.t, td.v);
        if (tm) S.trig.level = +(tm.mean + 0.5 * (tm.max - tm.mean)).toPrecision(4);   // pozitif tepenin %50si: darbe başlangıcını yakalar
        S.tdiv = fmax ? (TDIV.find((x) => x * DIVX >= 3 / fmax) || TDIV[TDIV.length - 1]) : 0.2;
        if (S.trig.mode === "single") S.trig.mode = "auto"; S.run = true; save(); panel(); draw();
        GOK.toast(T("AUTO SET uygulandı"));
    }

    // ------------------------------------------------------------- ölçüm çubuğu, imleç okuma, dışa aktarma
    function renderMeas() {
        const host = $("#scope-meas"); if (!host) return;
        const rows = S.ch.map((c, k) => {
            if (!c.on || !c.id || !S.frame || !S.frame.ch[c.id]) return ""; const m = S.frame.ch[c.id].m, u = chUnit(c); if (!m) return "";
            const cell = (l, v) => `<div><span>${T(l)}</span><b>${v}</b></div>`;
            return `<div class="sm-row" style="--c:var(${COLORS[k]})"><div class="sm-ch">CH${k + 1}<small>${esc(chName(c))}</small></div>
                ${cell("Vpp", eng(m.pp, u))}${cell("Vrms", eng(m.rms, u))}${cell("Ort.", eng(m.mean, u))}${cell("Maks", eng(m.max, u))}${cell("Min", eng(m.min, u))}
                ${cell("Frekans", m.freq ? eng(m.freq, "Hz") : "—")}${cell("Periyot", m.per ? eng(m.per, "s") : "—")}${cell("Duty", m.duty != null ? m.duty.toFixed(1) + " %" : "—")}${cell("Yükselme", m.rise ? eng(m.rise, "s") : "—")}${cell("Tepe faktörü", m.crest ? m.crest.toFixed(2) : "—")}</div>`;
        }).join("");
        host.innerHTML = rows || `<div class="sm-empty">${T("Ölçüm için bir kanal açın")}</div>`;
    }
    function renderCursorRead() {
        const el = $("#scope-cur"); if (!el) return;
        if (S.cursor === "time") { const d = Math.abs(S.cur.td[1] - S.cur.td[0]) * S.tdiv; el.textContent = `ΔT = ${eng(d, "s")}   1/ΔT = ${d ? eng(1 / d, "Hz") : "—"}`; }
        else if (S.cursor === "volt") { const c = S.ch[S.trig.src]; const dv = Math.abs(S.cur.v[1] - S.cur.v[0]) * c.vdiv; el.textContent = `ΔV (CH${S.trig.src + 1}) = ${eng(dv, chUnit(c))}`; }
        else el.textContent = "";
    }
    function exportCSV() {
        if (!S.frame) return; const ids = Object.keys(S.frame.ch); const lines = ["# GOK SensorScope ekran verisi; t=0 tetik anı", "channel,time_s,value"];
        ids.forEach((id) => { const d = S.frame.ch[id]; d.t.forEach((t, i) => lines.push(`${id},${t.toFixed(7)},${d.v[i]}`)); });
        const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([lines.join("\n")], { type: "text/csv" })); a.download = "gok_scope.csv"; a.click();
    }

    // imleç sürükleme
    function bindCursors() {
        const pos = (e) => { const r = cv.getBoundingClientRect(); return { x: e.clientX - r.left, y: e.clientY - r.top }; };
        cv.addEventListener("pointerdown", (e) => {
            if (S.cursor === "off" || !box) return; const p = pos(e), span = DIVX * S.tdiv, dy = box.h / DIVY, cy = box.y + box.h / 2;
            if (S.cursor === "time") { const ts = S.cur.td.map((d) => box.x + (d * S.tdiv / span + S.pre) * box.w); S.drag = Math.abs(ts[0] - p.x) < Math.abs(ts[1] - p.x) ? 0 : 1; }
            else { const ys = S.cur.v.map((v) => cy - v * dy); S.drag = Math.abs(ys[0] - p.y) < Math.abs(ys[1] - p.y) ? 0 : 1; }
            cv.setPointerCapture(e.pointerId); move(e);
        });
        const move = (e) => {
            if (S.drag == null) return; const p = pos(e), span = DIVX * S.tdiv;
            if (S.cursor === "time") S.cur.td[S.drag] = ((p.x - box.x) / box.w - S.pre) * DIVX;   // imleç bölme cinsinden: her zaman tabanında ekranda kalır
            else S.cur.v[S.drag] = (box.y + box.h / 2 - p.y) / (box.h / DIVY);
            draw();
        };
        cv.addEventListener("pointermove", move);
        cv.addEventListener("pointerup", () => { S.drag = null; save(); });
    }

    // ------------------------------------------------------------- yaşam döngüsü
    async function loadChannels() {
        try { S.channels = (await fetch("/api/lab/channels").then((r) => r.json())).channels.filter((c) => c.active !== false); } catch (e) { S.channels = []; }
        const ids = S.channels.map((c) => c.id);
        // geçersiz atamaları temizle, boş kanallara akıllı varsayılan ata
        S.ch.forEach((c) => { if (c.id && !ids.includes(c.id)) c.id = ""; });
        const pref = ["piezo", "hall", "ref", "acc_x", "ntc", "aux"];
        const rank = (id) => { const i = pref.findIndex((p) => id.endsWith(p)); return i < 0 ? 99 : i; };
        const order = [...ids].sort((a, b) => rank(a) - rank(b));
        S.ch.forEach((c, k) => { if (!c.id && order.length) { const free = order.find((id) => !S.ch.some((x) => x.id === id)); if (free && k < 2) { c.id = free; c.on = true; } } });
    }
    async function enter() {
        cv = $("#scope-cv"); if (!cv) return; g = cv.getContext("2d");
        if (!cv.dataset.bound) { bindCursors(); cv.dataset.bound = "1"; }
        const before = S.ch.map((c) => c.id).join();
        await loadChannels(); panel(); draw();
        if (before !== S.ch.map((c) => c.id).join() && S.ch.some((c) => c.id)) setTimeout(autoset, 400);   // yeni kaynak → otomatik ayar
        clearInterval(S.timer); S.timer = setInterval(tick, 90);
        clearInterval(S.chTimer); S.chTimer = setInterval(async () => { const n = S.channels.length; await loadChannels(); if (n !== S.channels.length) { panel(); if (S.channels.length) autoset(); } }, 3000);
    }
    window.addEventListener("gok:view", (e) => { if (e.detail.route === "scope") enter(); else { clearInterval(S.timer); clearInterval(S.chTimer); } });
    window.addEventListener("gok:sources", () => { if (GOK.route() === "view-scope") enter(); });
    window.addEventListener("gok:redraw", draw);
    window.addEventListener("gok:lang", () => { if (GOK.route() === "view-scope") { panel(); draw(); renderMeas(); } });
    document.addEventListener("keydown", (e) => {
        if (GOK.route() !== "view-scope" || /INPUT|SELECT|TEXTAREA/.test(document.activeElement.tagName)) return;
        if (e.key === " ") { e.preventDefault(); S.run = !S.run; syncRun(); panel(); }
        else if (e.key.toLowerCase() === "a") autoset();
        else if (e.key === "ArrowRight" || e.key === "ArrowLeft") { const i = TDIV.indexOf(S.tdiv) + (e.key === "ArrowRight" ? -1 : 1); if (TDIV[i]) { S.tdiv = TDIV[i]; save(); panel(); } }
    });
    window.GOKScope = { measure, findTrigger, state: S };
    if (GOK.route() === "view-scope") enter();
})();
