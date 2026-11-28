/**
 * GÖK SensorLab - laboratuvar ekranları (osiloskop, spektrum, spektrogram, kalibrasyon, donanım, füzyon, deneyler).
 * Saf mantık: labcore.js (node --test ile test edilir). Burası DOM + canvas çizimidir; ortak çizim: charts.js (Instr).
 */
(function () {
    "use strict";
    const L = window.LabCore, I = window.Instr;
    const $ = (id) => document.getElementById(id);
    const F = (v, d) => L.fmtTr(v, d);
    const esc = (s) => String(s == null ? "" : s).replace(/&/g, "&amp;").replace(/</g, "&lt;");
    const chColor = (i) => I.t().ch[i % 6];

    // ---------------------------------------------------------------- yardımcılar
    async function api(path, opts) {
        opts = opts || {};
        const init = { method: opts.method || "GET", headers: {} };
        if (opts.body !== undefined) { init.headers["Content-Type"] = "application/json"; init.body = JSON.stringify(opts.body); }
        let res;
        try { res = await fetch("/api/lab" + path, init); } catch (e) { throw new Error("Sunucuya ulaşılamadı."); }
        let data = null;
        try { data = await res.json(); } catch (e) { /* JSON olmayan yanıt */ }
        if (!res.ok) {
            let d = data && data.detail;
            if (Array.isArray(d)) d = d.map((x) => x.msg).join("; ");
            throw new Error(d || ("İstek başarısız (" + res.status + ")"));
        }
        return data;
    }
    const toast = (m, e) => window.GOK.toast(m, e);
    function setMsg(id, text, kind) { const el = $(id); if (!el) return; el.textContent = text || ""; el.className = "msg" + (kind ? " " + kind : ""); }
    function busy(btn, on) { if (btn) { btn.disabled = on; btn.setAttribute("aria-busy", on ? "true" : "false"); } }
    const activeView = () => window.GOK.route();
    const isNarrow = () => window.innerWidth < 640;

    // ---------------------------------------------------------------- canvas
    function setup(canvas, hOverride) {
        const w = Math.max(canvas.clientWidth, 200), h = hOverride || parseInt(canvas.getAttribute("height"), 10) || 240;
        canvas.style.height = h + "px";
        return I.setup(canvas, w, h);
    }
    function emptyState(canvas, on) { const e = canvas.parentElement.querySelector(".plot-empty,[data-empty]"); if (e) e.style.display = on ? "flex" : "none"; }
    function drawAxes(c, box, xr, yr, o) { o = Object.assign({ cw: c.w, ch: c.h }, o || {}); return I.frame(c.ctx, box, xr, yr, o); }
    function drawLine(c, box, xr, yr, xs, ys, color, width, dash) {
        const px = (v) => L.scale(v, xr[0], xr[1], box.x, box.x + box.w), py = (v) => L.scale(v, yr[0], yr[1], box.y + box.h, box.y);
        I.line(c.ctx, box, px, py, xs, ys, color, width, dash);
    }
    const stdBox = (c, o) => { o = o || {}; const l = o.l || 60; return { x: l, y: o.t || 10, w: c.w - l - (o.r || 14), h: c.h - (o.t || 10) - (o.b || 40) }; };
    function nearest(arr, v) { let a = 0, b = arr.length - 1; if (b < 0) return -1; while (a < b) { const m = (a + b) >> 1; if (arr[m] < v) a = m + 1; else b = m; } if (a > 0 && Math.abs(arr[a - 1] - v) < Math.abs(arr[a] - v)) a--; return a; }

    /** Genel xy grafik: eksenler, imleç, işaretçiler. series: [{x,y,name,color,width,dash}] */
    function plotXY(canvas, series, o) {
        o = o || {};
        canvas.__redraw = () => plotXY(canvas, series, o);
        I.hover(canvas, (p) => { canvas.__hover = p; if (canvas.__redraw) canvas.__redraw(); });
        const c = setup(canvas, o.height); const box = stdBox(c, o.box);
        const hasData = series.some((s) => s.x && s.x.length);
        emptyState(canvas, !hasData);
        if (!hasData) { drawAxes(c, box, [0, 1], [0, 1], { xlabel: o.xlabel, ylabel: o.ylabel, noXLabels: true }); canvas.setAttribute("aria-label", (o.title || "Grafik") + ": veri yok"); return; }
        const xr = o.xr || [Math.min.apply(null, series.map((s) => Math.min.apply(null, s.x))), Math.max.apply(null, series.map((s) => Math.max.apply(null, s.x)))];
        const yr = o.yr || L.autoRange(series.map((s) => s.y));
        const fr = drawAxes(c, box, xr, yr, { xlabel: o.xlabel, ylabel: o.ylabel, xfmt: o.xfmt, yfmt: o.yfmt, zeroX: o.zeroX });
        const ctx = c.ctx;
        if (o.vlines) o.vlines.forEach((v) => { const x = fr.px(v.x); if (x < box.x || x > box.x + box.w) return; ctx.strokeStyle = v.color || I.t().warn; ctx.setLineDash([4, 3]); ctx.beginPath(); ctx.moveTo(Math.round(x) + .5, box.y); ctx.lineTo(Math.round(x) + .5, box.y + box.h); ctx.stroke(); ctx.setLineDash([]); });
        series.forEach((s, i) => { if (s.points) return; drawLine(c, box, xr, yr, s.x, s.y, s.color || chColor(i), s.width, s.dash); });
        series.forEach((s, i) => { if (!s.points) return; ctx.fillStyle = s.color || chColor(i); s.x.forEach((x, k) => { ctx.beginPath(); ctx.arc(fr.px(x), fr.py(s.y[k]), 4, 0, 6.2832); ctx.fill(); }); });
        if (o.markers) o.markers.forEach((m) => { const x = fr.px(m.x), y = fr.py(m.y); if (x < box.x || x > box.x + box.w) return; ctx.fillStyle = m.color || I.t().text; ctx.beginPath(); ctx.moveTo(x, y - 3); ctx.lineTo(x - 4, y - 10); ctx.lineTo(x + 4, y - 10); ctx.closePath(); ctx.fill();
            ctx.font = "11px " + I.t().mono; ctx.textBaseline = "bottom"; ctx.textAlign = x > box.x + box.w - 90 ? "right" : "left"; ctx.fillText(m.label, x > box.x + box.w - 90 ? x + 4 : x - 4, y - 11); });
        if (o.legend) { let lx = box.x + 10; ctx.textAlign = "left"; ctx.textBaseline = "middle"; ctx.font = "11px " + I.t().mono; series.forEach((s, i) => { if (!s.name) return; ctx.fillStyle = s.color || chColor(i); ctx.fillRect(lx, box.y + 12, 12, 3); ctx.fillStyle = I.t().text; ctx.fillText(s.name, lx + 17, box.y + 13); lx += 34 + ctx.measureText(s.name).width; }); }
        const hp = canvas.__hover;
        if (hp && hp.x >= box.x && hp.x <= box.x + box.w && hp.y >= 0) {
            const xv = xr[0] + (hp.x - box.x) / box.w * (xr[1] - xr[0]), rows = [];
            I.vcursor(ctx, box, hp.x);
            series.forEach((s, i) => { if (!s.x.length) return; const k = nearest(s.x, xv); const sv = s.y[k]; if (sv === null || sv === undefined || !isFinite(sv)) return; rows.push({ text: (s.name ? s.name + " " : "") + F(sv, 4), color: s.color || chColor(i) });
                ctx.fillStyle = s.color || chColor(i); ctx.beginPath(); ctx.arc(fr.px(s.x[k]), fr.py(sv), 3.5, 0, 6.2832); ctx.fill(); });
            if (rows.length) I.tip(ctx, box, hp.x, hp.y, (o.xtip || "x") + " = " + F(xv, 4) + (o.xunit ? " " + o.xunit : ""), rows);
        }
        canvas.setAttribute("aria-label", (o.title || "Grafik") + ": " + series.map((s) => s.name).filter(Boolean).join(", "));
    }

    // ---------------------------------------------------------------- kanallar
    let CHANNELS = [], REVIEW = null, selected = new Set(), paused = false;
    async function loadChannels() {
        try {
            const j = await api("/channels");
            CHANNELS = j.channels; REVIEW = j.review;
            if (!selected.size) CHANNELS.filter((c) => c.active !== false).slice(0, 3).forEach((c) => selected.add(c.id));
            const rb = $("lab-review-badge"); rb.hidden = !REVIEW; if (REVIEW) rb.textContent = "İnceleme: " + REVIEW;
            updateSimBanner(); fillSelects(); buildLegend();
        } catch (e) { setMsg("scope-sr", e.message, "err"); }
    }
    function updateSimBanner() { $("lab-sim-banner").hidden = !CHANNELS.some((c) => c.simulated && selected.has(c.id)); }
    function optionsHtml(list) { return list.map((c) => `<option value="${esc(c.id)}">${esc(c.name)} (${esc(c.id)})${c.display_unit !== c.unit ? " → " + esc(c.display_unit) : ""}</option>`).join(""); }
    function fillSelects() {
        [["trg-channel", "virtual.piezo"], ["sp-channel", "virtual.ref"], ["sg-channel", "virtual.piezo"], ["cal-channel", "virtual.hall"], ["fu-a", "virtual.hall"], ["fu-b", "virtual.piezo"]].forEach(([id, def]) => {
            const el = $(id); const prev = el.value; el.innerHTML = optionsHtml(CHANNELS);
            el.value = CHANNELS.some((c) => c.id === prev) ? prev : (CHANNELS.some((c) => c.id === def) ? def : (CHANNELS[0] ? CHANNELS[0].id : ""));
        });
    }
    function buildLegend() {
        const lg = $("scope-legend"); lg.innerHTML = "";
        CHANNELS.forEach((c, i) => {
            const lab = document.createElement("label"); const cb = document.createElement("input"); cb.type = "checkbox"; cb.checked = selected.has(c.id);
            cb.addEventListener("change", () => { cb.checked ? selected.add(c.id) : selected.delete(c.id); updateSimBanner(); scopeTick(true); });
            const sw = document.createElement("span"); sw.className = "swatch"; sw.style.background = chColor(i);
            lab.append(cb, sw, document.createTextNode(c.name + (c.active === false ? " (pasif)" : "")));
            lg.appendChild(lab);
        });
    }

    // ---------------------------------------------------------------- osiloskop
    let lastSnap = null, scopeBusy = false, lastCap = null;
    async function scopeTick(force) {
        if (activeView() !== "view-lab-scope" || (paused && !force) || scopeBusy || document.hidden) return;
        const ids = CHANNELS.filter((c) => selected.has(c.id)).map((c) => c.id);
        if (!ids.length) { lastSnap = null; drawScope(null); return; }
        scopeBusy = true;
        try { lastSnap = await api("/snapshot?channels=" + encodeURIComponent(ids.join(",")) + "&window=" + $("scope-window").value + "&max_points=" + Math.min(2000, Math.round($("scope-canvas").clientWidth * 1.5))); drawScope(lastSnap); }
        catch (e) { setMsg("scope-sr", e.message, "err"); }
        finally { scopeBusy = false; }
    }
    function drawScope(snap) {
        const cv = $("scope-canvas");
        cv.__redraw = () => drawScope(lastSnap);
        I.hover(cv, (p) => { cv.__hover = p; if (cv.__redraw) cv.__redraw(); });
        const ids = CHANNELS.filter((c) => selected.has(c.id) && snap && snap.channels[c.id] && snap.channels[c.id].t.length).map((c) => c.id);
        const laneH = isNarrow() ? 104 : 118, axisH = 44, padT = 6;
        const c = setup(cv, Math.max(ids.length, 1) * laneH + axisH + padT);
        emptyState(cv, !ids.length);
        renderScopeReadouts(snap, ids);
        if (!ids.length) { drawAxes(c, { x: 64, y: padT, w: c.w - 76, h: laneH - 10 }, [-2, 0], [-1, 1], { noXLabels: true }); cv.setAttribute("aria-label", "Osiloskop: veri yok"); return; }
        const th = I.t(), ctx = c.ctx, win = snap.window_s, xr = [-win, 0], summary = [], left = 64, bw = c.w - left - 12;
        const xt = L.niceTicks(xr[0], xr[1], Math.max(3, Math.floor(bw / 96)));
        const hp = cv.__hover;
        ids.forEach((id, k) => {
            const ch = snap.channels[id], meta = CHANNELS.find((x) => x.id === id), idx = CHANNELS.indexOf(meta), col = chColor(idx);
            const box = { x: left, y: padT + k * laneH, w: bw, h: laneH - 10 };
            const yr = L.autoRange([ch.v], 0.14), last = k === ids.length - 1;
            const fr = drawAxes(c, box, xr, yr, { xticks: xt, noXLabels: !last, yticks: L.niceTicks(yr[0], yr[1], 3), ylabel: "(" + ch.unit + ")", xlabel: last ? "Zaman (s)" : null, xfmt: (v) => F(v, 3), ch: c.h });
            drawLine(c, box, xr, yr, ch.t, ch.v, col, 1.5);
            if (lastTriggerCfg && lastTriggerCfg.channel === id && meta.unit === ch.unit) { const y = fr.py(lastTriggerCfg.level);
                if (y >= box.y && y <= box.y + box.h) { ctx.strokeStyle = th.warn; ctx.setLineDash([5, 3]); ctx.beginPath(); ctx.moveTo(box.x, Math.round(y) + .5); ctx.lineTo(box.x + box.w, Math.round(y) + .5); ctx.stroke(); ctx.setLineDash([]);
                    ctx.fillStyle = th.warn; ctx.font = "11px " + th.mono; ctx.textAlign = "right"; ctx.textBaseline = "bottom"; ctx.fillText("T " + F(lastTriggerCfg.level, 3), box.x + box.w - 4, y - 2); } }
            (snap.annotations || []).filter((a) => a.t && snap.t_now).forEach((a) => { const rel = a.t - snap.t_now; if (rel >= -win && rel <= 0) { const x = fr.px(rel); ctx.strokeStyle = th.warn; ctx.beginPath(); ctx.moveTo(x, box.y); ctx.lineTo(x, box.y + 10); ctx.stroke(); } });
            ctx.font = "12px " + th.mono; ctx.textAlign = "left"; ctx.textBaseline = "top";
            ctx.fillStyle = "rgba(13,15,17,.82)"; ctx.fillRect(box.x + 4, box.y + 3, ctx.measureText(meta.name).width + 12, 19);
            ctx.fillStyle = col; ctx.fillText(meta.name, box.x + 10, box.y + 6);
            ctx.fillStyle = th.axis; ctx.font = "11px " + th.mono; ctx.textAlign = "right";
            if (!isNarrow()) ctx.fillText("RMS " + F(ch.stats.ac_rms, 3) + "   p-p " + F(ch.stats.peak_to_peak, 3) + " " + ch.unit, box.x + box.w - 8, box.y + 7);
            if (hp && hp.x >= box.x && hp.x <= box.x + box.w) {
                const tt = xr[0] + (hp.x - box.x) / box.w * win, j = nearest(ch.t, tt);
                if (ch.v[j] !== null && isFinite(ch.v[j])) { I.vcursor(ctx, box, hp.x); ctx.fillStyle = col; ctx.beginPath(); ctx.arc(fr.px(ch.t[j]), fr.py(ch.v[j]), 3.5, 0, 6.2832); ctx.fill();
                    I.tip(ctx, box, hp.x, box.y + box.h / 2, "t = " + F(ch.t[j], 4) + " s", [{ text: F(ch.v[j], 5) + " " + ch.unit, color: col }]); }
            }
            summary.push(meta.name + " p-p " + F(ch.stats.peak_to_peak, 3) + " " + ch.unit);
        });
        cv.setAttribute("aria-label", "Osiloskop. " + summary.join("; "));
        $("scope-sr").textContent = "Pencere " + F(win, 3) + " s · " + ids.length + " kanal" + (paused ? " · duraklatıldı" : "");
    }
    function renderScopeReadouts(snap, ids) {
        const box = $("scope-readouts");
        if (!ids.length) { box.innerHTML = '<div class="readout"><div class="ro-label">Gösterilecek kanal seçin veya veri bekleyin.</div></div>'; return; }
        box.innerHTML = ids.map((id) => {
            const ch = snap.channels[id], meta = CHANNELS.find((x) => x.id === id), col = chColor(CHANNELS.indexOf(meta)), v = ch.v[ch.v.length - 1];
            return `<div class="readout"><div class="ro-label"><span class="sw" style="--c:${col}"></span>${esc(meta.name)}</div>
                <div class="ro-value"><span class="num">${F(v, 4)}</span><span class="unit">${esc(ch.unit)}</span></div>
                <div class="ro-stats"><div>Etkin (AC)<b>${F(ch.stats.ac_rms, 3)}</b></div><div>Tepe-tepe<b>${F(ch.stats.peak_to_peak, 3)}</b></div><div>Örnekleme<b>${F(ch.fs, 4)} Hz</b></div></div></div>`;
        }).join("");
    }
    $("scope-pause").addEventListener("click", () => setPaused(!paused));
    function setPaused(p) {
        paused = p; const b = $("scope-pause"); b.setAttribute("aria-pressed", p); b.classList.toggle("on", p);
        b.lastElementChild.textContent = p ? "Sürdür" : "Duraklat"; b.firstElementChild.firstElementChild.setAttribute("href", p ? "#i-play" : "#i-pause");
        if (!p) scopeTick();
    }
    $("scope-window").addEventListener("change", () => { setPaused(false); scopeTick(true); });
    $("scope-impact").addEventListener("click", async () => { try { const j = await api("/virtual/impact", { method: "POST" }); toast(j.message); } catch (e) { toast(e.message, true); } });

    // ---------------------------------------------------------------- tetik
    let lastTriggerCfg = null, trgAuto = false;
    function trgBadge(st) {
        const b = $("trg-state"); if (!st || !st.configured) { b.textContent = "Yapılandırılmadı"; b.className = "chip plain"; return; }
        b.textContent = L.TRIGGER_STATE_TR[st.state] || st.state; b.className = "chip " + (st.state === "armed" ? "warn" : st.state === "done" ? "ok" : "plain");
    }
    async function trgApply() {
        const body = { channel: $("trg-channel").value, level: parseFloat($("trg-level").value), edge: $("trg-edge").value, hysteresis: parseFloat($("trg-hyst").value) || 0,
            pre_s: parseFloat($("trg-pre").value) || 0, post_s: parseFloat($("trg-post").value) || 0, holdoff_s: parseFloat($("trg-hold").value) || 0, mode: $("trg-mode").value, auto_timeout_s: 2 };
        if (!isFinite(body.level)) { setMsg("trg-msg", "Geçerli bir seviye girin.", "err"); return false; }
        try { const st = await api("/trigger", { method: "POST", body }); lastTriggerCfg = body; trgBadge(st); setMsg("trg-msg", "Tetikleyici silahlandı. Seviye, kanalın ham biriminde (örn. piezo için V).", "ok"); return true; }
        catch (e) { setMsg("trg-msg", e.message, "err"); return false; }
    }
    $("trg-apply").addEventListener("click", trgApply);
    $("trg-arm").addEventListener("click", async () => { try { trgBadge(await api("/trigger/arm", { method: "POST" })); } catch (e) { setMsg("trg-msg", e.message, "err"); } });
    $("trg-disarm").addEventListener("click", async () => { try { trgBadge(await api("/trigger/disarm", { method: "POST" })); } catch (e) { setMsg("trg-msg", e.message, "err"); } });
    async function trgPoll() {
        if (activeView() !== "view-lab-scope") return;
        try {
            const j = await api("/trigger/captures?last=1"); trgBadge(j.status);
            if (!trgAuto && j.status && !j.status.configured && CHANNELS.length) { trgAuto = true; $("trg-mode").value = "normal"; $("trg-channel").value = "virtual.piezo"; trgApply(); }
            if (j.captures.length) { const cap = j.captures[0]; if (!lastCap || lastCap.id !== cap.id || lastCap.trigger_time !== cap.trigger_time) { lastCap = cap; drawCapture(cap); } }
        } catch (e) { /* sessiz */ }
    }
    function drawCapture(cap) {
        const meta = CHANNELS.find((c) => c.id === cap.channel);
        plotXY($("trg-canvas"), [{ x: cap.t_rel.map((v) => v * 1000), y: cap.v, name: meta ? meta.name : cap.channel, color: chColor(meta ? CHANNELS.indexOf(meta) : 0) }],
            { title: "Tetik yakalama", xlabel: "Zaman (ms, 0 = tetik)", ylabel: "Genlik (" + (meta ? meta.unit : "") + ")", vlines: [{ x: 0 }], xtip: "t", xunit: "ms", height: 270 });
        $("trg-cap-info").textContent = `#${cap.id} · ön ${cap.pre_samples} / son ${cap.post_samples} örnek${cap.forced ? " · zorunlu" : ""} · p-p ${F(cap.stats.peak_to_peak, 3)}`;
        $("trg-cap-info").className = "chip ok";
    }
    // Araç çubuğundaki Tetik düğmesi
    async function armFromToolbar() {
        if (!(await trgApply())) { window.GOK.go("osiloskop"); return; }
        toast("Tetik silahlandı. Sonuç Osiloskop ekranında görünür.");
    }

    // ---------------------------------------------------------------- notlar
    async function annRefresh() { try { const j = await api("/annotations"); $("ann-list").innerHTML = j.annotations.slice(-8).reverse().map((a) => `<li>${new Date(a.t * 1000).toLocaleTimeString("tr-TR")} — ${esc(a.text)}</li>`).join("") || '<li style="list-style:none;margin-left:-18px">Henüz not yok.</li>'; } catch (e) { /* yoksay */ } }
    $("ann-add").addEventListener("click", async () => { const t = $("ann-text").value.trim(); if (!t) return;
        try { await api("/annotations", { method: "POST", body: { text: t, channel: [...selected][0] || null } }); $("ann-text").value = ""; annRefresh(); } catch (e) { toast(e.message, true); } });

    // ---------------------------------------------------------------- spektrum
    let lastAnalysis = null, lastSg = null, spFirst = true, sgFirst = true;
    function filterSpec(fs) {
        return L.buildFilterSpec({ type: $("f-type").value, kind: $("f-kind").value, cutoff1: $("f-c1").value, cutoff2: $("f-c2").value, order: $("f-order").value, numtaps: $("f-order").value, family: $("f-family").value }, fs);
    }
    function syncFilterUi() { const t = $("f-type").value, band = ["bandpass", "bandstop"].includes($("f-kind").value);
        ["f-kind", "f-c1", "f-order"].forEach((i) => $(i).disabled = t === "none"); $("f-c2").disabled = t === "none" || !band; $("f-family").disabled = t !== "iir";
        $("f-order").previousElementSibling.textContent = t === "fir" ? "Tap sayısı" : "Mertebe"; if (t === "fir" && +$("f-order").value < 11) $("f-order").value = 101; if (t === "iir" && +$("f-order").value > 12) $("f-order").value = 4; }
    ["f-type", "f-kind"].forEach((i) => $(i).addEventListener("change", syncFilterUi)); syncFilterUi();
    async function runAnalysis() {
        const id = $("sp-channel").value; if (!id) return;
        const meta = CHANNELS.find((c) => c.id === id); const fs = meta ? meta.fs : 1000;
        const f = filterSpec(fs); if (f.error) { setMsg("sp-msg", f.error, "err"); return; }
        const btn = $("sp-run"); busy(btn, true); setMsg("sp-msg", "Hesaplanıyor…");
        try {
            const j = await api("/analyze", { method: "POST", body: { channel: id, window_s: parseFloat($("sp-window").value), filter: f.spec, window: $("sp-fftwin").value, nperseg: parseInt($("sp-nperseg").value, 10) } });
            lastAnalysis = j; setMsg("sp-msg", ""); drawAnalysis(j);
        } catch (e) { setMsg("sp-msg", e.message, "err"); } finally { busy(btn, false); }
    }
    function drawAnalysis(j) {
        const s = j.stats, u = j.unit, db = $("sp-scale").value === "db";
        $("sp-stats").innerHTML = [["RMS", s.rms, u], ["AC RMS", s.ac_rms, u], ["Tepe", s.peak, u], ["Tepe-tepe", s.peak_to_peak, u], ["Tepe faktörü", s.crest_factor, ""], ["Ortalama", s.mean, u], ["Std. sapma", s.std, u], ["Örnek sayısı", s.n, ""]]
            .map(([k, v, un]) => `<div><span class="k">${k}</span><span class="v">${F(v, 4)}${un ? " <small style='color:var(--text-3)'>" + un + "</small>" : ""}</span></div>`).join("");
        const filtered = j.filter && j.filter.type !== "none";
        const series = [{ x: j.t, y: j.v, name: filtered ? "süzülmüş" : "ham", color: chColor(0) }];
        if (j.v_raw) series.unshift({ x: j.t, y: j.v_raw, name: "ham", color: I.t().axis, width: 1 });
        plotXY($("sp-time"), series, { title: "Zaman alanı", xlabel: "Zaman (s)", ylabel: "Genlik (" + u + ")", legend: true, xtip: "t", xunit: "s" });
        const f = j.fft.freq_hz, a = j.fft.amplitude, d = j.fft.dominant;
        const amp = db ? a.map((v) => 20 * Math.log10(Math.max(v, 1e-12))) : a;
        const amax = Math.max.apply(null, amp.slice(1)), yr = db ? [amax - 90, amax + 6] : [0, (amax || 1) * 1.18];
        const pk = d.frequency_hz ? { x: d.frequency_hz, y: db ? 20 * Math.log10(Math.max(d.amplitude, 1e-12)) : d.amplitude, label: F(d.frequency_hz, 4) + " Hz" } : null;
        plotXY($("sp-fft"), [{ x: f, y: amp, name: "genlik", color: chColor(1) }], { title: "FFT", xlabel: "Frekans (Hz)", ylabel: db ? "Genlik (dB, " + u + ")" : "Genlik (" + u + ")", yr, markers: pk ? [pk] : [], xtip: "f", xunit: "Hz" });
        $("sp-dom").textContent = "Baskın: " + F(d.frequency_hz, 4) + " Hz · " + F(d.amplitude, 3) + " " + u; $("sp-dom").className = "chip info plain";
        const pdb = j.psd.psd.map((v) => 10 * Math.log10(Math.max(v, 1e-30)));
        const top = Math.max.apply(null, pdb.filter((v) => v > -290));
        plotXY($("sp-psd"), [{ x: j.psd.freq_hz, y: pdb, name: "PSD", color: chColor(2) }], { title: "PSD", xlabel: "Frekans (Hz)", ylabel: "dB (" + j.psd.unit + ")", yr: [top - 90, top + 5], xtip: "f", xunit: "Hz" });
    }
    $("sp-run").addEventListener("click", runAnalysis);
    $("sp-scale").addEventListener("change", () => { if (lastAnalysis) drawAnalysis(lastAnalysis); });
    let autoTimer = null;
    $("sp-auto").addEventListener("change", (e) => { clearInterval(autoTimer); if (e.target.checked) autoTimer = setInterval(() => { if (activeView() === "view-lab-spectrum") runAnalysis(); }, 1500); });

    // ---------------------------------------------------------------- spektrogram
    async function runSpectrogram() {
        const id = $("sg-channel").value, meta = CHANNELS.find((c) => c.id === id); if (!id) return;
        const f = filterSpec(meta ? meta.fs : 1000); if (f.error) { setMsg("sg-msg", f.error, "err"); return; }
        busy($("sg-run"), true); setMsg("sg-msg", "STFT hesaplanıyor…");
        try { lastSg = await api("/spectrogram", { method: "POST", body: { channel: id, window_s: Math.max(parseFloat($("sg-window").value), 3), nperseg: parseInt($("sg-nperseg").value, 10), overlap: 0.75, filter: f.spec } });
            lastSg._off = null; setMsg("sg-msg", ""); drawSpectrogram(lastSg); }
        catch (e) { setMsg("sg-msg", e.message, "err"); } finally { busy($("sg-run"), false); }
    }
    function drawSpectrogram(sg) {
        const cv = $("sp-sg"); cv.__redraw = () => drawSpectrogram(sg); I.hover(cv, (p) => { cv.__hover = p; if (cv.__redraw) cv.__redraw(); });
        const T = sg.time_s, Fq = sg.freq_hz, M = sg.magnitude_db; if (!T.length) return;
        const cmap = $("sg-cmap").value, range = parseFloat($("sg-range").value), th = I.t();
        const c = setup(cv, isNarrow() ? 340 : 440), ctx = c.ctx, box = { x: 64, y: 12, w: c.w - 64 - 76, h: c.h - 12 - 44 };
        emptyState(cv, false);
        if (!sg._off || sg._off.key !== cmap + range) {
            const off = document.createElement("canvas"); off.width = T.length; off.height = Fq.length; const octx = off.getContext("2d"), img = octx.createImageData(T.length, Fq.length);
            for (let r = 0; r < Fq.length; r++) for (let k = 0; k < T.length; k++) { const col = L.colormap(L.normalizeDb(M[r][k], sg.db_max, range), cmap), p = ((Fq.length - 1 - r) * T.length + k) * 4; img.data[p] = col[0]; img.data[p + 1] = col[1]; img.data[p + 2] = col[2]; img.data[p + 3] = 255; }
            octx.putImageData(img, 0, 0); off.key = cmap + range; sg._off = off;
        }
        const xr = [T[0], T[T.length - 1]], yr = [Fq[0], Fq[Fq.length - 1]];
        ctx.imageSmoothingEnabled = true; ctx.imageSmoothingQuality = "low"; ctx.drawImage(sg._off, box.x, box.y, box.w, box.h);
        const fr = drawAxes(c, box, xr, yr, { xlabel: "Zaman (s)", ylabel: "Frekans (Hz)", ch: c.h, xfmt: (v) => F(v, 3) });
        // renk çubuğu
        const cb = { x: box.x + box.w + 18, w: 12 };
        for (let i = 0; i < box.h; i++) { const col = L.colormap(1 - i / box.h, cmap); ctx.fillStyle = `rgb(${col})`; ctx.fillRect(cb.x, box.y + i, cb.w, 1); }
        ctx.strokeStyle = th.major; ctx.strokeRect(cb.x + .5, box.y + .5, cb.w - 1, box.h - 1);
        ctx.fillStyle = th.axis; ctx.textAlign = "left"; ctx.textBaseline = "middle";
        for (let k = 0; k <= 4; k++) { const y = box.y + box.h * k / 4; ctx.fillText(Math.round(sg.db_max - range * k / 4), cb.x + cb.w + 5, Math.min(Math.max(y, box.y + 5), box.y + box.h - 3)); }
        ctx.save(); ctx.translate(c.w - 6, box.y + box.h / 2); ctx.rotate(Math.PI / 2); ctx.textAlign = "center"; ctx.textBaseline = "top"; ctx.fillText("Güç (dB)", 0, 0); ctx.restore();
        const hp = cv.__hover;
        if (hp && hp.x >= box.x && hp.x <= box.x + box.w && hp.y >= box.y && hp.y <= box.y + box.h) {
            const tv = xr[0] + (hp.x - box.x) / box.w * (xr[1] - xr[0]), fv = yr[0] + (box.y + box.h - hp.y) / box.h * (yr[1] - yr[0]), ti = nearest(T, tv), fi = nearest(Fq, fv);
            ctx.save(); ctx.strokeStyle = th.text; ctx.globalAlpha = .6; ctx.setLineDash([3, 3]); ctx.beginPath(); ctx.moveTo(Math.round(hp.x) + .5, box.y); ctx.lineTo(Math.round(hp.x) + .5, box.y + box.h); ctx.moveTo(box.x, Math.round(hp.y) + .5); ctx.lineTo(box.x + box.w, Math.round(hp.y) + .5); ctx.stroke(); ctx.restore();
            I.tip(ctx, box, hp.x, hp.y, "t = " + F(T[ti], 3) + " s · f = " + F(Fq[fi], 4) + " Hz", [{ text: F(M[fi][ti], 4) + " dB", color: "#" + L.colormap(0.7, cmap).map((x) => x.toString(16).padStart(2, "0")).join("") }]);
        }
        $("sg-info").textContent = F(sg.window_s, 3) + " s · " + Fq.length + " frekans × " + T.length + " zaman dilimi"; $("sg-info").className = "chip plain";
        cv.setAttribute("aria-label", "Spektrogram, kanal " + sg.channel + ", " + F(sg.window_s, 3) + " s");
    }
    $("sg-run").addEventListener("click", runSpectrogram);
    ["sg-cmap", "sg-range"].forEach((i) => $(i).addEventListener("change", () => { if (lastSg) drawSpectrogram(lastSg); }));

    // ---------------------------------------------------------------- kalibrasyon
    let calPts = [], calFit = null, calExample = false, calFirst = true;
    function exampleCalibration() {
        // Örnek veri: DRV5055 benzeri sanal sensör (V = 2,5 + 0,1·B(mT) + küçük doğrusalsızlık + deterministik gürültü)
        const B = [-5, -3.75, -2.5, -1.25, 0, 1.25, 2.5, 3.75, 5], noise = [0.0012, -0.0009, 0.0007, -0.0014, 0.0004, 0.0011, -0.0006, 0.0013, -0.0008];
        return B.map((b, i) => ({ x: +(2.5 + 0.1 * b + 0.0006 * b * b * b / 25 + noise[i]).toFixed(5), y: b }));
    }
    function calRender() {
        const tb = $("cal-points");
        if (!calPts.length) { tb.innerHTML = '<tr><td colspan="6" class="empty-row">Henüz nokta yok.</td></tr>'; return; }
        tb.innerHTML = calPts.map((p, i) => `<tr><td>${i + 1}</td><td class="n">${F(p.x, 6)}</td><td class="n">${F(p.y, 6)}</td><td class="n">${calFit ? F(calFit.fitted[i], 5) : "—"}</td><td class="n">${calFit ? F(calFit.residuals[i], 3) : "—"}</td><td><button class="btn small ghost" data-del="${i}" aria-label="Nokta ${i + 1} satırını tablodan çıkar">Çıkar</button></td></tr>`).join("");
        tb.querySelectorAll("[data-del]").forEach((b) => b.addEventListener("click", () => { calPts.splice(+b.dataset.del, 1); calFit = null; calRender(); calMetricsClear(); calDraw(); }));
    }
    function calMetricsClear() { $("cal-metrics").innerHTML = ""; $("cal-eq").textContent = ""; $("cal-coefs").innerHTML = '<tr><td colspan="4" class="empty-row">Uydurma yapılmadı.</td></tr>'; $("cal-r2chip").textContent = "R² —"; $("cal-r2chip").className = "chip plain"; }
    function calDraw() {
        const f = calFit, uin = $("cal-uin").value, uout = $("cal-uout").value, ptsSeries = { x: calPts.map((p) => p.x), y: calPts.map((p) => p.y), name: calExample ? "ölçüm (örnek veri)" : "ölçüm", color: chColor(2), points: true };
        if (!f || !calPts.length) { plotXY($("cal-fitplot"), calPts.length ? [ptsSeries] : [], { xlabel: "Ham değer x (" + uin + ")", ylabel: "Referans y (" + uout + ")", legend: true, height: 280 }); plotXY($("cal-resplot"), [], { height: 150, box: { b: 16 } }); return; }
        const xs = ptsSeries.x, lo = Math.min.apply(null, xs), hi = Math.max.apply(null, xs), pad = (hi - lo) * 0.04;
        const gx = Array.from({ length: 100 }, (_, i) => lo - pad + (hi - lo + 2 * pad) * i / 99), gy = gx.map((x) => f.coefficients.reduceRight((a, k) => a * x + k, 0));
        plotXY($("cal-fitplot"), [{ x: gx, y: gy, name: "model (derece " + f.degree + ")", color: chColor(1) }, ptsSeries], { xlabel: "Ham değer x (" + uin + ")", ylabel: "Referans y (" + uout + ")", legend: true, xr: [gx[0], gx[99]], yr: L.autoRange([gy, ptsSeries.y], 0.1), height: 280, xtip: "x" });
        const ryr = L.autoRange([f.residuals, [0]], 0.3);
        plotXY($("cal-resplot"), [{ x: [gx[0], gx[99]], y: [0, 0], color: I.t().zero, width: 1, dash: [4, 3] }, { x: xs, y: f.residuals, name: "artık", color: chColor(3), points: true }], { xlabel: "Ham değer x (" + uin + ")", ylabel: "Artık (" + uout + ")", xr: [gx[0], gx[99]], yr: ryr, height: 170, box: { b: 40 }, xtip: "x" });
    }
    function calMetrics(f) {
        const u = $("cal-uout").value, uin = $("cal-uin").value;
        $("cal-r2chip").textContent = "R² = " + F(f.r_squared, 7); $("cal-r2chip").className = "chip " + (f.r_squared > 0.999 ? "ok" : f.r_squared > 0.99 ? "plain" : "warn");
        const se = f.coefficient_std_errors;
        $("cal-coefs").innerHTML = f.coefficients.map((c, k) => `<tr><td class="mono">c${k}${k === 0 ? " (ofset)" : k === 1 ? " (kazanç)" : ""}</td><td class="n">${F(c, 6)}</td><td class="n">${se ? F(se[k], 3) : "—"}</td><td>${k === 0 ? esc(u) : esc(u + "/" + uin + (k > 1 ? "^" + k : ""))}</td></tr>`).join("");
        $("cal-metrics").innerHTML = [["RMSE", f.rmse, u], ["Doğrusallık", f.linearity_error_pct_fs, "%FS"], ["Maks. |artık|", f.max_abs_residual, u], ["U₉₅ (tahmin)", f.expanded_uncertainty_95, "± " + u], ["Serbestlik derecesi", f.dof, ""]]
            .map(([k, v, un]) => `<div><span class="k">${k}</span><span class="v">${F(v, 4)} <small style="color:var(--text-3)">${esc(un)}</small></span></div>`).join("");
        $("cal-eq").textContent = "y = " + L.polyString(f.coefficients).replace(/\./g, ",") + (f.expanded_uncertainty_95 === null ? "   (belirsizlik için serbestlik derecesi yetersiz)" : "");
    }
    async function calFitRun() {
        if (calPts.length < 2) { setMsg("cal-msg", "En az 2 nokta gerekli.", "err"); return; }
        try { calFit = await api("/calibration/fit", { method: "POST", body: { points: calPts, degree: +$("cal-deg").value, ref_uncertainty: parseFloat($("cal-uref").value) || 0 } }); setMsg("cal-msg", calExample ? "Örnek veri yüklü: kendi noktalarınızı eklediğinizde örnek noktalar silinir." : "", ""); calMetrics(calFit); calRender(); calDraw(); }
        catch (e) { calFit = null; setMsg("cal-msg", e.message, "err"); }
    }
    function dropExample() { if (calExample) { calPts = []; calExample = false; calFit = null; calMetricsClear(); } }
    async function calCapture(virtual) {
        const sec = parseFloat($("cal-sec").value) || 1, ref = parseFloat($("cal-ref").value), ch = $("cal-channel").value;
        if (!isFinite(ref)) { setMsg("cal-msg", "Referans değer girin.", "err"); return; }
        const btns = [$("cal-capture"), $("cal-virtual")]; btns.forEach((b) => busy(b, true));
        try {
            if (virtual) { setMsg("cal-msg", "Sanal alan ayarlanıyor, veri bekleniyor…");
                await api("/channels/" + encodeURIComponent(ch) + "/params", { method: "PATCH", body: { b_dc_mt: ref, b_ac_mt: 0, pulse_mt: 0, noise_mt: 0.005 } });
                await new Promise((r) => setTimeout(r, (sec + 0.4) * 1000)); }
            const j = await api("/calibration/capture", { method: "POST", body: { channel: ch, seconds: sec } });
            dropExample(); calPts.push({ x: j.mean, y: ref }); calFit = null; calRender(); calDraw(); setMsg("cal-msg", `Nokta eklendi: x = ${F(j.mean, 6)} ${j.unit} (σ = ${F(j.std, 3)}, n = ${j.n}).`, "ok");
            if (j.simulated) $("cal-sim-note").hidden = false;
        } catch (e) { setMsg("cal-msg", e.message, "err"); } finally { btns.forEach((b) => busy(b, false)); }
    }
    $("cal-capture").addEventListener("click", () => calCapture(false));
    $("cal-virtual").addEventListener("click", () => calCapture(true));
    $("cal-addmanual").addEventListener("click", () => { const x = parseFloat($("cal-mx").value), y = parseFloat($("cal-my").value); if (!isFinite(x) || !isFinite(y)) { setMsg("cal-msg", "x ve y için sayı girin.", "err"); return; } dropExample(); calPts.push({ x, y }); calFit = null; calRender(); calDraw(); });
    $("cal-clear").addEventListener("click", () => { calPts = []; calFit = null; calExample = false; calMetricsClear(); setMsg("cal-msg", ""); calRender(); calDraw(); });
    $("cal-fit").addEventListener("click", calFitRun);
    $("cal-save").addEventListener("click", async () => {
        const id = $("cal-id").value.trim(); if (!L.validSensorId(id)) { setMsg("cal-msg", "Geçersiz sensör kimliği (harf, rakam, _ ve -; en çok 40).", "err"); return; }
        if (calPts.length < 2) { setMsg("cal-msg", "Kaydetmek için en az 2 nokta gerekli.", "err"); return; }
        const sim = calExample || (CHANNELS.find((c) => c.id === $("cal-channel").value) || {}).simulated || false;
        try { await api("/calibration/save", { method: "POST", body: { sensor_id: id, name: $("cal-name").value, unit_in: $("cal-uin").value, unit_out: $("cal-uout").value, points: calPts, degree: +$("cal-deg").value, ref_uncertainty: parseFloat($("cal-uref").value) || 0, simulated: sim, data_source: calExample ? "örnek veri" : sim ? "sanal donanım" : "canlı kanal ortalaması / elle giriş" } });
            const a = $("cal-report"); a.href = "/api/lab/calibration/sensors/" + encodeURIComponent(id) + "/report"; a.setAttribute("aria-disabled", "false"); setMsg("cal-msg", "Katsayılar kaydedildi: " + id, "ok"); toast("Kalibrasyon kaydedildi: " + id); calSavedLoad(); await calFitRun(); }
        catch (e) { setMsg("cal-msg", e.message, "err"); }
    });
    $("cal-assign").addEventListener("click", async () => { const id = $("cal-id").value.trim(); try { const j = await api("/channels/" + encodeURIComponent($("cal-channel").value) + "/calibration", { method: "POST", body: { sensor_id: id } }); toast("Kanal artık " + j.display_unit + " birimiyle gösteriliyor."); loadChannels(); } catch (e) { setMsg("cal-msg", e.message + " (önce kaydedin)", "err"); } });
    async function calSavedLoad() {
        try { const j = await api("/calibration/sensors"); $("cal-saved").innerHTML = j.sensors.length ? j.sensors.map((s) => `<tr><td class="mono">${esc(s.sensor_id)}</td><td>${esc(s.name)}</td><td>${esc(s.unit_in)} → ${esc(s.unit_out)}</td><td class="n">${s.degree}</td><td class="n">${F(s.r_squared, 7)}</td><td>${esc(s.created)}</td><td><a href="/api/lab/calibration/sensors/${encodeURIComponent(s.sensor_id)}/report" target="_blank" rel="noopener">Aç</a></td></tr>`).join("") : '<tr><td colspan="7" class="empty-row">Kayıtlı kalibrasyon yok.</td></tr>'; } catch (e) { /* yoksay */ }
    }
    $("cal-report").addEventListener("click", (e) => { if (e.currentTarget.getAttribute("aria-disabled") === "true") { e.preventDefault(); setMsg("cal-msg", "Önce kalibrasyonu kaydedin.", "err"); } });
    ["cal-uin", "cal-uout"].forEach((i) => $(i).addEventListener("input", () => { calDraw(); }));

    // ---------------------------------------------------------------- donanım
    const HW_FIELDS = {
        virtual: [["impact_period_s", "Vuruş periyodu (s)", "number", "1.2"]],
        esp32: [["port", "Seri port", "port", ""], ["baud_rate", "Baud", "number", "115200"], ["columns", "Sütun adları", "text", "ch0"], ["fs_hint_hz", "Beklenen hız (Hz)", "number", "1000"]],
        ads1115: [["port", "Seri port (ESP32)", "port", ""], ["baud_rate", "Baud", "number", "115200"], ["pga_range_v", "PGA (±V)", "text", "4.096"], ["adc_channels", "ADC kanalları (0-3)", "text", "0"]],
        nidaq: [["device_name", "Cihaz", "text", "Dev1"], ["channel_name", "Kanal", "text", "ai0"], ["sample_rate_hz", "Hız (Hz)", "number", "1000"], ["voltage_range", "Aralık (±V)", "number", "10"]],
    };
    let PORTS = [];
    async function hwLoad() {
        const box = $("hw-cards"); if (!box.children.length) box.innerHTML = '<div class="skeleton c6" style="height:160px"></div><div class="skeleton c6" style="height:160px"></div>';
        try { try { PORTS = (await api("/hardware/ports")).ports; } catch (e) { PORTS = []; } const j = await api("/hardware"); hwRender(j.devices); }
        catch (e) { box.innerHTML = `<div class="note alarm c12">${esc(e.message)}</div>`; }
    }
    function hwRender(devs) {
        const box = $("hw-cards"); const keep = {}; box.querySelectorAll("[data-dev]").forEach((card) => card.querySelectorAll("[data-f]").forEach((i) => keep[card.dataset.dev + "." + i.dataset.f] = i.value));
        box.innerHTML = "";
        devs.forEach((d) => {
            const card = document.createElement("div"); card.className = "device-card c6"; card.dataset.dev = d.id;
            const cls = d.status === "connected" ? "ok" : d.status === "error" ? "err" : "plain";
            const fields = (HW_FIELDS[d.id] || []).map(([k, lab, type, def]) => {
                const v = keep[d.id + "." + k] !== undefined ? keep[d.id + "." + k] : (d.config && d.config[k] !== undefined ? d.config[k] : def); const iid = `hw-${d.id}-${k}`;
                const input = type === "port" ? `<input class="form-control" data-f="${k}" id="${iid}" list="hw-ports" value="${esc(v)}" placeholder="/dev/tty.usbserial-…">` : `<input class="form-control" data-f="${k}" id="${iid}" type="${type}" value="${esc(v)}" step="any">`;
                return `<div class="field"><label for="${iid}">${lab}</label>${input}</div>`; }).join("");
            card.innerHTML = `<h3>${esc(d.title)} <span class="chip ${cls}">${L.DEVICE_STATUS_TR[d.status] || esc(d.status)}</span></h3><p>${esc(d.description)}</p><div class="fields">${fields}</div>
                <div class="actions-row"><button class="btn small primary" data-act="connect">Bağlan</button><button class="btn small" data-act="disconnect">Bağlantıyı kes</button></div>
                <div class="msg ${d.status === "error" ? "err" : d.status === "connected" ? "ok" : ""}" role="status">${esc(d.message)}</div>
                <div class="msg" style="margin-top:0">Örnek: ${d.samples_total}${d.bad_lines !== undefined ? " · geçersiz satır: " + d.bad_lines : ""}${d.channels.length ? " · kanallar: " + esc(d.channels.join(", ")) : ""}</div>`;
            card.querySelector('[data-act="connect"]').addEventListener("click", async (e) => { const cfg = {}; card.querySelectorAll("[data-f]").forEach((i) => { if (i.value !== "") cfg[i.dataset.f] = i.type === "number" ? parseFloat(i.value) : i.value; });
                if (cfg.adc_channels !== undefined) cfg.adc_channels = String(cfg.adc_channels).split(",").map((x) => parseInt(x, 10)).filter((x) => !isNaN(x));
                busy(e.currentTarget, true); try { const r = await api("/hardware/" + d.id + "/connect", { method: "POST", body: cfg }); toast(r.message, !r.success); await loadChannels(); } catch (er) { toast(er.message, true); } busy(e.currentTarget, false); hwLoad(); });
            card.querySelector('[data-act="disconnect"]').addEventListener("click", async () => { try { const r = await api("/hardware/" + d.id + "/disconnect", { method: "POST" }); toast(r.message); await loadChannels(); } catch (er) { toast(er.message, true); } hwLoad(); });
            box.appendChild(card);
        });
        let dl = $("hw-ports"); if (!dl) { dl = document.createElement("datalist"); dl.id = "hw-ports"; document.body.appendChild(dl); } dl.innerHTML = PORTS.map((p) => `<option value="${esc(p.device)}">${esc(p.description)}</option>`).join("");
    }
    $("hw-refresh").addEventListener("click", hwLoad);

    // ---------------------------------------------------------------- füzyon
    async function fuRun() {
        const a = $("fu-a").value, b = $("fu-b").value; if (!a || !b || a === b) { setMsg("fu-msg", "İki farklı kanal seçin.", "err"); return; }
        busy($("fu-run"), true); setMsg("fu-msg", "Hesaplanıyor…");
        try {
            const j = await api("/fusion", { method: "POST", body: { channel_a: a, channel_b: b, window_s: +$("fu-win").value, fs: +$("fu-fs").value, tol_s: +$("fu-tol").value } });
            setMsg("fu-msg", j.note); const c = j.coincidence, cr = j.correlation_envelope, cr0 = j.correlation_raw;
            $("fu-stats").innerHTML = [["Pearson r (ham)", cr0.pearson_r, ""], ["Zarf korelasyonu", cr.peak_corr, ""], ["Gecikme (zarf)", cr.lag_s * 1000, "ms"], ["Olay A / B", c.n_a + " / " + c.n_b, ""], ["Eşleşen olay", c.n_matched, ""], ["Çakışma oranı (A)", c.coincidence_rate_a * 100, "%"], ["Ort. Δt (B−A)", c.mean_delta_s === null ? null : c.mean_delta_s * 1000, "ms"], ["Maks. koherans", j.cross_spectrum.max_coherence, "@ " + F(j.cross_spectrum.max_coherence_freq_hz, 3) + " Hz"]]
                .map(([k, v, u]) => `<div><span class="k">${k}</span><span class="v">${typeof v === "string" ? v : F(v, 4)} <small style="color:var(--text-3)">${u}</small></span></div>`).join("");
            const n = (arr) => { const m = Math.max.apply(null, arr.map(Math.abs)) || 1; return arr.map((v) => v / m); };
            const ma = CHANNELS.find((x) => x.id === a), mb = CHANNELS.find((x) => x.id === b), tr = j.trace;
            const vl = [].concat(j.events_a_rel.map((x) => ({ x, color: chColor(CHANNELS.indexOf(ma)) })), j.events_b_rel.map((x) => ({ x, color: chColor(CHANNELS.indexOf(mb)) })));
            plotXY($("fu-trace"), [{ x: tr.t, y: n(tr.a), name: (ma ? ma.name : a) + " (normalize)", color: chColor(CHANNELS.indexOf(ma)) }, { x: tr.t, y: n(tr.b), name: (mb ? mb.name : b) + " (normalize)", color: chColor(CHANNELS.indexOf(mb)), width: 1.2 }], { title: "Füzyon izi", xlabel: "Zaman (s, son = 0)", ylabel: "Normalize genlik", legend: true, vlines: vl, xtip: "t", xunit: "s", height: 300 });
            plotXY($("fu-xc"), [{ x: cr.lags_s.map((v) => v * 1000), y: cr.xcorr, name: "korelasyon", color: chColor(2) }], { title: "Çapraz korelasyon", xlabel: "Gecikme (ms, B’nin A’ya göre)", ylabel: "Korelasyon", vlines: [{ x: cr.lag_s * 1000 }], xtip: "gecikme", xunit: "ms", height: 240 });
            const cs = j.cross_spectrum; plotXY($("fu-coh"), [{ x: cs.freq_hz, y: cs.coherence, name: "koherans", color: chColor(4) }], { title: "Koherans", xlabel: "Frekans (Hz)", ylabel: "Koherans", yr: [0, 1.05], xtip: "f", xunit: "Hz", height: 240 });
        } catch (e) { setMsg("fu-msg", e.message, "err"); } finally { busy($("fu-run"), false); }
    }
    $("fu-run").addEventListener("click", fuRun);

    // ---------------------------------------------------------------- deneyler & dışa aktarım
    async function exLoad() {
        try { const j = await api("/experiments"); $("ex-list").innerHTML = j.experiments.length ? j.experiments.map((x) => `<tr><td class="mono">${esc(x.id)}</td><td>${esc(x.name)}</td><td>${esc(x.created)}</td><td class="n">${x.channels.length}</td><td>${x.any_simulated ? "evet" : "hayır"}</td><td><button class="btn small" data-open="${esc(x.id)}">İncelemede aç</button></td></tr>`).join("") : '<tr><td colspan="6" class="empty-row">Kayıtlı deney yok.</td></tr>';
            $("ex-list").querySelectorAll("[data-open]").forEach((b) => b.addEventListener("click", async () => { try { const r = await api("/experiments/" + b.dataset.open + "/open", { method: "POST" }); setMsg("ex-msg", r.message, "ok"); await loadChannels(); toast(r.message); } catch (e) { setMsg("ex-msg", e.message, "err"); } })); } catch (e) { $("ex-list").innerHTML = `<tr><td colspan="6">${esc(e.message)}</td></tr>`; }
    }
    $("ex-save").addEventListener("click", async () => { busy($("ex-save"), true); try { const j = await api("/experiments", { method: "POST", body: { name: $("ex-name").value, notes: $("ex-notes").value, window_s: +$("ex-win").value || null } }); setMsg("ex-msg", "Kaydedildi: " + j.experiment.id, "ok"); exLoad(); } catch (e) { setMsg("ex-msg", e.message, "err"); } busy($("ex-save"), false); });
    $("ex-leave").addEventListener("click", async () => { try { const j = await api("/experiments/leave", { method: "POST" }); setMsg("ex-msg", j.message, "ok"); selected.clear(); await loadChannels(); } catch (e) { setMsg("ex-msg", e.message, "err"); } });
    document.querySelectorAll("[data-fmt]").forEach((a) => a.addEventListener("click", async (e) => {
        e.preventDefault(); const fmt = a.dataset.fmt, ids = CHANNELS.filter((c) => c.active !== false || REVIEW).map((c) => c.id).join(",");
        setMsg("xp-msg", "Hazırlanıyor…");
        try { const res = await fetch(`/api/lab/export?fmt=${fmt}&channels=${encodeURIComponent(ids)}&fs=${+$("xp-fs").value}&window=${+$("xp-win").value}`);
            if (!res.ok) { let d = ""; try { d = (await res.json()).detail; } catch (x) { /* */ } throw new Error(d || "Dışa aktarma başarısız (" + res.status + ")"); }
            const blob = await res.blob(), cd = res.headers.get("content-disposition") || "", name = (cd.match(/filename="([^"]+)"/) || [])[1] || "export." + fmt, url = URL.createObjectURL(blob), dl = document.createElement("a");
            dl.href = url; dl.download = name; document.body.appendChild(dl); dl.click(); dl.remove(); setTimeout(() => URL.revokeObjectURL(url), 2000); setMsg("xp-msg", name + " indirildi.", "ok");
        } catch (er) { setMsg("xp-msg", er.message, "err"); } }));
    async function fmtInfo() { try { const f = await (await fetch("/api/lab/export/formats")).json(); document.querySelectorAll("[data-fmt]").forEach((a) => { const i = f[a.dataset.fmt]; if (i && !i.available) { a.title = i.message; a.textContent += " (kurulu değil)"; } }); } catch (e) { /* */ } }

    // ---------------------------------------------------------------- yaşam döngüsü
    function redrawAll() {
        const v = activeView();
        if (v === "view-lab-scope") { if (lastSnap) drawScope(lastSnap); if (lastCap) drawCapture(lastCap); }
        if (v === "view-lab-spectrum" && lastAnalysis) drawAnalysis(lastAnalysis);
        if (v === "view-lab-sg" && lastSg) drawSpectrogram(lastSg);
        if (v === "view-lab-cal") calDraw();
    }
    async function onViewChange() {
        const v = activeView();
        if (["view-lab-scope", "view-lab-spectrum", "view-lab-sg", "view-lab-cal", "view-lab-fusion"].includes(v) && !CHANNELS.length) await loadChannels();
        if (v === "view-lab-hw") hwLoad();
        if (v === "view-lab-cal") { calSavedLoad(); if (calFirst) { calFirst = false; calPts = exampleCalibration(); calExample = true; calRender(); await calFitRun(); } else calDraw(); }
        if (v === "view-lab-sessions") exLoad();
        if (v === "view-lab-scope") { annRefresh(); scopeTick(true); trgPoll(); }
        if (v === "view-lab-spectrum" && spFirst) { spFirst = false; runAnalysis(); }
        if (v === "view-lab-sg" && sgFirst) { sgFirst = false; runSpectrogram(); }
        if (v === "view-lab-fusion" && !$("fu-stats").children.length) fuRun();
        setTimeout(redrawAll, 40);
    }
    window.addEventListener("gok:view", onViewChange);
    window.addEventListener("gok:redraw", redrawAll);
    window.addEventListener("gok:theme", () => { I.refresh(); buildLegend(); });
    setInterval(scopeTick, 150);
    setInterval(trgPoll, 700);
    setInterval(() => { if (!document.hidden && activeView() === "view-lab-hw" && !$("hw-cards").contains(document.activeElement)) hwLoad(); }, 4000);
    window.GokLab = { setPaused, arm: armFromToolbar };
    calRender(); fmtInfo();
    loadChannels().then(onViewChange);
})();
