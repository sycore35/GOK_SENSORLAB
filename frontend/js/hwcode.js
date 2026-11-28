/**
 * GOK SensorScope — Donanım & Kodlar (#/donanim-kod): KiCad kartı (3D, şema, Gerber, BOM), pin haritası,
 * kart firmware'leri (ESP32 DAQ, Arduino, ESP32 SD logger, Pico) — kod görüntüleyici, kopyala, ZIP indir.
 */
(function () {
    "use strict";
    const $ = (s, r) => (r || document).querySelector(s);
    const T = (s) => (window.I18N ? I18N.t(s) : s);
    const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
    const PINS = [
        ["I²C SDA / SCL", "GPIO21 / GPIO22", "ADS1115 + J5 (I²C sensör)", "4,7 kΩ pull-up"],
        ["ADS1115 ALERT/RDY", "GPIO4", "U2", "dönüşüm hazır kesmesi"],
        ["Piezo hızlı ADC", "GPIO34", "U3A OPA2197 çıkışı", "5 kHz, G = 11"],
        ["AUX hızlı ADC", "GPIO35", "J4 0–10 V bölücü", "33 k / 10 k + BAT54S"],
        ["microSD CS / SCK / MISO / MOSI", "GPIO5 / 18 / 19 / 23", "J6 SD modülü", "SPI (VSPI)"],
        ["Durum LED", "GPIO2", "D1", "1 kΩ"],
        ["Kullanıcı butonu", "GPIO27", "SW1 → GND", "iç pull-up"],
        ["ADS A0 / A1 / A2 / A3", "I²C 0x48", "Piezo / Hall / NTC / AUX", "16-bit"],
    ];
    let FW = null, cur = 0;

    // Tek geçişli belirteçleyici: ham metin belirteçlere ayrılır, her parça ayrı kaçışlanır (varlıklar bozulmaz).
    const KW_C = "void|int|float|double|bool|char|uint8_t|uint16_t|uint32_t|uint64_t|int8_t|int16_t|int32_t|int64_t|size_t|const|static|volatile|return|if|else|for|while|do|switch|case|default|break|continue|struct|enum|unsigned|long|short|true|false|nullptr|sizeof|inline|auto";
    const KW_PY = "def|class|import|from|return|if|elif|else|for|while|in|not|and|or|True|False|None|try|except|finally|with|as|global|lambda|pass|break|continue|yield";
    const RE_C = new RegExp(String.raw`(\/\*[\s\S]*?\*\/|\/\/[^\n]*)|("(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*')|^([ \t]*#[ \t]*\w+)|\b(` + KW_C + String.raw`)\b|\b(0x[0-9a-fA-F]+|\d+(?:\.\d+)?[fFuUlL]*)\b`, "gm");
    const RE_PY = new RegExp(String.raw`(#[^\n]*)|("""[\s\S]*?"""|"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*')|\b(` + KW_PY + String.raw`)\b|\b(0x[0-9a-fA-F]+|\d+(?:\.\d+)?(?:e-?\d+)?)\b`, "g");
    function hl(code, lang) {
        const py = lang === "python", re = new RegExp(py ? RE_PY : RE_C);
        let out = "", last = 0, m;
        while ((m = re.exec(code))) {
            if (!m[0].length) { re.lastIndex++; continue; }
            out += esc(code.slice(last, m.index)); last = re.lastIndex;
            const cls = py ? (m[1] ? "c" : m[2] ? "s" : m[3] ? "k" : "n") : (m[1] ? "c" : m[2] ? "s" : m[3] ? "p" : m[4] ? "k" : "n");
            out += `<span class="tk-${cls}">${esc(m[0])}</span>`;
        }
        return out + esc(code.slice(last));
    }

    async function enter() {
        const host = $("#hw-body"); if (!host) return;
        let man = null; try { const r = await fetch("/hw/manifest.json"); if (r.ok) man = await r.json(); } catch (e) { /* */ }
        try { const r = await fetch("/api/firmware"); if (r.ok) FW = await r.json(); } catch (e) { FW = null; }
        const fws = (FW && (FW.firmware || FW.boards || FW)) || [];
        const base = "/hw/";
        const img = (k) => man && man.images && man.images[k] ? base + man.images[k] : null;
        const fil = (k) => man && man.files && man.files[k] ? base + man.files[k] : null;
        const st = (man && man.stats) || {};
        host.innerHTML = `
        <section class="hw-hero panel">
            <div class="hw-hero-txt">
                <div class="hw-kicker">KiCad 10 · 2 ${T("katman")} · FreeRouting</div>
                <h2>${esc(man ? man.title : "GOK DAQ ESP32 v1.0")}</h2>
                <p>${T("ESP32-DevKitC taşıyıcı kartı: 16-bit ADS1115, OPA2197 piezo ön yükselteci (G = 11), Hall, NTC, 0–10 V AUX girişi, I²C ivmeölçer başlığı ve microSD datalogger soketi.")}</p>
                <div class="hw-stats">${[["Bileşen", st.components], ["Net", st.nets], ["Boyut", st.width_mm ? `${st.width_mm}×${st.height_mm} mm` : null], ["Rotalama", st.routed_pct != null ? st.routed_pct + " %" : null], ["DRC hata", st.drc_errors]].filter((x) => x[1] != null).map(([l, v]) => `<div><b class="num">${esc(v)}</b><span>${T(l)}</span></div>`).join("")}</div>
                <div class="actions-row">${[["gerber_zip", "Gerber ZIP"], ["bom_csv", "BOM CSV"], ["schematic_pdf", "Şema PDF"], ["step", "STEP 3D"], ["readme", "README"]].map(([k, l]) => (fil(k) ? `<a class="btn small" href="${fil(k)}" download>${T(l)}</a>` : "")).join("") || `<span class="muted small">${T("Kart dosyaları hazırlanıyor (hardware/ klasörü).")}</span>`}</div>
            </div>
            <div class="hw-hero-img">${img("3d_iso") ? `<img src="${img("3d_iso")}" alt="${T("Kartın 3B görünümü")}">` : `<div class="hw-ph">${T("3B görüntü bekleniyor")}</div>`}</div>
        </section>
        <div class="hw-gal">${[["3d_top", "Üst görünüm"], ["3d_bottom", "Alt görünüm"], ["pcb_top", "PCB üst katman"], ["schematic_svg", "Şema"]].map(([k, l]) => (img(k) ? `<figure><a href="${img(k)}" target="_blank" rel="noopener"><img src="${img(k)}" alt="${T(l)}" loading="lazy"></a><figcaption>${T(l)}</figcaption></figure>` : "")).join("")}</div>
        <section class="panel"><div class="panel-h"><h2>${T("Pin haritası")}</h2><span class="sub">ESP32-DevKitC-32</span></div>
            <table class="data-table"><thead><tr><th>${T("Sinyal")}</th><th>ESP32</th><th>${T("Kart üzerinde")}</th><th>${T("Not")}</th></tr></thead><tbody>${PINS.map((r) => `<tr>${r.map((c, i) => `<td class="${i === 1 ? "mono" : ""}">${esc(T(c))}</td>`).join("")}</tr>`).join("")}</tbody></table></section>
        <section class="panel code-panel" id="kodlar"><div class="panel-h"><h2>${T("Kodlar — kart firmware'leri")}</h2><span class="sub">GSL1 ${T("protokolü: bütün kartlar aynı dili konuşur, program kanalları kendiliğinden tanır")}</span></div>
            ${fws.length ? `<div class="fw-tabs" role="tablist">${fws.map((f, i) => `<button type="button" role="tab" data-fw="${i}" aria-selected="${i === cur}">${esc(f.title || f.id)}<small>${esc(f.board || "")}</small></button>`).join("")}</div><div id="fw-view"></div>`
            : `<p class="muted">${T("Firmware listesi alınamadı (/api/firmware). firmware/ klasörüne bakın.")}</p>`}
        </section>
        <section class="panel"><div class="panel-h"><h2>GSL1 ${T("satır biçimi")}</h2></div>
            <pre class="code-pre small"><code>#GSL1 board=gok-daq-esp32 fw=1.0 ch=piezo:V:5000,hall:mT:200,ntc:degC:10,aux:V:200
D,1234567,ntc=24.81,hall=-0.42          ← ${T("tek örnek, yavaş kanallar")}
B,piezo,1234000,200,0.0123,0.0131,…    ← ${T("blok: ts0 µs, dt µs, değerler (hızlı kanal)")}
I,drop=0                                ← ${T("bilgi")}   E,…  ← ${T("hata")}</code></pre></section>`;
        host.querySelectorAll("[data-fw]").forEach((b) => (b.onclick = () => { cur = +b.dataset.fw; host.querySelectorAll("[data-fw]").forEach((x) => x.setAttribute("aria-selected", x === b)); showFw(fws); }));
        if (fws.length) showFw(fws);
    }
    function showFw(fws) {
        const f = fws[cur], v = $("#fw-view"); if (!f || !v) return;
        const files = f.files || [];
        v.innerHTML = `
            <div class="fw-head"><div>${f.readme ? `<details class="fw-readme"><summary>${T("Bağlantı ve yükleme talimatı")}</summary><pre class="code-pre small">${esc(f.readme)}</pre></details>` : ""}</div>
                <div class="actions-row"><a class="btn small primary" href="/api/firmware/${encodeURIComponent(f.id)}/download">${T("ZIP indir")}</a></div></div>
            ${files.map((fl, i) => `<div class="fw-file"><div class="fw-file-h"><span class="mono">${esc(fl.name)}</span><span class="muted small">${(fl.content || "").split("\n").length} ${T("satır")}</span><button class="btn small ghost" type="button" data-copy="${i}">${T("Kopyala")}</button></div>
                <pre class="code-pre"><code>${hl(fl.content || "", /\.py$/.test(fl.name) ? "python" : "c")}</code></pre></div>`).join("")}`;
        v.querySelectorAll("[data-copy]").forEach((b) => (b.onclick = async () => { try { await navigator.clipboard.writeText(files[+b.dataset.copy].content); GOK.toast(T("Kod panoya kopyalandı")); } catch (e) { GOK.toast(T("Kopyalanamadı"), true); } }));
    }
    window.addEventListener("gok:view", (e) => { if (e.detail.route === "donanim-kod") enter(); });
    window.addEventListener("gok:lang", () => { if (GOK.route() === "view-donanim-kod") enter(); });
    if (GOK.route() === "view-donanim-kod") enter();
})();
