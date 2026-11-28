/**
 * GOK_SENSORLAB — 70 modüllük platform arayüzü: katalogdan 12 kategorili menü, genel modül sayfası
 * (parametre formu → /api/suite/modules/{slug}/run/{tool} → KPI/grafik/tablo), platform doğrulama ekranı.
 */
(function () {
    "use strict";
    const $ = (s, r) => (r || document).querySelector(s);
    const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
    const fmt = (x) => (typeof x === "number" ? (window.LabCore ? LabCore.fmt(x) : (+x.toPrecision(5)).toString()) : x == null ? "—" : String(x));
    const api = async (url, body) => {
        const r = await fetch(url, body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
        const j = await r.json().catch(() => ({}));
        if (!r.ok) throw new Error(j.detail || r.statusText);
        return j;
    };
    const T = (x) => (window.I18N ? I18N.t(x) : x);
    let CAT = null, SOURCES = null;
    const detailCache = {};

    // ------------------------------------------------------------------ menü
    async function buildNav() {
        CAT = await api("/api/suite/catalog");
        const host = $("#suite-nav");
        host.innerHTML = CAT.categories.map((c) => `
            <details class="nav-cat" data-cat="${c.key}">
                <summary><span class="nc-num">${c.num}</span><span class="nc-name">${esc(c.name)}</span><span class="nc-count">${c.items.length}</span></summary>
                ${c.items.map((it) => it.route
                    ? `<a class="nav-item" href="#/${it.route}" data-route="${it.route}" data-q="${esc((it.label + " " + it.module_id).toLowerCase())}"><span class="nm">${String(it.module_id).padStart(2, "0")}</span>${esc(it.label)}</a>`
                    : `<span class="nav-item missing" title="Modül yüklenmedi"><span class="nm">${it.module_id}</span>${esc(it.label)}</span>`).join("")}
            </details>`).join("");
        host.querySelectorAll(".nav-cat > summary").forEach((s) => s.addEventListener("click", () => { try { localStorage.setItem("gok-nav-open", s.parentElement.dataset.cat); } catch (e) { /* */ } }));
        openCurrentCat();
        GOK.reroute();
    }
    function openCurrentCat() {
        const cur = document.querySelector('#suite-nav .nav-item[href="' + location.hash + '"]');
        let key = cur ? cur.closest(".nav-cat").dataset.cat : null;
        if (!key) { try { key = localStorage.getItem("gok-nav-open"); } catch (e) { /* */ } }
        document.querySelectorAll(".nav-cat").forEach((d) => { if (d.dataset.cat === (key || "overview")) d.open = true; });
    }
    $("#nav-filter").addEventListener("input", (e) => {
        const q = e.target.value.trim().toLowerCase();
        document.querySelectorAll(".nav-cat").forEach((d) => {
            let n = 0;
            d.querySelectorAll(".nav-item").forEach((a) => { const hit = !q || (a.dataset.q || "").includes(q); a.hidden = !hit; n += hit; });
            d.hidden = n === 0; if (q) d.open = n > 0;
        });
    });

    // ------------------------------------------------------------------ modül sayfası
    let current = null; // {slug, group, detail, tool}
    window.addEventListener("gok:view", (e) => {
        if (window.SuiteDash) SuiteDash.stop();
        if (e.detail.route === "dogrulama") return renderVerify(false);
        if (!e.detail.route.startsWith("m/")) return;
        const link = document.querySelector('#suite-nav .nav-item[data-route="' + e.detail.route + '"]');
        if (link) link.closest(".nav-cat").open = true;
        const [, slug, group] = e.detail.route.split("/");
        openModule(slug, group || null);
    });

    async function openModule(slug, group) {
        $("#mod-body").innerHTML = '<p class="muted">Yükleniyor…</p>';
        try {
            const [d] = await Promise.all([detailCache[slug] || api("/api/suite/modules/" + slug), SOURCES ? null : loadSources()]);
            detailCache[slug] = d;
            const tools = d.tools.filter((t) => !group || t.group === group);
            current = { slug, group, d, tools };
            const cat = CAT && CAT.categories.find((c) => c.key === d.category);
            const entry = cat && cat.items.find((i) => i.slug === slug && (i.group || null) === group);
            $("#mod-crumb").innerHTML = `<span>${cat ? cat.num + " · " + esc(cat.name) : ""}</span><span class="mod-no">${esc(T("Modül"))} ${String(d.id).padStart(2, "0")} / 70</span>`;
            $("#h-mod").textContent = (entry ? entry.label : d.name);
            document.title = $("#h-mod").textContent + " — GOK_SENSORLAB";
            $("#mod-summary").textContent = T(d.tr) + " — " + T(d.summary);
            $("#mod-actions").innerHTML = d.view ? `<a class="btn" href="#/${d.view}"><svg class="ic"><use href="#i-scope"/></svg>Canlı enstrüman ekranı</a>` : "";
            $("#mod-tabs").innerHTML = tools.map((t, i) => `<button type="button" role="tab" class="mod-tab" data-i="${i}" aria-selected="false">${esc(t.title)}${t.mutates ? ' <span class="chip warn">kayıt</span>' : ""}</button>`).join("");
            $("#mod-tabs").querySelectorAll(".mod-tab").forEach((b) => b.addEventListener("click", () => selectTool(+b.dataset.i, true)));
            renderFeatures(d);
            if (slug === "dashboard" && !group && window.SuiteDash) {
                $("#mod-tabs").insertAdjacentHTML("afterbegin", '<button type="button" role="tab" class="mod-tab" id="tab-dash" aria-selected="true">Kontrol paneli</button>');
                $("#tab-dash").addEventListener("click", () => { $("#mod-tabs").querySelectorAll(".mod-tab").forEach((b) => b.setAttribute("aria-selected", b.id === "tab-dash" ? "true" : "false")); SuiteDash.render($("#mod-body"), CAT); });
                $("#mod-tabs").querySelectorAll(".mod-tab[data-i]").forEach((b) => b.addEventListener("click", () => { SuiteDash.stop(); $("#tab-dash").setAttribute("aria-selected", "false"); }));
                document.getElementById("view-module").classList.add("is-dash");
                SuiteDash.render($("#mod-body"), CAT);
                return;
            }
            document.getElementById("view-module").classList.remove("is-dash");
            const first = Math.max(0, tools.findIndex((t) => !t.mutates));
            selectTool(first, !tools[first] || !tools[first].mutates);
        } catch (err) {
            $("#mod-body").innerHTML = `<div class="panel err-panel">Modül açılamadı: ${esc(err.message)}</div>`;
        }
    }
    async function loadSources() { try { SOURCES = await api("/api/suite/sources"); } catch (e) { SOURCES = { live: [], generated: [] }; } }

    function renderFeatures(d) {
        const lbl = { implemented: "Uygulandı", hardware: "Donanım / SDK gerekir", planned: "Planlandı" };
        $("#mod-feat-sum").textContent = `${d.features_implemented}/${d.features_total} ${T("uygulandı")} · ${d.features_hardware} ${T("donanım")} · ${d.features_planned} ${T("planlı")}`;
        $("#mod-feat-list").innerHTML = d.features.map((f) => `<li class="ft ${f.status}" title="${lbl[f.status]}"><span class="dot"></span>${esc(f.name)}</li>`).join("");
    }

    function field(p) {
        const id = "p-" + p.name, unit = p.unit ? ` <small>${esc(p.unit)}</small>` : "";
        const lab = `<label for="${id}">${esc(p.label)}${unit}</label>`;
        if (p.type === "select") return `<div class="field">${lab}<select class="form-control" id="${id}" name="${p.name}">${p.options.map((o) => `<option value="${esc(o[0])}"${String(o[0]) === String(p.default) ? " selected" : ""}>${esc(o[1])}</option>`).join("")}</select></div>`;
        if (p.type === "source") {
            const opt = (o) => `<option value="${esc(o.value)}"${o.value === p.default ? " selected" : ""}>${esc(o.label)}</option>`;
            return `<div class="field wide">${lab}<select class="form-control" id="${id}" name="${p.name}"><optgroup label="Canlı kanallar">${SOURCES.live.map(opt).join("")}</optgroup><optgroup label="Sanal sinyaller">${SOURCES.generated.map(opt).join("")}</optgroup></select></div>`;
        }
        if (p.type === "bool") return `<div class="field chk"><label class="check"><input type="checkbox" id="${id}" name="${p.name}"${p.default ? " checked" : ""}> ${esc(p.label)}</label></div>`;
        if (p.type === "textarea") return `<div class="field full">${lab}<textarea class="form-control mono" id="${id}" name="${p.name}" rows="5" spellcheck="false">${esc(p.default)}</textarea></div>`;
        if (p.type === "text") return `<div class="field wide">${lab}<input class="form-control" id="${id}" name="${p.name}" type="text" value="${esc(p.default)}"></div>`;
        const st = p.step || (p.type === "int" ? 1 : "any");
        return `<div class="field">${lab}<input class="form-control" id="${id}" name="${p.name}" type="number" step="${st}"${p.min != null ? ` min="${p.min}"` : ""}${p.max != null ? ` max="${p.max}"` : ""} value="${p.default ?? ""}"></div>`;
    }

    function selectTool(i, autorun) {
        const t = current.tools[i];
        $("#mod-tabs").querySelectorAll(".mod-tab").forEach((b) => b.setAttribute("aria-selected", +b.dataset.i === i ? "true" : "false"));
        if (!t) { $("#mod-body").innerHTML = '<div class="panel">Bu menü girdisi için araç yok.</div>'; return; }
        current.tool = t;
        $("#mod-body").innerHTML = `
            <form class="panel mod-form" id="mod-form" novalidate>
                <div class="panel-h"><h2>${esc(t.title)}</h2><div class="push"><button class="btn primary" type="submit"><svg class="ic"><use href="#i-play"/></svg>${t.mutates ? "Uygula" : "Çalıştır"}</button></div></div>
                <div class="fields">${(t.params || []).map(field).join("") || '<p class="muted">Parametre yok.</p>'}</div>
            </form>
            <div id="mod-result" aria-live="polite"></div>`;
        $("#mod-form").addEventListener("submit", (e) => { e.preventDefault(); runTool(); });
        if (autorun) runTool();
    }

    function collect() {
        const out = {};
        (current.tool.params || []).forEach((p) => {
            const el = document.getElementById("p-" + p.name); if (!el) return;
            if (p.type === "bool") out[p.name] = el.checked;
            else if (p.type === "number" || p.type === "int") { if (el.value !== "") out[p.name] = p.type === "int" ? parseInt(el.value, 10) : parseFloat(el.value); }
            else out[p.name] = el.value;
        });
        return out;
    }

    async function runTool() {
        const res = $("#mod-result"), t0 = performance.now();
        res.innerHTML = '<div class="panel muted">Hesaplanıyor…</div>';
        try {
            const r = await api(`/api/suite/modules/${current.slug}/run/${current.tool.id}`, collect());
            renderResult(res, r, performance.now() - t0);
            if (current.tool.mutates) delete detailCache[current.slug];
        } catch (err) {
            res.innerHTML = `<div class="panel err-panel" role="alert"><b>Hata:</b> ${esc(err.message)}</div>`;
        }
    }

    function renderResult(host, r, ms) {
        let h = "";
        if (r.simulated) h += '<div class="sim-banner"><span class="led warn"></span>Sanal veri: sonuçlar sentetik sinyalden hesaplandı.</div>';
        if (r.kpis.length) h += `<div class="kpis">${r.kpis.map((k) => `<div class="kpi ${k.status || ""}"><span class="k">${esc(k.label)}</span><span class="v num">${esc(fmt(k.value))}<small>${esc(k.unit || "")}</small></span></div>`).join("")}</div>`;
        h += r.charts.map((c, i) => `<div class="panel chart-panel"><div class="panel-h"><h3>${esc(c.title)}</h3><div class="push"><span class="readout mono" id="ro-${i}"></span><button class="btn small ghost" type="button" data-csv="${i}">CSV</button><button class="btn small ghost" type="button" data-png="${i}">PNG</button></div></div><canvas class="suite-plot" data-i="${i}" role="img" aria-label="${esc(c.title)}"></canvas>${legend(c)}</div>`).join("");
        h += r.tables.map((t) => `<div class="panel"><div class="panel-h"><h3>${esc(t.title)}</h3><span class="sub">${t.rows.length} satır</span></div><div class="tbl-wrap"><table class="data-table"><thead><tr>${t.columns.map((c) => `<th>${esc(c)}</th>`).join("")}</tr></thead><tbody>${t.rows.slice(0, 500).map((row) => `<tr>${row.map((v) => `<td class="${typeof v === "number" ? "n" : ""}">${esc(fmt(typeof v === "object" && v !== null ? JSON.stringify(v) : v))}</td>`).join("")}</tr>`).join("")}</tbody></table></div></div>`).join("");
        if (r.notes.length) h += `<div class="panel notes">${r.notes.map((n) => `<p>${esc(n)}</p>`).join("")}</div>`;
        h += `<p class="muted small">${esc(T("Süre"))} ${ms.toFixed(0)} ms</p>`;
        host.innerHTML = h;
        host.querySelectorAll("canvas.suite-plot").forEach((cv) => Plot.draw(cv, r.charts[+cv.dataset.i], document.getElementById("ro-" + cv.dataset.i)));
        host.querySelectorAll("[data-csv]").forEach((b) => b.addEventListener("click", () => downloadCSV(r.charts[+b.dataset.csv])));
        host.querySelectorAll("[data-png]").forEach((b) => b.addEventListener("click", () => {
            const cv = host.querySelector(`canvas[data-i="${b.dataset.png}"]`); const a = document.createElement("a");
            a.href = cv.toDataURL("image/png"); a.download = (r.charts[+b.dataset.png].title || "grafik") + ".png"; a.click();
        }));
        current.lastResult = r;
    }
    function legend(c) {
        if (c.type === "heatmap" || c.series.length < 2) return "";
        return `<div class="legend">${c.series.map((s, i) => `<span><i style="background:var(--ch${(i % 6) + 1})"></i>${esc(s.name)}</span>`).join("")}</div>`;
    }
    function downloadCSV(c) {
        let rows;
        if (c.type === "heatmap") rows = [["y\\x", ...c.x], ...c.y.map((y, j) => [y, ...c.z[j]])];
        else { const xs = c.labels || c.x; rows = [[c.xlabel || "x", ...c.series.map((s) => s.name)], ...xs.map((x, i) => [x, ...c.series.map((s) => s.y[i])])]; }
        const blob = new Blob([rows.map((r) => r.join(",")).join("\n")], { type: "text/csv" });
        const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = (c.title || "veri") + ".csv"; a.click();
        setTimeout(() => URL.revokeObjectURL(a.href), 2000);
    }
    window.addEventListener("gok:lang", () => {
        if (current && GOK.route() === "view-module") { $("#mod-summary").textContent = T(current.d.tr) + " — " + T(current.d.summary); const n = document.querySelector("#mod-crumb .mod-no"); if (n) n.textContent = `${T("Modül")} ${String(current.d.id).padStart(2, "0")} / 70`; renderFeatures(current.d); }
        window.dispatchEvent(new Event("gok:redraw"));
    });
    window.addEventListener("gok:redraw", () => {
        if (!current || !current.lastResult) return;
        document.querySelectorAll("#mod-result canvas.suite-plot").forEach((cv) => Plot.draw(cv, current.lastResult.charts[+cv.dataset.i], document.getElementById("ro-" + cv.dataset.i)));
    });

    // ------------------------------------------------------------------ çizim
    const Plot = (function () {
        const css = (n) => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
        const ticks = (a, b, n) => (window.LabCore ? LabCore.niceTicks(a, b, n) : [a, b]);
        function range(arr) { let lo = Infinity, hi = -Infinity; for (const v of arr) if (v != null && isFinite(v)) { if (v < lo) lo = v; if (v > hi) hi = v; } if (lo === Infinity) return [0, 1]; if (lo === hi) { lo -= 1; hi += 1; } return [lo, hi]; }
        function heatColor(t) { // koyu grafit → camgöbeği → sarı (algısal olarak sıralı)
            t = Math.max(0, Math.min(1, t));
            const s = [[13, 15, 17], [24, 60, 92], [32, 128, 150], [76, 195, 217], [190, 220, 120], [245, 197, 66]];
            const f = t * (s.length - 1), i = Math.min(Math.floor(f), s.length - 2), u = f - i;
            return `rgb(${s[i].map((c, k) => Math.round(c + (s[i + 1][k] - c) * u)).join(",")})`;
        }
        function draw(cv, c, ro) {
            const dpr = window.devicePixelRatio || 1, W = cv.clientWidth || 600, H = Math.max(220, Math.min(360, W * 0.42));
            cv.width = W * dpr; cv.height = H * dpr; cv.style.height = H + "px";
            const g = cv.getContext("2d"); g.setTransform(dpr, 0, 0, dpr, 0, 0);
            const box = { x: 62, y: 10, w: W - 76, h: H - 46 };
            g.fillStyle = css("--plot-bg"); g.fillRect(0, 0, W, H);
            g.font = "11px " + css("--font-mono");
            const isBar = c.type === "bar" && c.labels;
            let xs = isBar ? c.labels.map((_, i) => i) : c.x.map(Number);
            const lx = !isBar && c.logx, ly = c.logy;
            const tx = (v) => (lx ? Math.log10(Math.max(v, 1e-12)) : v), ty = (v) => (ly ? Math.log10(Math.max(v, 1e-12)) : v);
            let xr, yr;
            if (c.type === "heatmap") { xr = range(c.y ? c.x : []); yr = range(c.y); }
            else { xr = isBar ? [-0.6, xs.length - 0.4] : range(xs.map(tx)); yr = range([].concat(...c.series.map((s) => s.y.map(ty)))); if (c.type === "bar") { yr[0] = Math.min(0, yr[0]); yr[1] = Math.max(0, yr[1]); } }
            const pad = (yr[1] - yr[0]) * 0.06; if (c.type !== "heatmap") { yr = [yr[0] - pad, yr[1] + pad]; }
            const px = (v) => box.x + (v - xr[0]) / (xr[1] - xr[0]) * box.w, py = (v) => box.y + box.h - (v - yr[0]) / (yr[1] - yr[0]) * box.h;
            // ızgara
            g.strokeStyle = css("--plot-grid"); g.fillStyle = css("--plot-axis"); g.lineWidth = 1;
            ticks(yr[0], yr[1], 5).forEach((v) => { const y = Math.round(py(v)) + .5; g.beginPath(); g.moveTo(box.x, y); g.lineTo(box.x + box.w, y); g.stroke(); g.textAlign = "right"; g.fillText(fmt(ly ? 10 ** v : v), box.x - 6, y + 4); });
            if (!isBar) ticks(xr[0], xr[1], 7).forEach((v) => { const x = Math.round(px(v)) + .5; g.beginPath(); g.moveTo(x, box.y); g.lineTo(x, box.y + box.h); g.stroke(); g.textAlign = "center"; g.fillText(fmt(lx ? 10 ** v : v), x, box.y + box.h + 15); });
            g.fillStyle = css("--plot-text"); g.textAlign = "center"; g.fillText(window.I18N ? I18N.t(c.xlabel || "") : (c.xlabel || ""), box.x + box.w / 2, H - 6);
            g.save(); g.translate(12, box.y + box.h / 2); g.rotate(-Math.PI / 2); g.fillText(window.I18N ? I18N.t(c.ylabel || "") : (c.ylabel || ""), 0, 0); g.restore();
            g.save(); g.beginPath(); g.rect(box.x, box.y, box.w, box.h); g.clip();
            if (c.type === "heatmap") {
                const flat = [].concat(...c.z).filter((v) => v != null && isFinite(v)); const zr = range(flat);
                const nx = c.x.length, ny = c.y.length, cw = box.w / nx + 1, ch = box.h / ny + 1;
                for (let j = 0; j < ny; j++) for (let i = 0; i < nx; i++) { const v = c.z[j][i]; g.fillStyle = v == null ? "#000" : heatColor((v - zr[0]) / (zr[1] - zr[0])); g.fillRect(box.x + i * box.w / nx, box.y + box.h - (j + 1) * box.h / ny, cw, ch); }
            } else {
                c.series.forEach((s, k) => {
                    const col = css("--ch" + ((k % 6) + 1)); g.strokeStyle = col; g.fillStyle = col; g.lineWidth = 1.5;
                    if (c.type === "bar") {
                        const bw = Math.max(2, box.w / xs.length * 0.7 / c.series.length);
                        s.y.forEach((v, i) => { if (v == null) return; const x = px(xs[i]) - bw * c.series.length / 2 + k * bw, y0 = py(Math.max(0, yr[0])), y1 = py(ty(v)); g.fillRect(x, Math.min(y0, y1), bw - 1, Math.abs(y1 - y0)); });
                    } else if (c.type === "scatter") {
                        s.y.forEach((v, i) => { if (v == null) return; g.beginPath(); g.arc(px(tx(xs[i])), py(ty(v)), 2.5, 0, 7); g.fill(); });
                    } else {
                        g.beginPath(); let on = false, prev = null;
                        s.y.forEach((v, i) => { if (v == null || !isFinite(v)) { on = false; return; } const x = px(tx(xs[i])), y = py(ty(v)); if (!on) { g.moveTo(x, y); on = true; } else { if (c.type === "step") g.lineTo(x, prev); g.lineTo(x, y); } prev = y; });
                        g.stroke();
                    }
                });
            }
            g.restore();
            g.strokeStyle = css("--plot-grid-major"); g.strokeRect(box.x + .5, box.y + .5, box.w, box.h);
            if (isBar) { g.fillStyle = css("--plot-axis"); g.textAlign = "center"; const step = Math.ceil(c.labels.length / Math.max(1, box.w / 60)); c.labels.forEach((l, i) => { if (i % step === 0) g.fillText(String(l).slice(0, 10), px(i), box.y + box.h + 15); }); }
            // okuma imleci
            cv.onmousemove = (e) => {
                if (!ro) return; const r = cv.getBoundingClientRect(), mx = e.clientX - r.left;
                if (c.type === "heatmap") { const i = Math.floor((mx - box.x) / box.w * c.x.length), j = Math.floor((box.y + box.h - (e.clientY - r.top)) / box.h * c.y.length); if (c.z[j] && c.z[j][i] != null) ro.textContent = `x ${fmt(c.x[i])} · y ${fmt(c.y[j])} · ${fmt(c.z[j][i])} ${c.zlabel || ""}`; return; }
                const xv = xr[0] + (mx - box.x) / box.w * (xr[1] - xr[0]); let best = 0, bd = Infinity;
                xs.forEach((x, i) => { const d = Math.abs(tx(x) - xv); if (d < bd) { bd = d; best = i; } });
                ro.textContent = `${isBar ? c.labels[best] : fmt(xs[best])} → ` + c.series.map((s) => `${s.name}: ${fmt(s.y[best])}`).join(" · ");
            };
            cv.onmouseleave = () => { if (ro) ro.textContent = ""; };
        }
        return { draw };
    })();

    // ------------------------------------------------------------------ doğrulama
    async function renderVerify(run) {
        const host = $("#ver-body"); host.innerHTML = `<p class="muted">${run ? "Bütün araçlar çalıştırılıyor…" : "Yükleniyor…"}</p>`;
        try {
            const v = await api("/api/suite/verify" + (run ? "?run_tools=true" : ""));
            const f = v.features, pct = (n) => (100 * n / Math.max(1, v.features_total)).toFixed(1);
            const fails = v.runs.filter((r) => !r.ok);
            host.innerHTML = `
                <div class="verdict ${v.ok ? "ok" : "alarm"}"><span class="led ${v.ok ? "ok" : "alarm"}"></span>${v.ok ? "Bütün denetimler geçti" : "Denetim hatası var"}</div>
                <div class="kpis">
                    <div class="kpi"><span class="k">Modül</span><span class="v num">${v.modules}<small>/ 70</small></span></div>
                    <div class="kpi"><span class="k">Ana menü kategorisi</span><span class="v num">${v.categories}<small>/ 12</small></span></div>
                    <div class="kpi"><span class="k">Menü girdisi</span><span class="v num">${v.menu_entries}</span></div>
                    <div class="kpi"><span class="k">Araç</span><span class="v num">${v.tools_total}</span></div>
                    <div class="kpi"><span class="k">Özellik</span><span class="v num">${v.features_total}</span></div>
                    <div class="kpi ok"><span class="k">Uygulandı</span><span class="v num">${f.implemented}<small>${pct(f.implemented)} %</small></span></div>
                    <div class="kpi warn"><span class="k">Donanım / SDK gerekir</span><span class="v num">${f.hardware}<small>${pct(f.hardware)} %</small></span></div>
                    <div class="kpi"><span class="k">Planlandı</span><span class="v num">${f.planned}<small>${pct(f.planned)} %</small></span></div>
                </div>
                <div class="panel"><div class="panel-h"><h2>Denetimler</h2></div><table class="data-table"><thead><tr><th>Durum</th><th>Denetim</th><th>Ayrıntı</th></tr></thead><tbody>
                    ${v.checks.map((c) => `<tr><td><span class="chip ${c.ok ? "ok" : "err"}">${c.ok ? "GEÇTİ" : "KALDI"}</span></td><td>${esc(c.check)}</td><td class="muted">${esc(c.detail)}</td></tr>`).join("")}
                </tbody></table></div>
                <div class="panel"><div class="panel-h"><h2>Kategoriler</h2></div><table class="data-table"><thead><tr><th>No</th><th>Kategori</th><th class="n">Modül</th><th class="n">Menü girdisi</th><th>Modül numaraları</th></tr></thead><tbody>
                    ${v.per_category.map((c) => `<tr><td class="n">${c.num}</td><td>${esc(c.name)}</td><td class="n">${c.modules.length}</td><td class="n">${c.menu_entries}</td><td class="mono">${c.modules.join(", ")}</td></tr>`).join("")}
                </tbody></table></div>
                ${run ? `<div class="panel"><div class="panel-h"><h2>Araç çalıştırma</h2><span class="sub">${v.runs.length - fails.length}/${v.runs.length} başarılı · toplam ${v.runs.reduce((a, r) => a + r.ms, 0).toFixed(0)} ms</span></div>
                    ${fails.length ? `<table class="data-table"><thead><tr><th>Modül</th><th>Araç</th><th>Hata</th></tr></thead><tbody>${fails.map((r) => `<tr><td>${r.module} ${esc(r.slug)}</td><td>${esc(r.tool)}</td><td class="err">${esc(r.error)}</td></tr>`).join("")}</tbody></table>` : '<p class="ok-text">Bütün araçlar varsayılan parametrelerle hatasız çalıştı.</p>'}</div>` : ""}`;
        } catch (err) { host.innerHTML = `<div class="panel err-panel">${esc(err.message)}</div>`; }
    }
    $("#ver-run").addEventListener("click", () => renderVerify(true));

    buildNav().catch((e) => { $("#suite-nav").innerHTML = `<p class="nav-loading err">Katalog alınamadı: ${esc(e.message)}</p>`; });
})();
