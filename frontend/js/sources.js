/**
 * GOK_SENSORLAB — Veri kaynağı / sensör bağlantısı ekranı (#/kaynak) ve üst çubuktaki kaynak + sanal sensör düğmeleri.
 * Sanal sensör hiçbir zaman otomatik açılmaz; yalnız "Sanal sensörü başlat" ile.
 */
(function () {
    "use strict";
    const $ = (s, r) => (r || document).querySelector(s);
    const T = (s) => (window.I18N ? I18N.t(s) : s);
    const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
    const api = async (url, body) => {
        const r = await fetch(url, body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
        const j = await r.json().catch(() => ({}));
        if (!r.ok) throw new Error(j.detail || r.statusText);
        return j;
    };
    const BAUDS = [9600, 19200, 38400, 57600, 115200, 230400, 460800, 921600, 2000000];

    // cihaz kimliği -> görünüm (ikon, grup, alanlar)
    const SERIAL = ["port", "baud"];
    const LINES = ["columns", "units", "time_col", "fs_hint_hz", "gain", "offset"];
    const KINDS = {
        gokdaq: { icon: "i-cpu", grp: "Mikrodenetleyici", fields: [...SERIAL], baud: 921600, fmt: "#GSL1 başlığı · D,ts,ad=değer · B,ad,ts0,dt,değerler" },
        esp32: { icon: "i-cpu", grp: "Mikrodenetleyici", fields: [...SERIAL, "columns", "units", "fs_hint_hz"], baud: 460800, cols: "piezo", units: "mV", fs: 1000,
            fmt: "S,seq,ts_us,adc,mv · T,ts_us,v1,v2 · v1,v2" },
        arduino: { icon: "i-cpu", grp: "Mikrodenetleyici", fields: [...SERIAL, ...LINES], baud: 115200, cols: "a0", units: "V", fs: 100,
            fmt: "Serial.println(v1 + \",\" + v2) · Serial Plotter: temp:23.4 hum:45" },
        stm32: { icon: "i-cpu", grp: "Mikrodenetleyici", fields: [...SERIAL, ...LINES], baud: 921600, cols: "ch0", units: "V", fs: 1000, fmt: "printf(\"%lu,%f\\n\", t_us, v) + time_col=us" },
        pico: { icon: "i-cpu", grp: "Mikrodenetleyici", fields: [...SERIAL, ...LINES], baud: 115200, cols: "ch0", units: "V", fs: 100, fmt: "print(f\"{v1},{v2}\")" },
        ads1115: { icon: "i-cpu", grp: "Mikrodenetleyici", fields: [...SERIAL, "pga_range_v", "adc_channels", "fs_hint_hz"], baud: 115200, fs: 860, fmt: "ADS,ts_us,raw0,raw1…" },
        datalogger: { icon: "i-file", grp: "Datalogger ve endüstriyel", fields: [...SERIAL, ...LINES], baud: 9600, cols: "ch1,ch2", units: "V", fs: 1, fmt: "1.23;4.56 · 1.23<TAB>4.56 · 1.23 4.56" },
        modbus: { icon: "i-link", grp: "Datalogger ve endüstriyel", fields: [...SERIAL, "parity", "slave", "fc", "start_reg", "reg_count", "poll_hz", "signed", "columns", "units", "gain", "offset"], baud: 9600, units: "", fmt: "FC03/FC04 · RTU · CRC16" },
        network: { icon: "i-link", grp: "Ağ", fields: ["proto", "host", "net_port", ...LINES], cols: "ch0", units: "V", fs: 100, fmt: "TCP: ESP32 WiFiServer · UDP: sendto(\"v1,v2\\n\")" },
        nidaq: { icon: "i-gauge", grp: "Laboratuvar DAQ", fields: ["device_name", "channel_name", "sample_rate_hz", "voltage_range", "terminal_config"], fmt: "NI-DAQmx sürücüsü gerekir" },
        virtual: { icon: "i-zap", grp: "Simülasyon", fields: [], fmt: "19 kanal · 14 sensör türü (yalnız test için)" },
    };
    const GROUP_ORDER = ["Mikrodenetleyici", "Datalogger ve endüstriyel", "Ağ", "Laboratuvar DAQ", "Simülasyon"];
    let DEVICES = [], PORTS = [], sel = null, pollT = null;

    function fieldHtml(f, k) {
        const id = "src-" + f, inp = (lab, html, help) => `<div class="field${["columns", "units", "gain", "offset", "port", "host"].includes(f) ? " wide" : ""}"><label for="${id}">${esc(T(lab))}</label>${html}${help ? `<small>${esc(T(help))}</small>` : ""}</div>`;
        const txt = (v, ph) => `<input class="form-control" id="${id}" value="${esc(v)}" placeholder="${esc(ph || "")}">`;
        const num = (v, mn, mx, st) => `<input class="form-control" type="number" id="${id}" value="${v}" min="${mn}" max="${mx}" step="${st || "any"}">`;
        const sel_ = (opts, v) => `<select class="form-control" id="${id}">${opts.map((o) => { const [val, lab] = Array.isArray(o) ? o : [o, o]; return `<option value="${esc(val)}"${String(val) === String(v) ? " selected" : ""}>${esc(T(String(lab)))}</option>`; }).join("")}</select>`;
        switch (f) {
            case "port": return inp("Giriş portu (USB / COM / tty)", `<div class="port-row">${sel_(PORTS.length ? PORTS.map((p) => [p.device, `${p.device} — ${p.description}`]) : [["", "Port bulunamadı — kabloyu takıp Tara'ya basın"]], PORTS[0] ? PORTS[0].device : "")}<button class="btn" type="button" id="src-scan"><svg class="ic"><use href="#i-refresh"/></svg>${esc(T("Tara"))}</button></div><input class="form-control port-manual" id="src-port-manual" placeholder="${esc(T("veya elle: /dev/tty.usbserial-0001, COM3"))}">`);
            case "baud": return inp("Baud hızı", sel_(BAUDS, k.baud || 115200), "8N1");
            case "columns": return inp("Kanal adları (virgülle)", txt(k.cols || "ch0", "temp,hum,basinc"), "Serial Plotter 'ad:değer' satırlarında otomatik");
            case "units": return inp("Birimler (virgülle)", txt(k.units ?? "V", "°C,%RH,bar"));
            case "time_col": return inp("İlk sütun zaman damgası", sel_([["none", "Yok (PC saati)"], ["us", "Mikrosaniye"], ["ms", "Milisaniye"], ["s", "Saniye"]], "none"));
            case "fs_hint_hz": return inp("Beklenen örnekleme (Hz)", num(k.fs || 100, 0.01, 1e6));
            case "gain": return inp("Ölçek katsayısı (virgülle)", txt("", "1"), "fiziksel = ham × katsayı + ofset");
            case "offset": return inp("Ofset (virgülle)", txt("", "0"));
            case "pga_range_v": return inp("PGA aralığı (± V)", sel_(["6.144", "4.096", "2.048", "1.024", "0.512", "0.256"], "4.096"));
            case "adc_channels": return inp("ADC kanalları", txt("0", "0,1"));
            case "parity": return inp("Parite", sel_([["N", "Yok (8N1)"], ["E", "Çift (8E1)"], ["O", "Tek (8O1)"]], "N"));
            case "slave": return inp("Cihaz adresi (slave)", num(1, 1, 247, 1));
            case "fc": return inp("Fonksiyon", sel_([["3", "03 Holding register"], ["4", "04 Input register"]], "3"));
            case "start_reg": return inp("Başlangıç register", num(0, 0, 65535, 1));
            case "reg_count": return inp("Register adedi", num(2, 1, 60, 1));
            case "poll_hz": return inp("Yoklama hızı (Hz)", num(2, 0.1, 100));
            case "signed": return inp("İşaretli (int16)", sel_([["false", "Hayır"], ["true", "Evet"]], "false"));
            case "proto": return inp("Protokol", sel_([["tcp", "TCP istemci"], ["udp", "UDP dinleyici"]], "tcp"));
            case "host": return inp("IP adresi", txt("192.168.4.1", "192.168.1.50"), "UDP için dinlenecek arayüz (0.0.0.0)");
            case "net_port": return inp("Port", num(3333, 1, 65535, 1));
            case "device_name": return inp("NI cihaz adı", txt("Dev1"));
            case "channel_name": return inp("Kanal", txt("ai0"));
            case "sample_rate_hz": return inp("Örnekleme (Hz)", num(1000, 1, 1e6));
            case "voltage_range": return inp("Gerilim aralığı (± V)", num(10, 0.1, 10));
            case "terminal_config": return inp("Bağlantı", sel_(["Differential", "RSE"], "Differential"));
        }
        return "";
    }

    function cardsHtml() {
        const byG = {};
        DEVICES.forEach((d) => { const k = KINDS[d.id] || { grp: "Diğer", icon: "i-cpu" }; (byG[k.grp] = byG[k.grp] || []).push(d); });
        return [...GROUP_ORDER, ...Object.keys(byG).filter((g) => !GROUP_ORDER.includes(g))].filter((g) => byG[g]).map((g) => `
            <div class="src-group"><h3>${esc(T(g))}</h3><div class="src-cards">${byG[g].map((d) => `
                <button type="button" class="src-card${d.id === sel ? " on" : ""}${d.status === "connected" ? " live" : ""}${d.id === "virtual" ? " virt" : ""}" data-dev="${d.id}" aria-pressed="${d.id === sel}">
                    <svg class="ic"><use href="#${(KINDS[d.id] || {}).icon || "i-cpu"}"/></svg>
                    <span class="sc-t">${esc(T(d.title))}</span>
                    <span class="sc-s"><span class="led ${d.status === "connected" ? "ok pulse" : d.status === "error" ? "alarm" : ""}"></span>${esc(T(d.status === "connected" ? "Bağlı" : d.status === "error" ? "Hata" : "Bağlı değil"))}</span>
                </button>`).join("")}</div></div>`).join("");
    }

    function formHtml(d) {
        const k = KINDS[d.id] || { fields: ["port", "baud"] };
        if (d.id === "virtual") return `
            <div class="virt-box"><div><b>${esc(T("Sanal sensör düzeneği"))}</b><p>${esc(T("Gerçek cihaz yokken yazılımı denemek için motor-pompa düzeneği: ivmeölçer XYZ, jiroskop, termokupl, basınç, debi, yük hücresi, gerinim, şebeke V/I, mikrofon, enkoder, batarya, Hall ve piezo. Veriler SANAL olarak etiketlenir, yalnız bu düğmeyle başlar."))}</p></div>
            <button class="btn ${d.status === "connected" ? "danger" : "primary"}" type="button" id="src-virt">${esc(T(d.status === "connected" ? "Sanal sensörü durdur" : "Sanal sensörü başlat"))}</button></div>`;
        return `
            <form id="src-form" class="src-form" novalidate>
                <div class="panel-h"><h2>${esc(T(d.title))}</h2><span class="sub">${esc(T(d.description || ""))}</span></div>
                <div class="fmt-hint"><span class="k">${esc(T("Beklenen veri biçimi"))}</span><code>${esc(k.fmt || "")}</code></div>
                <div class="fields">${k.fields.map((f) => fieldHtml(f, k)).join("")}</div>
                <div class="actions-row">
                    <button class="btn primary" type="submit"><svg class="ic"><use href="#i-link"/></svg>${esc(T(d.status === "connected" ? "Yeniden bağlan" : "Bağlan"))}</button>
                    ${d.status === "connected" ? `<button class="btn danger" type="button" id="src-disc">${esc(T("Bağlantıyı kes"))}</button>` : ""}
                    <span class="src-msg" id="src-msg" aria-live="polite">${esc(d.message ? T(d.message) : "")}</span>
                </div>
            </form>`;
    }

    function connectedHtml() {
        const live = DEVICES.filter((d) => d.status === "connected");
        if (!live.length) return `<div class="src-empty"><span class="led"></span>${esc(T("Bağlı veri kaynağı yok. Bir cihaz seçip bağlanın veya test için sanal sensörü başlatın."))}</div>`;
        return `<table class="data-table"><thead><tr><th>${esc(T("Kaynak"))}</th><th>${esc(T("Bağlantı"))}</th><th>${esc(T("Kanallar"))}</th><th class="n">${esc(T("Örnek"))}</th><th class="n">${esc(T("Geçerli satır"))}</th><th class="n">${esc(T("Hatalı satır"))}</th><th></th></tr></thead><tbody>${live.map((d) => `
            <tr><td><span class="led ok pulse"></span> ${esc(T(d.title))}${d.id === "virtual" ? ` <span class="chip warn">${esc(T("SANAL"))}</span>` : ""}</td>
            <td class="mono">${esc((d.config && (d.config.port || "")) + (d.config && d.config.baud_rate ? " @ " + d.config.baud_rate : ""))}</td>
            <td class="mono">${esc((d.channels || []).join(", "))}</td><td class="n">${d.samples_total ?? "—"}</td><td class="n">${d.good_lines ?? "—"}</td><td class="n">${d.bad_lines ?? "—"}</td>
            <td><button class="btn small" type="button" data-disc="${d.id}">${esc(T("Kes"))}</button></td></tr>`).join("")}</tbody></table>`;
    }

    async function load(rescan) {
        try {
            const [h, p] = await Promise.all([api("/api/lab/hardware"), rescan || !PORTS.length ? api("/api/lab/hardware/ports") : null]);
            DEVICES = h.devices; if (p) PORTS = p.ports;
        } catch (e) { return; }
        updateToolbar();
    }

    function render() {
        const host = $("#src-body"); if (!host) return;
        if (!sel) sel = (DEVICES.find((d) => d.status === "connected" && d.id !== "virtual") || DEVICES.find((d) => d.id === "esp32") || DEVICES[0] || {}).id;
        const d = DEVICES.find((x) => x.id === sel);
        host.innerHTML = `<div class="src-layout"><div class="src-left">${cardsHtml()}</div><div class="panel src-right">${d ? formHtml(d) : ""}</div></div>
            <section class="panel"><div class="panel-h"><h2>${esc(T("Bağlı kaynaklar"))}</h2><span class="sub">${esc(T("1 s'de bir yenilenir"))}</span></div><div id="src-live">${connectedHtml()}</div></section>`;
        host.querySelectorAll("[data-dev]").forEach((b) => b.addEventListener("click", () => { sel = b.dataset.dev; render(); }));
        const scan = $("#src-scan"); if (scan) scan.addEventListener("click", async () => { scan.disabled = true; await load(true); render(); GOK.toast(T("Port taraması tamamlandı") + `: ${PORTS.length}`); });
        const f = $("#src-form"); if (f) f.addEventListener("submit", (e) => { e.preventDefault(); connect(d); });
        const dc = $("#src-disc"); if (dc) dc.addEventListener("click", () => disconnect(d.id));
        const vb = $("#src-virt"); if (vb) vb.addEventListener("click", toggleVirtual);
        bindDisc(host);
    }
    function bindDisc(root) { root.querySelectorAll("[data-disc]").forEach((b) => b.addEventListener("click", () => disconnect(b.dataset.disc))); }

    function collect(d) {
        const cfg = {};
        (KINDS[d.id] || { fields: [] }).fields.forEach((f) => {
            const el = document.getElementById("src-" + f); if (!el) return;
            cfg[f === "baud" ? "baud_rate" : f] = el.type === "number" ? parseFloat(el.value) : el.value;
        });
        const man = $("#src-port-manual"); if (man && man.value.trim()) cfg.port = man.value.trim();
        if (d.id === "esp32" || d.id === "ads1115") cfg.baud_rate = parseInt(cfg.baud_rate, 10);
        return cfg;
    }
    async function connect(d) {
        const msg = $("#src-msg"); msg.className = "src-msg"; msg.textContent = T("Bağlanıyor…");
        try {
            const r = await api(`/api/lab/hardware/${d.id}/connect`, collect(d));
            msg.className = "src-msg " + (r.success ? "ok" : "err"); msg.textContent = T(r.message);
            if (r.success) GOK.toast(T(d.title) + " — " + T("bağlandı"));
            await load(); setTimeout(render, 0);
        } catch (e) { msg.className = "src-msg err"; msg.textContent = e.message; }
    }
    async function disconnect(id) { try { await api(`/api/lab/hardware/${id}/disconnect`, {}); } catch (e) { /* */ } await load(); render(); }
    async function toggleVirtual() {
        const v = DEVICES.find((d) => d.id === "virtual"), on = v && v.status === "connected";
        try {
            await api(`/api/lab/hardware/virtual/${on ? "disconnect" : "connect"}`, {});
            await api("/api/simulator/toggle", { enabled: !on, simulate_hall: true, simulate_piezo: true }).catch(() => null);  // eski canlı ölçüm ekranı
            if (!on) await api("/api/measurement/start", {}).catch(() => null);
            else await api("/api/measurement/stop", {}).catch(() => null);
            window.dispatchEvent(new CustomEvent("gok:acq", { detail: !on }));
            GOK.toast(T(on ? "Sanal sensör durduruldu" : "Sanal sensör başlatıldı")); } catch (e) { GOK.toast(e.message, true); }
        await load(); if (GOK.route() === "view-kaynak") render(); window.dispatchEvent(new Event("gok:sources"));
    }

    function updateToolbar() {
        const live = DEVICES.filter((d) => d.status === "connected"), real = live.filter((d) => d.id !== "virtual"), virt = live.some((d) => d.id === "virtual");
        const b = $("#btn-source"); if (b) {
            b.querySelector(".lbl").textContent = real.length ? real.map((d) => T(d.title).split(" (")[0]).join(", ") : virt ? T("Yalnız sanal sensör") : T("Kaynak bağlı değil");
            b.classList.toggle("warn", !real.length);
        }
        const vb = $("#btn-virtual"); if (vb) { vb.classList.toggle("on", virt); vb.setAttribute("aria-pressed", virt); vb.querySelector(".lbl").textContent = T(virt ? "Sanal sensör açık" : "Sanal sensör"); }
        const st = $("#sim-text"), led = $("#sim-led");
        if (st) { st.textContent = real.length ? T("Gerçek kaynak") : virt ? T("Sanal sensör") : T("Kaynak yok"); led.className = "led " + (real.length ? "ok" : virt ? "warn" : ""); }
    }

    window.addEventListener("gok:view", (e) => {
        clearInterval(pollT);
        if (e.detail.route === "kaynak") {
            load(true).then(render);
            pollT = setInterval(async () => { await load(); const l = $("#src-live"); if (l) { l.innerHTML = connectedHtml(); bindDisc(l); } }, 1000);
        }
    });
    window.addEventListener("gok:lang", () => { updateToolbar(); if (GOK.route() === "view-kaynak") render(); });
    document.addEventListener("DOMContentLoaded", () => {});
    const vb = $("#btn-virtual"); if (vb) vb.addEventListener("click", toggleVirtual);
    window.GOKSources = { toggleVirtual, reload: load };
    load().then(() => { if (GOK.route() === "view-kaynak") render(); });
    setInterval(() => { if (GOK.route() !== "view-kaynak") load(); }, 5000);
})();
