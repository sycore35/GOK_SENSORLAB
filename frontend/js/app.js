/**
 * GÖK SensorLab - istemci uygulaması: canlı akış (WebSocket), edinim çubuğu, kayıt, kalibrasyon (Helmholtz), tanılama.
 * Sayfa açılınca sanal donanım kendiliğinden başlar; gerçek kaynak bağlıysa dokunulmaz.
 */
document.addEventListener("DOMContentLoaded", () => {
    const toast = (m, err) => window.GOK.toast(m, err);
    const dashboard = new DashboardManager();
    const $ = (id) => document.getElementById(id);

    // ------------------------------------------------------------------ grafikler
    const hallChart = new ScopeChart("canvas-hall-scope", { title: "Manyetik alan", yUnit: "G", yLabel: "B (G)", colorIndex: 0, timeWindowSec: 5, yMin: -5, yMax: 5 });
    const piezoChart = new ScopeChart("canvas-piezo-scope", { title: "Piezo gerilimi", yUnit: "V", yLabel: "U (V)", colorIndex: 1, timeWindowSec: 5, yMin: -1, yMax: 1 });
    const spectrumChart = new SpectrumBarChart("canvas-spectrum");
    (function loop() { hallChart.render(); piezoChart.render(); requestAnimationFrame(loop); })();

    const wsClient = new WebSocketClient(null, (data) => {
        if (data.type !== "telemetry_batch") return;
        if (data.hall_samples && data.hall_samples.length) {
            hallChart.pushBatch(data.hall_samples, "calibrated_b_gauss");
            dashboard.updateHallTelemetry(data.hall_samples[data.hall_samples.length - 1]);
        }
        if (data.piezo_samples && data.piezo_samples.length) {
            piezoChart.pushBatch(data.piezo_samples, "raw_voltage_v");
            dashboard.updatePiezoTelemetry(data.piezo_samples[data.piezo_samples.length - 1]);
        }
        if (data.spectrum && data.spectrum.magnitudes && data.spectrum.magnitudes.length) spectrumChart.updateData(data.spectrum.frequencies, data.spectrum.magnitudes);
    });
    wsClient.connect();

    // ------------------------------------------------------------------ yardımcılar
    async function post(url, body) {
        const init = { method: "POST" };
        if (body !== undefined) { init.headers = { "Content-Type": "application/json" }; init.body = JSON.stringify(body); }
        const res = await fetch(url, init);
        let data = {}; try { data = await res.json(); } catch (e) { /* JSON değil */ }
        if (!res.ok && !data.detail) data.detail = "İstek başarısız (" + res.status + ")";
        return data;
    }
    let isStreaming = false, isRecording = false, isSimulating = false;
    function setStreaming(on) { isStreaming = on; dashboard.setAcquisition(on); }
    window.addEventListener("gok:acq", (e) => setStreaming(!!e.detail));

    // ------------------------------------------------------------------ otomatik başlangıç (sanal donanım)
    async function autoStart() {
        try {
            const s = await (await fetch("/api/system/status")).json();
            const real = (s.hall_source && s.hall_source.connected) || (s.piezo_source && s.piezo_source.connected);
            isSimulating = !!(s.simulator && s.simulator.connected);
            // Sanal kaynak ASLA otomatik açılmaz; yalnız gerçek kaynak bağlıysa akış başlar.
            if ((real || isSimulating) && !s.active_streaming) await post("/api/measurement/start");
            setStreaming(!!(real || isSimulating || s.active_streaming)); syncSimButton();
            dashboard.setSimulated(!real);
            if (s.is_recording) { isRecording = true; dashboard.setRecordingState(true, s.current_session_id); }
        } catch (e) { dashboard.setAcquisition(false); toast("Sunucuya ulaşılamadı.", true); }
    }
    autoStart();

    // ------------------------------------------------------------------ edinim çubuğu
    $("btn-start-stream").addEventListener("click", async () => {
        try {
            const d = await post("/api/measurement/start");
            if (d.success) { setStreaming(true); if (window.GokLab) GokLab.setPaused(false); toast("Ölçüm başlatıldı."); } else toast(d.detail || "Ölçüm başlatılamadı.", true);
        } catch (e) { toast("Ölçüm başlatılamadı: " + e, true); }
    });
    $("btn-stop-stream").addEventListener("click", async () => {
        try {
            const d = await post("/api/measurement/stop");
            if (d.success) { setStreaming(false); if (window.GokLab) GokLab.setPaused(true); toast("Ölçüm durduruldu."); } else toast(d.detail || "Ölçüm durdurulamadı.", true);
        } catch (e) { toast("Ölçüm durdurulamadı: " + e, true); }
    });
    $("btn-record").addEventListener("click", async () => {
        if (!isRecording) { openModal("modal-record"); return; }
        try {
            const d = await post("/api/recording/stop");
            if (d.success) { isRecording = false; dashboard.setRecordingState(false); toast(`Kayıt tamamlandı: ${d.duration_seconds} s, Hall ${d.hall_samples} / piezo ${d.piezo_samples} örnek.`); refreshSessionRecords(); }
            else toast(d.detail || "Kayıt durdurulamadı.", true);
        } catch (e) { toast("Kayıt durdurulamadı: " + e, true); }
    });
    $("btn-trigger-arm").addEventListener("click", () => { if (window.GokLab) GokLab.arm(); });
    $("btn-zero-tare").addEventListener("click", async () => {
        try {
            const d = await post("/api/hall/zero");
            if (d.success) { DashboardManager.set("kpi-hall-tare", DashboardManager.n(d.zero_offset_mv, 1)); toast("Hall sıfırlandı: " + DashboardManager.n(d.zero_offset_mv, 1) + " mV"); }
            else toast(d.detail || "Sıfırlanamadı.", true);
        } catch (e) { toast("Sıfırlama hatası: " + e, true); }
    });
    $("btn-trigger-shock").addEventListener("click", async () => { await post("/api/simulator/trigger", { event_type: "mechanical_shock", amplitude: 4.5 }); toast("Mekanik darbe üretildi (4,5 V)."); });
    $("btn-trigger-magnet").addEventListener("click", async () => { await post("/api/simulator/trigger", { event_type: "magnetic_pulse", amplitude: 25.0 }); toast("Mıknatıs darbesi üretildi (25 G)."); });

    // eski simülatör anahtarı (Donanım ekranında)
    function syncSimButton() { const b = $("btn-sim-toggle"); if (b) b.textContent = isSimulating ? "Eski simülatörü kapat" : "Eski simülatörü aç"; const n = $("sim-state-note"); if (n) n.textContent = isSimulating ? "Hall ve piezo akışı sanal." : "Simülatör kapalı; gerçek kaynak bekleniyor."; }
    $("btn-sim-toggle").addEventListener("click", async () => {
        const want = !isSimulating;
        try {
            const d = await post("/api/simulator/toggle", { enabled: want, simulate_hall: true, simulate_piezo: true });
            if (d.success) { isSimulating = want; syncSimButton(); toast(want ? "Simülatör açıldı." : "Simülatör kapatıldı."); if (want && !isStreaming) $("btn-start-stream").click(); }
        } catch (e) { toast("Simülatör değiştirilemedi: " + e, true); }
    });

    // grafik denetimleri
    document.querySelectorAll("[data-chart-action]").forEach((btn) => {
        btn.addEventListener("click", () => {
            const a = btn.dataset.chartAction, chart = btn.dataset.targetChart === "hall" ? hallChart : piezoChart;
            if (a === "pause") { const p = !chart.isPaused; chart.setPaused(p); btn.classList.toggle("on", p); btn.setAttribute("aria-pressed", p); }
            else if (a === "clear") chart.clear();
            else if (a === "window") { chart.setTimeWindow(parseFloat(btn.dataset.sec || 5)); btn.parentElement.querySelectorAll("button").forEach((b) => b.classList.toggle("on", b === btn)); }
        });
    });

    // ------------------------------------------------------------------ kipler
    window.openModal = (id) => { const m = $(id); if (m) { m.classList.add("active"); const f = m.querySelector("input,select,textarea,button"); if (f) f.focus(); if (id === "modal-connect-esp32") refreshHardwareDiagnostics(); } };
    window.closeModal = (id) => { const m = $(id); if (m) m.classList.remove("active"); };
    document.querySelectorAll(".modal-close").forEach((b) => b.addEventListener("click", () => { const m = b.closest(".modal-overlay"); if (m) m.classList.remove("active"); }));
    document.querySelectorAll(".modal-overlay").forEach((m) => m.addEventListener("mousedown", (e) => { if (e.target === m) m.classList.remove("active"); }));

    $("form-start-recording").addEventListener("submit", async (e) => {
        e.preventDefault();
        try {
            const d = await post("/api/recording/start", { session_name: $("rec-session-name").value, notes: $("rec-session-notes").value });
            if (d.success) { isRecording = true; dashboard.setRecordingState(true, d.session_id); closeModal("modal-record"); toast("Kayıt başladı: " + d.session_id); }
            else toast(d.detail || d.error || "Kayıt başlatılamadı.", true);
        } catch (err) { toast("Kayıt başlatılamadı: " + err, true); }
    });
    $("form-connect-esp32").addEventListener("submit", async (e) => {
        e.preventDefault();
        try {
            const d = await post("/api/hall/connect", { port: $("esp32-port-select").value, baud_rate: parseInt($("esp32-baud-select").value, 10) });
            if (d.success) { toast(d.message); closeModal("modal-connect-esp32"); refreshHardwareDiagnostics(); } else toast(d.detail || "Bağlantı kurulamadı.", true);
        } catch (err) { toast("ESP32 bağlantı isteği başarısız: " + err, true); }
    });
    $("form-connect-ni").addEventListener("submit", async (e) => {
        e.preventDefault();
        try {
            const d = await post("/api/piezo/connect", { device_name: $("ni-device-input").value, channel_name: $("ni-channel-input").value, terminal_config: $("ni-terminal-select").value, voltage_range: parseFloat($("ni-range-select").value), sample_rate_hz: parseInt($("ni-rate-select").value, 10) });
            if (d.success) { toast(d.message); closeModal("modal-connect-ni"); refreshHardwareDiagnostics(); } else toast(d.detail || "NI DAQ bağlantı hatası.", true);
        } catch (err) { toast("NI DAQ isteği başarısız: " + err, true); }
    });

    // ------------------------------------------------------------------ Helmholtz kalibrasyonu
    $("form-add-calib-point").addEventListener("submit", async (e) => {
        e.preventDefault();
        try {
            const d = await post("/api/calibration/helmholtz/add-point", { current_a: parseFloat($("calib-current").value), measured_v_mv: parseFloat($("calib-voltage").value), label: $("calib-label").value });
            if (d.success) addCalibRowToTable(d.point); else toast(d.detail || "Nokta eklenemedi.", true);
        } catch (err) { toast("Kalibrasyon noktası eklenemedi: " + err, true); }
    });
    $("btn-calc-fit").addEventListener("click", async () => {
        try {
            const d = await post("/api/calibration/helmholtz/fit");
            if (d.success) {
                const n = DashboardManager.n;
                DashboardManager.set("fit-sens-mt", n(d.sensitivity_mv_per_mt, 3) + " mV/mT");
                DashboardManager.set("fit-sens-g", n(d.sensitivity_mv_per_gauss, 4) + " mV/G");
                DashboardManager.set("fit-vzero", n(d.v_zero_mv, 2) + " mV");
                DashboardManager.set("fit-r2", n(d.r_squared, 6));
                toast("Doğrusal uyum tamamlandı. R² = " + n(d.r_squared, 6));
            } else toast(d.detail || d.error || "Uyum hesaplanamadı.", true);
        } catch (e) { toast("Uyum hesaplanamadı: " + e, true); }
    });
    function addCalibRowToTable(pt) {
        const tb = $("calib-table-body"); if (!tb) return;
        const e = tb.querySelector(".empty-row"); if (e) e.remove();
        const n = DashboardManager.n, esc = (s) => String(s).replace(/</g, "&lt;");
        const tr = document.createElement("tr");
        tr.innerHTML = `<td>${esc(pt.label || "—")}</td><td class="n">${n(pt.current_a, 2)}</td><td class="n">${n(pt.ref_b_mt, 3)}</td><td class="n">${n(pt.ref_b_gauss, 2)}</td><td class="n">${n(pt.measured_v_mv, 1)}</td>`;
        tb.appendChild(tr);
    }

    // ------------------------------------------------------------------ tanılama
    async function refreshHardwareDiagnostics() {
        try {
            const pData = await (await fetch("/api/hardware/ports")).json();
            const sel = $("esp32-port-select"), tbl = $("table-serial-ports"), esc = (s) => String(s == null ? "" : s).replace(/</g, "&lt;");
            if (sel) sel.innerHTML = pData.ports.length ? pData.ports.map((p) => `<option value="${esc(p.device)}">${esc(p.device)} (${esc(p.description)})</option>`).join("") : "<option value=''>Seri port bulunamadı</option>";
            if (tbl) tbl.innerHTML = pData.ports.length ? pData.ports.map((p) => `<tr><td class="mono">${esc(p.device)}</td><td>${esc(p.description)}</td><td class="mono">${esc(p.hwid)}</td></tr>`).join("") : "<tr><td colspan='3' class='empty-row'>Sistemde seri port bulunamadı.</td></tr>";
            const ni = await (await fetch("/api/hardware/ni-daq")).json();
            const banner = $("ni-driver-banner");
            DashboardManager.set("ni-diagnostics-text", ni.message || "");
            if (banner) { banner.className = "note" + (ni.installed ? "" : " warn"); banner.textContent = ni.installed ? `NI-DAQmx sürücüsü hazır (sürüm ${ni.driver_version}).` : ni.message; }
        } catch (e) { console.error("Tanılama yenilenemedi", e); }
    }
    async function refreshSessionRecords() {
        try {
            const data = await (await fetch("/api/recording/sessions")).json(), tb = $("table-sessions-body"); if (!tb) return;
            tb.innerHTML = data.sessions.length ? data.sessions.map((s) => `<tr><td class="mono">${String(s.session_id).replace(/</g, "&lt;")}</td><td>${s.start_time_iso || "—"}</td><td class="n">${s.duration_seconds || "—"} s</td><td class="n">${s.hall_samples_count || 0}</td><td class="n">${s.piezo_samples_count || 0}</td></tr>`).join("") : "<tr><td colspan='5' class='empty-row'>Kayıtlı oturum yok.</td></tr>";
        } catch (e) { console.error("Oturumlar yenilenemedi", e); }
    }
    async function refreshSystemLogs() {
        try { const d = await (await fetch("/api/logs?lines=100")).json(), box = $("system-log-terminal"); if (box && d.logs) { box.textContent = d.logs.join("") || "Günlük boş."; box.scrollTop = box.scrollHeight; } }
        catch (e) { console.error("Günlük yenilenemedi", e); }
    }
    function onView(id) {
        if (id === "view-lab-hw") refreshHardwareDiagnostics();
        if (id === "view-lab-sessions") refreshSessionRecords();
        if (id === "view-logs") refreshSystemLogs();
        if (id === "view-canli") setTimeout(() => { [hallChart, piezoChart, spectrumChart].forEach((c) => c.handleResize()); }, 30);
    }
    window.addEventListener("gok:view", (e) => onView(e.detail.id));
    onView(window.GOK.route());
    refreshSessionRecords();

    // ayarlar
    $("setting-supply-mode").addEventListener("change", async (e) => {
        try { const r = await fetch("/api/hall/supply-mode?supply_voltage=" + encodeURIComponent(e.target.value), { method: "POST" }); const d = await r.json();
            DashboardManager.set("setting-msg", r.ok ? "Besleme modu uygulandı: " + e.target.value + " V" : (d.detail || "Uygulanamadı.")); $("setting-msg").className = "msg " + (r.ok ? "ok" : "err"); } catch (er) { DashboardManager.set("setting-msg", "Sunucuya ulaşılamadı."); }
    });

    // durum yoklaması (2 s)
    setInterval(async () => {
        try {
            const s = await (await fetch("/api/system/status")).json();
            if (s.is_recording !== isRecording) { isRecording = s.is_recording; dashboard.setRecordingState(isRecording, s.current_session_id); }
            if (s.active_streaming !== isStreaming) setStreaming(!!s.active_streaming);
            if (s.simulator && s.simulator.connected !== isSimulating) { isSimulating = !!s.simulator.connected; syncSimButton(); }
            const hs = s.hall_source;
            if (hs) {
                const set = DashboardManager.set;
                set("diag-esp-port", hs.port || (hs.connected ? "Bağlı" : "Bağlı değil"));
                set("diag-esp-baud", hs.baud_rate ? hs.baud_rate + " baud" : "—");
                set("diag-esp-bytes", (hs.total_bytes || 0) + " B");
                set("diag-esp-packets", hs.total_packets || 0);
                set("diag-esp-corrupt", hs.corrupted_packets || 0);
                set("diag-esp-sps", (hs.instantaneous_sps || 0) + " SPS");
                if (hs.last_raw_line) set("diag-esp-rawline", hs.last_raw_line);
            }
        } catch (e) { /* sessiz */ }
    }, 2000);
});
