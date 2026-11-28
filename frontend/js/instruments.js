/**
 * GOK SensorScope — Multimetre (#/multimetre), FFT spektrum (#/fft), Datalogger (#/kayit).
 */
(function () {
    "use strict";
    const $ = (s, r) => (r || document).querySelector(s);
    const T = (s) => (window.I18N ? I18N.t(s) : s);
    const css = (n) => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
    const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
    const fmt = (x, d) => (x == null || !isFinite(x) ? "—" : Math.abs(x) >= 1e5 || (Math.abs(x) < 1e-3 && x !== 0) ? x.toExponential(2) : (+x.toFixed(d ?? (Math.abs(x) >= 100 ? 1 : Math.abs(x) >= 10 ? 2 : 3))).toString());
    function si(x, u) {          // küçük V/A/Pa/g/N değerlerini m / µ önekiyle göster
        if (x == null || !isFinite(x) || !/^(V|A|Pa|g|N)$/.test(u || "")) return [fmt(x), u || ""];
        const a = Math.abs(x);
        if (a > 0 && a < 1e-3) return [fmt(x * 1e6), "µ" + u];
        if (a > 0 && a < 1) return [fmt(x * 1e3), "m" + u];
        return [fmt(x), u];
    }
    const getJ = (u) => fetch(u).then((r) => r.json());
    const post = (u, b) => fetch(u, { method: b === undefined ? "POST" : "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(b || {}) }).then(async (r) => { const j = await r.json().catch(() => ({})); if (!r.ok) throw new Error(j.detail || r.statusText); return j; });
    const timers = {};
    const stop = (k) => { clearInterval(timers[k]); timers[k] = null; };
    let CH = [];
    async function channels() { try { CH = (await getJ("/api/lab/channels")).channels.filter((c) => c.active !== false); } catch (e) { CH = []; } return CH; }
    const noSource = () => `<div class="inst-empty"><svg class="ic"><use href="#i-link"/></svg><div><b>${T("Veri kaynağı bağlı değil")}</b><p>${T("Bağlantı ekranından ESP32 / Arduino / Pico kartınızı bağlayın veya test için sanal sensörü başlatın.")}</p></div><a class="btn primary" href="#/kaynak">${T("Bağlantı")}</a><button class="btn" type="button" data-virt>${T("Sanal sensörü başlat")}</button></div>`;
    const bindVirt = (root) => root.querySelectorAll("[data-virt]").forEach((b) => (b.onclick = () => window.GOKSources && GOKSources.toggleVirtual()));

    function spark(cv, v, col) {
        const dpr = devicePixelRatio || 1, W = cv.clientWidth || 200, H = cv.clientHeight || 40;
        cv.width = W * dpr; cv.height = H * dpr; const g = cv.getContext("2d"); g.setTransform(dpr, 0, 0, dpr, 0, 0);
        if (v.length < 2) return; let lo = Math.min(...v), hi = Math.max(...v); if (hi === lo) { hi += 1; lo -= 1; }
        g.strokeStyle = col; g.lineWidth = 1.3; g.beginPath();
        v.forEach((y, i) => { const X = i / (v.length - 1) * W, Y = H - 2 - (y - lo) / (hi - lo) * (H - 4); i ? g.lineTo(X, Y) : g.moveTo(X, Y); }); g.stroke();
    }

    // ================================================================= MULTİMETRE
    const MM = { mode: {}, stats: {}, hist: {} };
    async function meterEnter() {
        const host = $("#meter-body"); await channels();
        if (!CH.length) { host.innerHTML = noSource(); bindVirt(host); }
        else {
            host.innerHTML = `<div class="mm-grid">${CH.map((c, k) => `
                <div class="mm-card" data-id="${esc(c.id)}" style="--c:var(--ch${(k % 4) + 1})">
                    <div class="mm-top"><span class="mm-name">${esc(c.name)}</span><select class="mm-mode" data-id="${esc(c.id)}">${[["avg", "DC ort."], ["rms", "RMS"], ["pp", "Tepe-tepe"], ["freq", "Frekans"], ["max", "Maks"]].map(([v, l]) => `<option value="${v}"${(MM.mode[c.id] || "avg") === v ? " selected" : ""}>${T(l)}</option>`).join("")}</select></div>
                    <div class="mm-val num"><b>—</b><small>${esc(c.display_unit || c.unit)}</small></div>
                    <canvas class="mm-spark"></canvas>
                    <div class="mm-stats mono"><span>min <b data-s="min">—</b></span><span>maks <b data-s="max">—</b></span><span>ort <b data-s="avg">—</b></span><span class="mm-sens">${esc(c.sensor || "")}${c.simulated ? " · " + T("sanal") : ""} · ${fmt(c.fs, 0)} Hz</span></div>
                </div>`).join("")}</div>
                <div class="actions-row"><button class="btn" type="button" id="mm-reset">${T("Min/Maks sıfırla")}</button><span class="muted small">${T("Değerler son 1 s penceresinden, saniyede 3 kez güncellenir.")}</span></div>`;
            host.querySelectorAll(".mm-mode").forEach((s) => (s.onchange = () => { MM.mode[s.dataset.id] = s.value; MM.stats[s.dataset.id] = null; MM.hist[s.dataset.id] = []; }));
            $("#mm-reset").onclick = () => { MM.stats = {}; MM.hist = {}; };
        }
        stop("mm"); timers.mm = setInterval(meterTick, 330); meterTick();
    }
    async function meterTick() {
        if (GOK.route() !== "view-multimetre" || document.hidden) return;
        const cards = [...document.querySelectorAll(".mm-card")]; if (!cards.length) { const n = (await channels()).length; if (n) meterEnter(); return; }
        let s; try { s = await getJ(`/api/lab/snapshot?window=6&max_points=5000&channels=${encodeURIComponent(cards.map((c) => c.dataset.id).join(","))}`); } catch (e) { return; }
        cards.forEach((card) => {
            const id = card.dataset.id, d0 = s.channels[id]; if (!d0 || !d0.v.length) return;
            const span = Math.max(1, 8 / (d0.fs || 1000)), tEnd = d0.t[d0.t.length - 1], d = { t: [], v: [] };   // yavaş kanallarda pencereyi uzat
            d0.t.forEach((t, i) => { if (t >= tEnd - span) { d.t.push(t); d.v.push(d0.v[i]); } });
            const m = window.GOKScope ? GOKScope.measure(d.t, d.v) : null; if (!m) return;
            const mode = MM.mode[id] || "avg", val = { avg: m.mean, rms: m.rms, pp: m.pp, freq: m.freq, max: m.max }[mode];
            const [num, un] = mode === "freq" ? [fmt(val), "Hz"] : si(val, (CH.find((c) => c.id === id) || {}).display_unit || "");
            card.querySelector(".mm-val b").textContent = num;
            card.querySelector(".mm-val small").textContent = un;
            if (val != null && isFinite(val)) {
                const st = MM.stats[id] || (MM.stats[id] = { min: val, max: val, sum: 0, n: 0 });
                st.min = Math.min(st.min, val); st.max = Math.max(st.max, val); st.sum += val; st.n++;
                card.querySelector('[data-s="min"]').textContent = fmt(st.min); card.querySelector('[data-s="max"]').textContent = fmt(st.max); card.querySelector('[data-s="avg"]').textContent = fmt(st.sum / st.n);
                const h = MM.hist[id] || (MM.hist[id] = []); h.push(val); if (h.length > 120) h.shift();
                spark(card.querySelector(".mm-spark"), h, css(getComputedStyle(card).getPropertyValue("--c").trim().replace(/^var\((.*)\)$/, "$1")) || css("--accent"));
            }
        });
    }

    // ================================================================= FFT
    const FF = { ch: "", win: "hann", span: 2, db: true, logx: false, hold: false, held: null, avg: 1, acc: null };
    async function fftEnter() {
        const host = $("#fft-body"); await channels();
        if (!CH.length) { host.innerHTML = noSource(); bindVirt(host); stop("fft"); timers.fft = setInterval(async () => { if ((await channels()).length) fftEnter(); }, 3000); return; }
        if (!CH.some((c) => c.id === FF.ch)) FF.ch = (CH.find((c) => /acc_x|piezo|v_l1/.test(c.id)) || CH[0]).id;
        host.innerHTML = `
            <div class="fft-bar panel">
                <label>${T("Kanal")}<select class="form-control" id="ff-ch">${CH.map((c) => `<option value="${esc(c.id)}"${c.id === FF.ch ? " selected" : ""}>${esc(c.name)}</option>`).join("")}</select></label>
                <label>${T("Pencere")}<select class="form-control" id="ff-win">${["hann", "hamming", "blackman", "flattop", "boxcar"].map((w) => `<option${w === FF.win ? " selected" : ""}>${w}</option>`).join("")}</select></label>
                <label>${T("Kayıt uzunluğu")}<select class="form-control" id="ff-span">${[0.5, 1, 2, 5, 10, 30].map((s) => `<option value="${s}"${s === FF.span ? " selected" : ""}>${s} s</option>`).join("")}</select></label>
                <label>${T("Ortalama")}<select class="form-control" id="ff-avg">${[1, 4, 8, 16].map((a) => `<option value="${a}"${a === FF.avg ? " selected" : ""}>${a}×</option>`).join("")}</select></label>
                <label class="check"><input type="checkbox" id="ff-db"${FF.db ? " checked" : ""}> dB</label>
                <label class="check"><input type="checkbox" id="ff-logx"${FF.logx ? " checked" : ""}> ${T("Log frekans")}</label>
                <label class="check"><input type="checkbox" id="ff-hold"${FF.hold ? " checked" : ""}> ${T("Tepe tutma")}</label>
            </div>
            <div class="kpis" id="ff-kpis"></div>
            <div class="panel"><canvas id="ff-cv" class="fft-cv"></canvas><div class="readout mono" id="ff-ro"></div></div>
            <div class="panel"><div class="panel-h"><h2>${T("Tepe noktaları")}</h2></div><div id="ff-peaks"></div></div>`;
        const reset = () => { FF.held = null; FF.acc = null; };
        $("#ff-ch").onchange = (e) => { FF.ch = e.target.value; reset(); };
        $("#ff-win").onchange = (e) => { FF.win = e.target.value; reset(); };
        $("#ff-span").onchange = (e) => { FF.span = +e.target.value; reset(); };
        $("#ff-avg").onchange = (e) => { FF.avg = +e.target.value; reset(); };
        $("#ff-db").onchange = (e) => { FF.db = e.target.checked; };
        $("#ff-logx").onchange = (e) => { FF.logx = e.target.checked; };
        $("#ff-hold").onchange = (e) => { FF.hold = e.target.checked; FF.held = null; };
        stop("fft"); timers.fft = setInterval(fftTick, 600); fftTick();
    }
    async function fftTick() {
        if (GOK.route() !== "view-fft" || document.hidden) return;
        let r; try { r = await post("/api/lab/analyze", { channel: FF.ch, window_s: FF.span, window: FF.win }); } catch (e) { $("#ff-ro").textContent = e.message; return; }
        const f = r.fft.freq_hz; let a = r.fft.amplitude;
        if (FF.avg > 1) { FF.acc = FF.acc && FF.acc.length === a.length ? FF.acc.map((x, i) => x + (a[i] - x) / FF.avg) : a.slice(); a = FF.acc; }
        if (FF.hold) { FF.held = FF.held && FF.held.length === a.length ? FF.held.map((x, i) => Math.max(x, a[i])) : a.slice(); }
        const unit = r.unit, dom = r.fft.dominant || {};
        // tepe noktaları + harmonikler
        const pk = []; for (let i = 2; i < a.length - 2; i++) if (a[i] > a[i - 1] && a[i] >= a[i + 1] && a[i] > a[i - 2] && a[i] >= a[i + 2]) pk.push(i);
        pk.sort((x, y) => a[y] - a[x]); const top = pk.slice(0, 8);
        const f0 = dom.frequency_hz, A1 = dom.amplitude; let h2 = 0;
        if (f0 > 0) for (let h = 2; h <= 10; h++) { const fi = h * f0; let best = 0; for (let i = 0; i < f.length; i++) if (Math.abs(f[i] - fi) <= 2 * (f[1] - f[0]) && a[i] > best) best = a[i]; h2 += best * best; }
        const thd = f0 > 0 && A1 ? Math.sqrt(h2) / A1 * 100 : null;
        const floor = [...a].sort((x, y) => x - y)[Math.floor(a.length / 2)];
        $("#ff-kpis").innerHTML = [["Baskın frekans", fmt(f0), "Hz"], ["Genlik", fmt(A1), unit], ["THD (10 harmonik)", fmt(thd, 2), "%"], ["Çözünürlük", fmt(r.n ? r.fs / r.n : f[1] - f[0]), "Hz"], ["Örnekleme", fmt(r.fs, 0), "Hz"], ["Gürültü tabanı", fmt(20 * Math.log10(floor || 1e-12), 1), "dB"]]
            .map(([l, v, u]) => `<div class="kpi"><span class="k">${T(l)}</span><span class="v num">${v}<small>${esc(u)}</small></span></div>`).join("");
        $("#ff-peaks").innerHTML = `<table class="data-table"><thead><tr><th>#</th><th class="n">${T("Frekans")} (Hz)</th><th class="n">${T("Genlik")} (${esc(unit)})</th><th class="n">dB</th><th class="n">${T("Harmonik")}</th></tr></thead><tbody>${top.map((i, k) => `<tr><td>${k + 1}</td><td class="n">${fmt(f[i])}</td><td class="n">${fmt(a[i])}</td><td class="n">${fmt(20 * Math.log10(a[i] + 1e-12), 1)}</td><td class="n">${f0 ? (f[i] / f0).toFixed(2) + "×" : "—"}</td></tr>`).join("")}</tbody></table>`;
        drawSpec(f, a, FF.hold ? FF.held : null, top, unit);
    }
    function drawSpec(f, a, held, top, unit) {
        const cv = $("#ff-cv"); if (!cv) return; const dpr = devicePixelRatio || 1, W = cv.clientWidth, H = Math.round(Math.min(420, W * 0.42));
        cv.width = W * dpr; cv.height = H * dpr; cv.style.height = H + "px"; const g = cv.getContext("2d"); g.setTransform(dpr, 0, 0, dpr, 0, 0);
        const box = { x: 58, y: 12, w: W - 72, h: H - 44 }; g.fillStyle = css("--plot-bg"); g.fillRect(0, 0, W, H);
        const y = (v) => (FF.db ? 20 * Math.log10(Math.max(v, 1e-9)) : v);
        const ys = a.map(y); let lo = FF.db ? Math.max(Math.min(...ys), Math.max(...ys) - 100) : 0, hi = Math.max(...ys, held ? Math.max(...held.map(y)) : -Infinity); if (hi <= lo) hi = lo + 1;
        const fmin = FF.logx ? Math.max(f[1], 0.1) : 0, fmax = f[f.length - 1];
        const X = (fr) => box.x + (FF.logx ? (Math.log10(Math.max(fr, fmin)) - Math.log10(fmin)) / (Math.log10(fmax) - Math.log10(fmin)) : (fr - fmin) / (fmax - fmin)) * box.w;
        const Y = (v) => box.y + box.h - (Math.min(hi, Math.max(lo, v)) - lo) / (hi - lo) * box.h;
        g.strokeStyle = css("--plot-grid"); g.fillStyle = css("--plot-axis"); g.font = "11px " + css("--font-mono"); g.lineWidth = 1;
        (window.LabCore ? LabCore.niceTicks(lo, hi, 6) : []).forEach((v) => { const yy = Math.round(Y(v)) + .5; g.beginPath(); g.moveTo(box.x, yy); g.lineTo(box.x + box.w, yy); g.stroke(); g.textAlign = "right"; g.fillText(fmt(v, 1), box.x - 6, yy + 4); });
        const xt = FF.logx ? [0.1, 1, 10, 100, 1000, 10000].filter((v) => v >= fmin && v <= fmax) : (window.LabCore ? LabCore.niceTicks(fmin, fmax, 8) : []);
        xt.forEach((v) => { const xx = Math.round(X(v)) + .5; g.beginPath(); g.moveTo(xx, box.y); g.lineTo(xx, box.y + box.h); g.stroke(); g.textAlign = "center"; g.fillText(fmt(v, 0), xx, box.y + box.h + 16); });
        g.fillStyle = css("--plot-text"); g.textAlign = "center"; g.fillText(T("Frekans") + " (Hz)", box.x + box.w / 2, H - 6);
        g.save(); g.translate(14, box.y + box.h / 2); g.rotate(-Math.PI / 2); g.fillText(FF.db ? "dB" : unit, 0, 0); g.restore();
        g.save(); g.beginPath(); g.rect(box.x, box.y, box.w, box.h); g.clip();
        if (held) { g.strokeStyle = css("--warn"); g.globalAlpha = .6; g.beginPath(); held.forEach((v, i) => (i ? g.lineTo(X(f[i]), Y(y(v))) : g.moveTo(X(f[i]), Y(y(v))))); g.stroke(); g.globalAlpha = 1; }
        const col = css("--ch2"), grd = g.createLinearGradient(0, box.y, 0, box.y + box.h); grd.addColorStop(0, col + "66"); grd.addColorStop(1, col + "05");
        g.beginPath(); g.moveTo(X(f[FF.logx ? 1 : 0]), box.y + box.h); a.forEach((v, i) => { if (!FF.logx || i > 0) g.lineTo(X(f[i]), Y(y(v))); }); g.lineTo(X(fmax), box.y + box.h); g.closePath(); g.fillStyle = grd; g.fill();
        g.strokeStyle = col; g.lineWidth = 1.3; g.beginPath(); a.forEach((v, i) => { if (FF.logx && !i) return; const p = [X(f[i]), Y(y(v))]; i <= (FF.logx ? 1 : 0) ? g.moveTo(...p) : g.lineTo(...p); }); g.stroke();
        g.fillStyle = css("--ch1"); g.font = "600 10px " + css("--font-mono"); g.textAlign = "center";
        top.slice(0, 5).forEach((i, k) => { const xx = X(f[i]), yy = Y(y(a[i])); g.beginPath(); g.moveTo(xx, yy - 3); g.lineTo(xx - 4, yy - 10); g.lineTo(xx + 4, yy - 10); g.fill(); g.fillText(`${k + 1}`, xx, yy - 14); });
        g.restore(); g.strokeStyle = css("--plot-grid-major"); g.strokeRect(box.x + .5, box.y + .5, box.w, box.h);
        cv.onmousemove = (e) => { const r = cv.getBoundingClientRect(), mx = e.clientX - r.left; let best = 0, bd = 1e9; f.forEach((fr, i) => { const d = Math.abs(X(fr) - mx); if (d < bd) { bd = d; best = i; } }); $("#ff-ro").textContent = `${fmt(f[best])} Hz → ${fmt(a[best])} ${unit} (${fmt(20 * Math.log10(a[best] + 1e-12), 1)} dB)`; };
    }

    // ================================================================= DATALOGGER
    async function logEnter() {
        const host = $("#log-body"); await channels();
        host.innerHTML = `
            <div class="log-grid">
                <section class="panel log-ctl">
                    <div class="panel-h"><h2>${T("Yeni kayıt")}</h2><span class="push" id="log-state"></span></div>
                    <div class="fields">
                        <div class="field wide"><label for="log-name">${T("Kayıt adı")}</label><input class="form-control" id="log-name" placeholder="${T("ör. Motor titreşim testi 1")}"></div>
                        <div class="field"><label for="log-iv">${T("Kayıt aralığı")}</label><select class="form-control" id="log-iv"><option value="0">${T("Tüm örnekler (tam hız)")}</option><option value="0.1">${T("0,1 s ortalama")}</option><option value="1">${T("1 s ortalama")}</option><option value="10">${T("10 s ortalama")}</option><option value="60">${T("1 dk ortalama")}</option></select></div>
                    </div>
                    <div class="log-chs">${CH.length ? CH.map((c) => `<label class="check"><input type="checkbox" value="${esc(c.id)}" checked> ${esc(c.name)} <span class="muted">(${esc(c.display_unit || c.unit)})</span></label>`).join("") : `<p class="muted">${T("Kaydedilecek kanal yok — önce bir veri kaynağı bağlayın.")}</p>`}</div>
                    <div class="actions-row"><button class="btn rec" id="log-start" type="button"><svg class="ic"><use href="#i-rec"/></svg>${T("Kaydı başlat")}</button><button class="btn" id="log-stop" type="button" disabled><svg class="ic"><use href="#i-stop"/></svg>${T("Durdur")}</button></div>
                </section>
                <section class="panel">
                    <div class="panel-h"><h2>${T("SD karttan içe aktar")}</h2></div>
                    <p class="muted small">${T("ESP32 SD datalogger firmware'inin yazdığı LOG_xxxx.GSL dosyasını seçin; kayıt deneyler arasına eklenir.")}</p>
                    <div class="actions-row"><input type="file" id="log-file" accept=".gsl,.GSL,.txt,.csv"><button class="btn" id="log-import" type="button">${T("İçe aktar")}</button></div>
                    <div class="muted small" id="log-imp-msg"></div>
                </section>
            </div>
            <section class="panel"><div class="panel-h"><h2>${T("Kayıtlar")}</h2><span class="sub">data/recordings</span></div><div id="log-list"></div></section>
            <section class="panel" id="log-trend-panel" hidden><div class="panel-h"><h2 id="log-trend-h">${T("Trend")}</h2></div><canvas id="log-cv" class="fft-cv"></canvas></section>`;
        $("#log-start").onclick = async () => {
            const chs = [...document.querySelectorAll(".log-chs input:checked")].map((i) => i.value);
            $("#log-start").disabled = true;
            try { await post("/api/rec/start", { name: $("#log-name").value, channels: chs, interval_s: +$("#log-iv").value }); $("#log-stop").disabled = false; GOK.toast(T("Kayıt başladı")); }
            catch (e) { $("#log-start").disabled = false; GOK.toast(e.message, true); }
            logTick();
        };
        $("#log-stop").onclick = async () => { const b = $("#log-stop"); b.disabled = true; b.lastChild.textContent = T("Durduruluyor…"); try { const r = await post("/api/rec/stop"); GOK.toast(T("Kayıt tamamlandı") + ": " + r.recording.name); } catch (e) { GOK.toast(e.message, true); } b.lastChild.textContent = T("Durdur"); logTick(); logList(); };
        $("#log-import").onclick = async () => {
            const f = $("#log-file").files[0], msg = $("#log-imp-msg"); if (!f) { msg.textContent = T("Önce bir dosya seçin."); return; }
            msg.textContent = T("İçe aktarılıyor…");
            try { const r = await post("/api/gsl/import", { name: f.name, text: await f.text() }); msg.textContent = `${T("İçe aktarıldı")}: ${r.experiment_id} · ${r.channels.map((c) => `${c.id} (${c.n})`).join(", ")}`; }
            catch (e) { msg.textContent = T("Hata") + ": " + e.message; }
        };
        stop("log"); timers.log = setInterval(logTick, 1000); logTick(); logList();
    }
    async function logTick() {
        if (GOK.route() !== "view-kayit") return; let s; try { s = await getJ("/api/rec/status"); } catch (e) { return; }
        const st = $("#log-state"); if (!st) return;
        st.innerHTML = s.recording ? `<span class="chip err">REC</span> <span class="mono">${new Date(s.elapsed_s * 1000).toISOString().slice(11, 19)} · ${fmt(s.bytes / 1024, 1)} kB · ${s.samples.toLocaleString()} ${T("örnek")}</span>` : `<span class="chip plain">${T("Hazır")}</span>`;
        $("#log-start").disabled = !!s.recording || !CH.length; $("#log-stop").disabled = !s.recording;
        const hb = document.getElementById("header-record-text"); if (hb) hb.textContent = s.recording ? "REC " + new Date(s.elapsed_s * 1000).toISOString().slice(11, 19) : T("Kayıt yok");
    }
    async function logList() {
        let r; try { r = await getJ("/api/rec/list"); } catch (e) { return; }
        const host = $("#log-list"); if (!host) return;
        host.innerHTML = r.recordings.length ? `<table class="data-table"><thead><tr><th>${T("Ad")}</th><th>${T("Başlangıç")}</th><th class="n">${T("Süre")}</th><th>${T("Kanallar")}</th><th class="n">${T("Boyut")}</th><th></th></tr></thead><tbody>${r.recordings.map((m) => `
            <tr><td>${esc(m.name)}</td><td class="mono">${new Date(m.started * 1000).toLocaleString()}</td><td class="n">${m.duration_s != null ? fmt(m.duration_s, 1) + " s" : "REC"}</td><td>${Object.keys(m.channels).length}</td><td class="n">${fmt(m.bytes / 1024, 1)} kB</td>
            <td class="row-act"><button class="btn small" data-trend="${esc(m.id)}">${T("Trend")}</button><a class="btn small" href="/api/rec/${encodeURIComponent(m.id)}/zip">ZIP</a><button class="btn small ghost" data-del="${esc(m.id)}">${T("Sil")}</button></td></tr>`).join("")}</tbody></table>`
            : `<p class="muted">${T("Henüz kayıt yok.")}</p>`;
        host.querySelectorAll("[data-trend]").forEach((b) => (b.onclick = () => showTrend(b.dataset.trend)));
        host.querySelectorAll("[data-del]").forEach((b) => (b.onclick = async () => { if (!confirm(T("Kayıt kalıcı olarak silinsin mi?"))) return; await fetch(`/api/rec/${encodeURIComponent(b.dataset.del)}`, { method: "DELETE" }); logList(); }));
    }
    async function showTrend(id) {
        const r = await getJ(`/api/rec/${encodeURIComponent(id)}/trend?max_points=1200`); const p = $("#log-trend-panel"); p.hidden = false; $("#log-trend-h").textContent = T("Trend") + " — " + r.meta.name;
        const cv = $("#log-cv"), dpr = devicePixelRatio || 1, W = cv.clientWidth, ids = Object.keys(r.series), rowH = 90, H = Math.max(120, ids.length * rowH + 30);
        cv.width = W * dpr; cv.height = H * dpr; cv.style.height = H + "px"; const g = cv.getContext("2d"); g.setTransform(dpr, 0, 0, dpr, 0, 0);
        g.fillStyle = css("--plot-bg"); g.fillRect(0, 0, W, H); g.font = "11px " + css("--font-mono");
        const tmax = Math.max(...ids.map((i) => r.series[i].t[r.series[i].t.length - 1] || 1));
        ids.forEach((id, k) => {
            const s = r.series[id], y0 = 10 + k * rowH, h = rowH - 18, lo = Math.min(...s.v), hi = Math.max(...s.v) || lo + 1, col = css(`--ch${(k % 6) + 1}`);
            g.strokeStyle = css("--plot-grid"); g.strokeRect(60.5, y0 + .5, W - 72, h);
            g.fillStyle = col; g.textAlign = "left"; g.fillText(`${s.name} (${s.unit})`, 66, y0 + 12);
            g.fillStyle = css("--plot-axis"); g.textAlign = "right"; g.fillText(fmt(hi), 56, y0 + 10); g.fillText(fmt(lo), 56, y0 + h);
            g.strokeStyle = col; g.lineWidth = 1.2; g.beginPath();
            s.t.forEach((t, i) => { const x = 60 + t / tmax * (W - 72), y = y0 + h - (s.v[i] - lo) / ((hi - lo) || 1) * (h - 4); i ? g.lineTo(x, y) : g.moveTo(x, y); }); g.stroke();
        });
        g.fillStyle = css("--plot-text"); g.textAlign = "center"; g.fillText(`0 … ${fmt(tmax, 1)} s`, W / 2, H - 6);
        p.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }

    window.addEventListener("gok:view", (e) => {
        const r = e.detail.route; Object.keys(timers).forEach(stop);
        if (r === "multimetre") meterEnter(); else if (r === "fft") fftEnter(); else if (r === "kayit") logEnter();
    });
    window.addEventListener("gok:sources", () => { const r = GOK.route(); if (r === "view-multimetre") meterEnter(); else if (r === "view-fft") fftEnter(); else if (r === "view-kayit") logEnter(); });
    const r0 = GOK.route(); if (r0 === "view-multimetre") meterEnter(); else if (r0 === "view-fft") fftEnter(); else if (r0 === "view-kayit") logEnter();
})();
