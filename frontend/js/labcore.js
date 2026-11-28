/**
 * GÖK SENSORLAB - Laboratuvar arayüzü saf mantık (DOM'suz; node --test ile test edilir).
 */
(function (root, factory) {
    if (typeof module === "object" && module.exports) module.exports = factory();
    else root.LabCore = factory();
})(typeof self !== "undefined" ? self : this, function () {
    "use strict";

    /** "Güzel" eksen aralıkları: 1-2-5 dizisi. */
    function niceTicks(min, max, target) {
        target = target || 5;
        if (!isFinite(min) || !isFinite(max)) return [0, 1];
        if (min === max) { const d = Math.abs(min) || 1; min -= d / 2; max += d / 2; }
        const span = max - min;
        const raw = span / Math.max(target, 1);
        const mag = Math.pow(10, Math.floor(Math.log10(raw)));
        const norm = raw / mag;
        const step = (norm < 1.5 ? 1 : norm < 3.5 ? 2 : norm < 7.5 ? 5 : 10) * mag;
        const start = Math.ceil(min / step - 1e-9) * step;
        const out = [];
        for (let v = start; v <= max + step * 1e-9; v += step) out.push(Math.abs(v) < step * 1e-9 ? 0 : +v.toPrecision(12));
        return out;
    }

    /** Okunabilir sayı biçimi (4 anlamlı hane, çok büyük/küçük için bilimsel). */
    function fmt(x, digits) {
        digits = digits || 4;
        if (x === null || x === undefined || !isFinite(x)) return "—";
        if (x === 0) return "0";
        const a = Math.abs(x);
        if (a >= 1e5 || a < 1e-3) return x.toExponential(digits - 1);
        return String(+x.toPrecision(digits));
    }

    /** [min,max] aralığı ve kenar boşluğu; sabit sinyalde sıfır genişlik olmaz. */
    function autoRange(arrays, padFrac) {
        padFrac = padFrac === undefined ? 0.08 : padFrac;
        let lo = Infinity, hi = -Infinity;
        for (const a of arrays) for (let i = 0; i < a.length; i++) {
            const v = a[i];
            if (v === null || !isFinite(v)) continue;
            if (v < lo) lo = v; if (v > hi) hi = v;
        }
        if (!isFinite(lo)) return [-1, 1];
        if (lo === hi) { const d = Math.abs(lo) * 0.05 || 0.5; return [lo - d, hi + d]; }
        const pad = (hi - lo) * padFrac;
        return [lo - pad, hi + pad];
    }

    /** Algısal olarak düzgün renk haritaları (matplotlib inferno / viridis, eşit aralıklı 10-11 durak). */
    const hex = (h) => [parseInt(h.slice(1, 3), 16), parseInt(h.slice(3, 5), 16), parseInt(h.slice(5, 7), 16)];
    const MAPS = {
        inferno: "#000004 #160b39 #420a68 #6a176e #932667 #bc3754 #dd513a #f37819 #fca50a #f6d746 #fcffa4".split(" ").map(hex),
        viridis: "#440154 #482878 #3e4989 #31688e #26828e #1f9e89 #35b779 #6ece58 #b5de2b #fde725".split(" ").map(hex),
    };
    /** t∈[0,1] -> [r,g,b]; name: "inferno" (varsayılan) veya "viridis". */
    function colormap(t, name) {
        const m = MAPS[name] || MAPS.inferno;
        t = Math.min(1, Math.max(0, isFinite(t) ? t : 0));
        const pos = t * (m.length - 1), i = Math.min(m.length - 2, Math.floor(pos)), u = pos - i;
        return m[i].map((c, k) => Math.round(c + (m[i + 1][k] - c) * u));
    }

    /** Türkçe sayı gösterimi: ondalık virgül, gerçek eksi işareti. */
    function fmtTr(x, digits) { return fmt(x, digits).replace(".", ",").replace(/^-/, "−"); }

    /** dB matrisini [dbMax-range, dbMax] aralığında 0..1'e normalize eder. */
    function normalizeDb(db, dbMax, rangeDb) {
        return Math.min(1, Math.max(0, (db - (dbMax - rangeDb)) / rangeDb));
    }

    /** Polinom katsayılarından okunabilir denklem. */
    function polyString(coeffs, digits) {
        digits = digits || 5;
        return coeffs.map((c, k) => {
            const s = fmt(c, digits);
            return k === 0 ? s : k === 1 ? `${s}·x` : `${s}·x^${k}`;
        }).join(" + ").replace(/\+ -/g, "− ");
    }

    function validSensorId(id) { return /^[A-Za-z0-9_\-]{1,40}$/.test(id || ""); }

    /** Kesim frekansı girdilerinden filtre belirtimi üretir; hatalıysa {error}. */
    function buildFilterSpec(f, fs) {
        if (!f || f.type === "none") return { spec: { type: "none" } };
        const nyq = fs / 2;
        const c1 = parseFloat(f.cutoff1), c2 = parseFloat(f.cutoff2);
        const band = f.kind === "bandpass" || f.kind === "bandstop";
        if (!(c1 > 0)) return { error: "Kesim frekansı pozitif olmalı." };
        if (band) {
            if (!(c2 > c1)) return { error: "Üst kesim, alt kesimden büyük olmalı." };
            if (c2 >= nyq) return { error: `Üst kesim Nyquist (${fmt(nyq)} Hz) altında olmalı.` };
        } else if (c1 >= nyq) return { error: `Kesim Nyquist (${fmt(nyq)} Hz) altında olmalı.` };
        return { spec: { type: f.type, kind: f.kind, cutoff: band ? [c1, c2] : c1, order: +f.order || 4, numtaps: +f.numtaps || 101, family: f.family || "butter", zero_phase: f.zero_phase !== false } };
    }

    /** x değerini (veri uzayı) piksele eşler. */
    function scale(v, d0, d1, p0, p1) { return d1 === d0 ? (p0 + p1) / 2 : p0 + (v - d0) / (d1 - d0) * (p1 - p0); }

    /** Log10 ekseni için güvenli dönüşüm (<=0 değerler tabana kırpılır). */
    function log10Safe(v, floor) { return Math.log10(Math.max(v, floor || 1e-30)); }

    const TRIGGER_STATE_TR = { idle: "Devre dışı", armed: "Silahlı (bekliyor)", capturing: "Yakalanıyor", done: "Tamamlandı" };
    const DEVICE_STATUS_TR = { connected: "Bağlı", disconnected: "Bağlı değil", error: "Hata" };

    return { niceTicks, fmt, autoRange, colormap, fmtTr, normalizeDb, polyString, validSensorId, buildFilterSpec, scale, log10Safe, TRIGGER_STATE_TR, DEVICE_STATUS_TR };
});
