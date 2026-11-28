/**
 * GÖK SensorLab - anlık değer göstergeleri, durum şeridi ve kayıt sayacı.
 */
class DashboardManager {
    constructor() {
        this.sessionStartTime = null;
        this.sessionTimerInterval = null;
        this._lastKpi = 0;
        this.initClock();
    }

    static n(x, d) { return (x === null || x === undefined || !isFinite(x)) ? "—" : Number(x).toLocaleString("tr-TR", { minimumFractionDigits: d, maximumFractionDigits: d, useGrouping: false }).replace("-", "−"); }
    static set(id, text) { const el = document.getElementById(id); if (el) el.textContent = text; }

    initClock() {
        const clockEl = document.getElementById("header-clock");
        const update = () => { if (clockEl) clockEl.textContent = new Date().toLocaleTimeString("tr-TR"); };
        update();
        setInterval(update, 1000);
    }

    /** Sanal / gerçek veri işareti (üst şerit + sayfa başlığı). */
    setSimulated(sim) {
        const led = document.getElementById("sim-led"), txt = document.getElementById("sim-text"), chip = document.getElementById("hall-source-badge");
        void led; void txt; // üst şerit kaynak durumu sources.js tarafından yönetilir
        if (chip) { chip.textContent = sim ? "Sanal veri" : "Gerçek donanım"; chip.className = "chip plain " + (sim ? "warn" : "ok"); }
    }

    updateHallTelemetry(s) {
        if (!s) return;
        const now = performance.now(); if (now - this._lastKpi < 90) return; // göstergeleri ~10 Hz yenile (okunabilirlik)
        this._lastKpi = now;
        const n = DashboardManager.n, set = DashboardManager.set;
        set("kpi-hall-gauss", n(s.calibrated_b_gauss, 2));
        set("kpi-hall-mt", n(s.calibrated_b_mt, 3));
        set("kpi-hall-raw", n(s.raw_voltage_mv, 1));
        set("kpi-hall-tare", n(s.zero_offset_mv, 1));
        set("kpi-hall-sps", s.sps ? n(s.sps, 0) + " SPS" : "—");
        set("kpi-hall-minmax", "[" + n(s.min_b_gauss, 1) + " ; " + n(s.max_b_gauss, 1) + "] G");
        this.setSimulated(!!s.is_simulated);
    }

    updatePiezoTelemetry(s) {
        if (!s) return;
        const n = DashboardManager.n, set = DashboardManager.set;
        set("kpi-piezo-v", n(s.raw_voltage_v, 4));
        set("kpi-piezo-vpp", n(s.v_pp, 3));
        set("kpi-piezo-vrms", n(s.v_rms, 3));
        set("kpi-piezo-freq", s.dominant_frequency_hz ? n(s.dominant_frequency_hz, 1) + " Hz" : "—");
        set("kpi-piezo-sps", s.sps ? n(s.sps, 0) + " SPS" : "—");
        set("piezo-source-badge", s.is_simulated ? "Sanal" : "NI USB-6009");
    }

    setRecordingState(isRecording, sessionId = null) {
        const btn = document.getElementById("btn-record"), led = document.getElementById("header-record-led"), txt = document.getElementById("header-record-text");
        const lbl = btn && btn.querySelector(".lbl");
        if (isRecording) {
            if (btn) { btn.classList.add("on"); btn.title = "Kaydı durdur"; }
            if (lbl) lbl.textContent = "Kaydı durdur";
            if (led) led.className = "led alarm pulse";
            if (txt) txt.textContent = "Kayıtta: " + (sessionId || "oturum");
            this.startSessionTimer();
        } else {
            if (btn) { btn.classList.remove("on"); btn.title = "CSV kaydı başlat"; }
            if (lbl) lbl.textContent = "Kayıt";
            if (led) led.className = "led";
            if (txt) txt.textContent = "Kayıt yok";
            this.stopSessionTimer();
        }
    }

    setAcquisition(running) {
        const led = document.getElementById("acq-led"), txt = document.getElementById("acq-text");
        const start = document.getElementById("btn-start-stream"), stop = document.getElementById("btn-stop-stream");
        if (led) led.className = "led " + (running ? "ok pulse" : "warn");
        if (txt) txt.textContent = running ? "Edinim çalışıyor" : "Durduruldu";
        if (start) start.classList.toggle("primary", !running);
        if (start) start.classList.toggle("on", running);
        if (stop) stop.classList.toggle("on", !running);
    }

    startSessionTimer() {
        this.sessionStartTime = Date.now();
        const el = document.getElementById("session-duration");
        if (this.sessionTimerInterval) clearInterval(this.sessionTimerInterval);
        this.sessionTimerInterval = setInterval(() => {
            const d = Math.floor((Date.now() - this.sessionStartTime) / 1000);
            if (el) el.textContent = String(Math.floor(d / 60)).padStart(2, "0") + ":" + String(d % 60).padStart(2, "0");
        }, 1000);
    }

    stopSessionTimer() {
        if (this.sessionTimerInterval) { clearInterval(this.sessionTimerInterval); this.sessionTimerInterval = null; }
    }
}
