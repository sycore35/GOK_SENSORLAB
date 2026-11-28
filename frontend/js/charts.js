/**
 * GÖK SensorLab - cihaz ekranı tarzı canvas grafikleri.
 * Instr: ortak çizim yardımcıları (ızgara, eksen, imleç kutusu). ScopeChart / SpectrumBarChart: WebSocket akışı.
 * Ölçüm ekranı temadan bağımsız koyudur (--plot-* değişkenleri).
 */
window.Instr = (function () {
    "use strict";
    const L = () => window.LabCore;
    let cache = null;
    const css = (v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
    function t() {
        if (!cache) cache = { bg: css("--plot-bg"), grid: css("--plot-grid"), major: css("--plot-grid-major"), axis: css("--plot-axis"), zero: css("--plot-zero"), text: css("--plot-text"),
            mono: css("--font-mono") || "monospace", ch: [1, 2, 3, 4, 5, 6].map((i) => css("--ch" + i)), warn: css("--warn") };
        return cache;
    }
    function refresh() { cache = null; }
    window.addEventListener("gok:theme", refresh);
    if (document.fonts && document.fonts.ready) document.fonts.ready.then(() => { refresh(); window.dispatchEvent(new Event("gok:redraw")); });

    /** Canvas'ı CSS boyutuna ve cihaz piksel oranına ayarlar; {ctx, w, h} döner. */
    function setup(canvas, w, h) {
        const dpr = window.devicePixelRatio || 1;
        if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) { canvas.width = Math.round(w * dpr); canvas.height = Math.round(h * dpr); }
        const ctx = canvas.getContext("2d");
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        ctx.fillStyle = t().bg; ctx.fillRect(0, 0, w, h);
        ctx.font = "11px " + t().mono;
        return { ctx, w, h };
    }

    /**
     * Izgara + eksen çerçevesi. box: {x,y,w,h} çizim alanı. xr/yr: veri aralıkları.
     * o: xticks, yticks, xfmt, yfmt, noXLabels, xlabel, ylabel, cw, ch (tuval boyutu: eksen başlıkları için)
     */
    function frame(ctx, box, xr, yr, o) {
        o = o || {};
        const th = t(), lc = L();
        const xt = o.xticks || lc.niceTicks(xr[0], xr[1], Math.max(3, Math.floor(box.w / 96)));
        const yt = o.yticks || lc.niceTicks(yr[0], yr[1], Math.max(2, Math.floor(box.h / 40)));
        const px = (v) => lc.scale(v, xr[0], xr[1], box.x, box.x + box.w), py = (v) => lc.scale(v, yr[0], yr[1], box.y + box.h, box.y);
        ctx.save();
        ctx.lineWidth = 1; ctx.font = "11px " + th.mono;
        ctx.strokeStyle = th.grid;
        ctx.beginPath();
        xt.forEach((v) => { const x = Math.round(px(v)) + .5; if (x < box.x || x > box.x + box.w) return; ctx.moveTo(x, box.y); ctx.lineTo(x, box.y + box.h); });
        yt.forEach((v) => { const y = Math.round(py(v)) + .5; if (y < box.y || y > box.y + box.h) return; ctx.moveTo(box.x, y); ctx.lineTo(box.x + box.w, y); });
        ctx.stroke();
        // sıfır çizgisi
        if (yr[0] < 0 && yr[1] > 0) { const y = Math.round(py(0)) + .5; ctx.strokeStyle = th.zero; ctx.beginPath(); ctx.moveTo(box.x, y); ctx.lineTo(box.x + box.w, y); ctx.stroke(); }
        if (xr[0] < 0 && xr[1] > 0 && o.zeroX) { const x = Math.round(px(0)) + .5; ctx.strokeStyle = th.zero; ctx.beginPath(); ctx.moveTo(x, box.y); ctx.lineTo(x, box.y + box.h); ctx.stroke(); }
        // çerçeve
        ctx.strokeStyle = th.major; ctx.strokeRect(box.x + .5, box.y + .5, box.w - 1, box.h - 1);
        // ara çentikler (her ana aralıkta 5 bölme) - alt ve sol kenarda
        if (o.minor !== false && xt.length > 1) {
            const dx = xt[1] - xt[0]; ctx.strokeStyle = th.major; ctx.beginPath();
            for (let v = xt[0] - dx; v <= xt[xt.length - 1] + dx * 1.001; v += dx / 5) { const x = Math.round(px(v)) + .5; if (x <= box.x || x >= box.x + box.w) continue; ctx.moveTo(x, box.y + box.h); ctx.lineTo(x, box.y + box.h - 3); }
            if (yt.length > 1) { const dy = yt[1] - yt[0]; for (let v = yt[0] - dy; v <= yt[yt.length - 1] + dy * 1.001; v += dy / 5) { const y = Math.round(py(v)) + .5; if (y <= box.y || y >= box.y + box.h) continue; ctx.moveTo(box.x, y); ctx.lineTo(box.x + 3, y); } }
            ctx.stroke();
        }
        ctx.fillStyle = th.axis;
        ctx.textAlign = "center"; ctx.textBaseline = "top";
        if (!o.noXLabels) xt.forEach((v) => { const x = px(v); if (x < box.x - 1 || x > box.x + box.w + 1) return; ctx.fillText(o.xfmt ? o.xfmt(v) : lc.fmtTr(v, 3), Math.min(Math.max(x, box.x + 10), box.x + box.w - 6), box.y + box.h + 5); });
        ctx.textAlign = "right"; ctx.textBaseline = "middle";
        yt.forEach((v) => { const y = py(v); if (y < box.y + 3 || y > box.y + box.h - 3) return; ctx.fillText(o.yfmt ? o.yfmt(v) : lc.fmtTr(v, 3), box.x - 6, y); });
        if (o.xlabel && o.ch) { ctx.textAlign = "center"; ctx.textBaseline = "bottom"; ctx.fillText(o.xlabel, box.x + box.w / 2, o.ch - 2); }
        if (o.ylabel) { ctx.save(); ctx.translate(11, box.y + box.h / 2); ctx.rotate(-Math.PI / 2); ctx.textAlign = "center"; ctx.textBaseline = "top"; ctx.fillText(o.ylabel, 0, 0); ctx.restore(); }
        ctx.restore();
        return { px, py };
    }

    /** Kırpılmış çizgi (null/NaN değerlerde kesilir). */
    function line(ctx, box, px, py, xs, ys, color, width, dash) {
        ctx.save(); ctx.beginPath(); ctx.rect(box.x, box.y, box.w, box.h); ctx.clip();
        ctx.strokeStyle = color; ctx.lineWidth = width || 1.5; ctx.lineJoin = "round"; ctx.setLineDash(dash || []); ctx.beginPath();
        let started = false;
        for (let i = 0; i < xs.length; i++) {
            if (ys[i] === null || ys[i] === undefined || !isFinite(ys[i])) { started = false; continue; }
            const x = px(xs[i]), y = py(ys[i]);
            if (!started) { ctx.moveTo(x, y); started = true; } else ctx.lineTo(x, y);
        }
        ctx.stroke(); ctx.restore();
    }

    /** İmleç kutusu: satırlar [{text, color}], başlık üstte. Kutu çizim alanına sığacak biçimde konumlanır. */
    function tip(ctx, box, x, y, title, rows) {
        const th = t(); ctx.save(); ctx.font = "11px " + th.mono;
        const lines = [{ text: title, color: th.axis }].concat(rows);
        const w = Math.max.apply(null, lines.map((l) => ctx.measureText(l.text).width)) + 20 + (rows.length ? 10 : 0), h = lines.length * 16 + 8;
        let tx = x + 12; if (tx + w > box.x + box.w) tx = x - 12 - w; if (tx < box.x) tx = box.x + 2;
        let ty = Math.min(Math.max(y - h / 2, box.y + 2), box.y + box.h - h - 2);
        ctx.fillStyle = "rgba(24,27,31,.94)"; ctx.fillRect(tx, ty, w, h); ctx.strokeStyle = th.major; ctx.strokeRect(tx + .5, ty + .5, w - 1, h - 1);
        ctx.textAlign = "left"; ctx.textBaseline = "middle";
        lines.forEach((l, i) => { const yy = ty + 4 + i * 16 + 8; let xx = tx + 8; if (i > 0) { ctx.fillStyle = l.color; ctx.fillRect(tx + 8, yy - 1.5, 6, 3); xx = tx + 20; } ctx.fillStyle = i === 0 ? th.axis : th.text; ctx.fillText(l.text, xx, yy); });
        ctx.restore();
    }

    /** Dikey imleç çizgisi. */
    function vcursor(ctx, box, x) { ctx.save(); ctx.strokeStyle = t().text; ctx.globalAlpha = .55; ctx.setLineDash([3, 3]); ctx.beginPath(); ctx.moveTo(Math.round(x) + .5, box.y); ctx.lineTo(Math.round(x) + .5, box.y + box.h); ctx.stroke(); ctx.restore(); }

    /** Fare/dokunma izlemesi: (x,y) tuval koordinatı ile redraw çağrılır; çıkışta null. */
    function hover(canvas, onMove) {
        if (canvas.__hoverBound) return; canvas.__hoverBound = true;
        const pos = (e) => { const r = canvas.getBoundingClientRect(); return { x: e.clientX - r.left, y: e.clientY - r.top }; };
        canvas.addEventListener("pointermove", (e) => onMove(pos(e)));
        canvas.addEventListener("pointerleave", () => onMove(null));
        canvas.addEventListener("pointerdown", (e) => onMove(pos(e)));
    }
    return { t, refresh, setup, frame, line, tip, vcursor, hover };
})();

/* =========================================================================
   ScopeChart: WebSocket akışı için zaman-alanı grafiği
   ========================================================================= */
class ScopeChart {
    constructor(canvasId, options = {}) {
        this.canvas = document.getElementById(canvasId);
        if (!this.canvas) return;
        this.title = options.title || "Sinyal";
        this.yUnit = options.yUnit || "V";
        this.yLabel = options.yLabel || this.yUnit;
        this.colorIndex = options.colorIndex || 0;
        this.timeWindowSec = options.timeWindowSec || 5.0;
        this.decimals = options.decimals === undefined ? 3 : options.decimals;
        this.autoScaleY = options.autoScaleY !== undefined ? options.autoScaleY : true;
        this.yMin = options.yMin !== undefined ? options.yMin : -1;
        this.yMax = options.yMax !== undefined ? options.yMax : 1;
        this.buffer = [];
        this.maxBufferLength = 24000;
        this.isPaused = false;
        this.hoverPos = null;
        this.dirty = true;
        this.resizeObserver = new ResizeObserver(() => this.handleResize());
        this.resizeObserver.observe(this.canvas.parentElement);
        Instr.hover(this.canvas, (p) => { this.hoverPos = p; this.dirty = true; this.render(); });
        window.addEventListener("gok:theme", () => { this.dirty = true; this.render(); });
        window.addEventListener("gok:redraw", () => { this.dirty = true; this.render(); });
        this.handleResize();
    }
    handleResize() {
        if (!this.canvas || !this.canvas.parentElement) return;
        const rect = this.canvas.parentElement.getBoundingClientRect();
        this.width = Math.max(rect.width, 50); this.height = Math.max(rect.height, 50);
        this.dirty = true; this.render();
    }
    pushBatch(samples, valueKey = "val") {
        if (this.isPaused) return;
        for (let i = 0; i < samples.length; i++) { const s = samples[i]; const v = s[valueKey] !== undefined ? s[valueKey] : s.v; this.buffer.push({ t: s.timestamp, v }); }
        if (this.buffer.length > this.maxBufferLength) this.buffer.splice(0, this.buffer.length - this.maxBufferLength);
        this.dirty = true;
    }
    clear() { this.buffer = []; this.dirty = true; this.render(); }
    setPaused(p) { this.isPaused = p; this.dirty = true; this.render(); }
    setTimeWindow(s) { this.timeWindowSec = Math.max(1, Math.min(60, s)); this.dirty = true; this.render(); }

    render() {
        if (!this.canvas || !this.width || !this.dirty) return;
        if (this.canvas.offsetParent === null) return; // gizli ekranda çizme
        this.dirty = false;
        const th = Instr.t(), lc = window.LabCore, color = th.ch[this.colorIndex];
        const c = Instr.setup(this.canvas, this.width, this.height), ctx = c.ctx;
        const box = { x: 58, y: 10, w: this.width - 58 - 12, h: this.height - 10 - 36 };
        const buf = this.buffer;
        const tEnd = buf.length ? buf[buf.length - 1].t : 0, tStart = tEnd - this.timeWindowSec;
        // görünür aralığın başlangıcı (ikili arama)
        let lo = 0, hi = buf.length; while (lo < hi) { const m = (lo + hi) >> 1; if (buf[m].t < tStart) lo = m + 1; else hi = m; }
        const vis = buf.length - lo;
        if (this.autoScaleY && vis > 1) {
            let mn = Infinity, mx = -Infinity;
            for (let i = lo; i < buf.length; i++) { const v = buf[i].v; if (v < mn) mn = v; if (v > mx) mx = v; }
            const span = Math.max(mx - mn, 1e-3), pad = span * 0.18, tmin = mn - pad, tmax = mx + pad;
            const k = this._init ? 0.18 : 1; this._init = true;
            this.yMin += (tmin - this.yMin) * k; this.yMax += (tmax - this.yMax) * k;
            if (tmin < this.yMin) this.yMin = tmin; if (tmax > this.yMax) this.yMax = tmax;
        }
        const xr = [-this.timeWindowSec, 0], yr = [this.yMin, this.yMax];
        const fr = Instr.frame(ctx, box, xr, yr, { xlabel: "Zaman (s)", ylabel: this.yLabel, cw: this.width, ch: this.height, xfmt: (v) => lc.fmtTr(v, 3), zeroX: false });
        if (!vis) {
            ctx.fillStyle = th.axis; ctx.font = "13px " + getComputedStyle(document.body).fontFamily; ctx.textAlign = "center"; ctx.textBaseline = "middle";
            ctx.fillText("Veri bekleniyor — ölçümü başlatın", box.x + box.w / 2, box.y + box.h / 2); return;
        }
        // piksel başına en küçük/en büyük (büyük veri kümelerinde hızlı çizim)
        ctx.save(); ctx.beginPath(); ctx.rect(box.x, box.y, box.w, box.h); ctx.clip();
        ctx.strokeStyle = color; ctx.lineWidth = 1.5; ctx.lineJoin = "round"; ctx.beginPath();
        const px = (tt) => fr.px(tt - tEnd), py = fr.py;
        if (vis > box.w * 2) {
            let col = -1, cmin = 0, cmax = 0, first = true;
            const flush = () => { if (col < 0) return; const x = box.x + col; if (first) { ctx.moveTo(x, py(cmin)); first = false; } else ctx.lineTo(x, py(cmin)); ctx.lineTo(x, py(cmax)); };
            for (let i = lo; i < buf.length; i++) { const x = Math.floor(px(buf[i].t) - box.x); if (x !== col) { flush(); col = x; cmin = cmax = buf[i].v; } else { if (buf[i].v < cmin) cmin = buf[i].v; if (buf[i].v > cmax) cmax = buf[i].v; } }
            flush();
        } else { for (let i = lo; i < buf.length; i++) { const x = px(buf[i].t), y = py(buf[i].v); if (i === lo) ctx.moveTo(x, y); else ctx.lineTo(x, y); } }
        ctx.stroke(); ctx.restore();
        // son değer: işaret + okuma
        const last = buf[buf.length - 1];
        ctx.fillStyle = color; ctx.beginPath(); ctx.arc(px(last.t), py(last.v), 3, 0, 6.2832); ctx.fill();
        ctx.font = "12px " + th.mono; ctx.textAlign = "right"; ctx.textBaseline = "top";
        ctx.fillStyle = color; ctx.fillText(lc.fmtTr(last.v, 4) + " " + this.yUnit, box.x + box.w - 8, box.y + 6);
        if (this.isPaused) { ctx.fillStyle = th.warn; ctx.textAlign = "left"; ctx.fillText("Duraklatıldı", box.x + 8, box.y + 6); }
        // imleç
        const hp = this.hoverPos;
        if (hp && hp.x >= box.x && hp.x <= box.x + box.w) {
            const tt = tEnd + (hp.x - box.x) / box.w * this.timeWindowSec - this.timeWindowSec;
            let a = lo, b = buf.length - 1; while (a < b) { const m = (a + b) >> 1; if (buf[m].t < tt) a = m + 1; else b = m; }
            const s = buf[a]; if (s) {
                Instr.vcursor(ctx, box, hp.x);
                ctx.fillStyle = color; ctx.beginPath(); ctx.arc(px(s.t), py(s.v), 4, 0, 6.2832); ctx.fill();
                Instr.tip(ctx, box, hp.x, hp.y, "t = " + lc.fmtTr(s.t - tEnd, 4) + " s", [{ text: lc.fmtTr(s.v, 5) + " " + this.yUnit, color }]);
            }
        }
        this.canvas.setAttribute("aria-label", this.title + ": son değer " + lc.fmtTr(last.v, 4) + " " + this.yUnit);
    }
}

/* =========================================================================
   SpectrumBarChart: piezo FFT (WebSocket'ten gelen 64 bin)
   ========================================================================= */
class SpectrumBarChart {
    constructor(canvasId) {
        this.canvas = document.getElementById(canvasId);
        if (!this.canvas) return;
        this.frequencies = []; this.magnitudes = []; this.hoverPos = null; this.dirty = true;
        this.resizeObserver = new ResizeObserver(() => this.handleResize());
        this.resizeObserver.observe(this.canvas.parentElement);
        Instr.hover(this.canvas, (p) => { this.hoverPos = p; this.dirty = true; this.render(); });
        window.addEventListener("gok:theme", () => { this.dirty = true; this.render(); });
        window.addEventListener("gok:redraw", () => { this.dirty = true; this.render(); });
        this.handleResize();
    }
    handleResize() {
        if (!this.canvas || !this.canvas.parentElement) return;
        const r = this.canvas.parentElement.getBoundingClientRect();
        this.width = Math.max(r.width, 50); this.height = Math.max(r.height, 50); this.dirty = true; this.render();
    }
    updateData(f, m) { this.frequencies = f || []; this.magnitudes = m || []; this.dirty = true; this.render(); }
    render() {
        if (!this.canvas || !this.width || !this.dirty) return;
        if (this.canvas.offsetParent === null) return;
        this.dirty = false;
        const th = Instr.t(), lc = window.LabCore, color = th.ch[1];
        const c = Instr.setup(this.canvas, this.width, this.height), ctx = c.ctx;
        const box = { x: 56, y: 10, w: this.width - 56 - 12, h: this.height - 10 - 36 };
        const F = this.frequencies, M = this.magnitudes;
        if (!M.length) { Instr.frame(ctx, box, [0, 500], [0, 1], { xlabel: "Frekans (Hz)", ylabel: "Genlik (göreli)", cw: this.width, ch: this.height });
            ctx.fillStyle = th.axis; ctx.font = "13px " + getComputedStyle(document.body).fontFamily; ctx.textAlign = "center"; ctx.textBaseline = "middle"; ctx.fillText("Spektrum bekleniyor", box.x + box.w / 2, box.y + box.h / 2); return; }
        const fmax = F[F.length - 1] || 1, mmax = Math.max.apply(null, M) || 1, top = mmax * 1.15;
        const fr = Instr.frame(ctx, box, [0, fmax], [0, top], { xlabel: "Frekans (Hz)", ylabel: "Genlik (göreli)", cw: this.width, ch: this.height, yfmt: (v) => lc.fmtTr(v, 2) });
        ctx.save(); ctx.beginPath(); ctx.rect(box.x, box.y, box.w, box.h); ctx.clip();
        ctx.beginPath(); ctx.moveTo(fr.px(F[0]), fr.py(0)); F.forEach((f, i) => ctx.lineTo(fr.px(f), fr.py(M[i]))); ctx.lineTo(fr.px(F[F.length - 1]), fr.py(0)); ctx.closePath();
        ctx.globalAlpha = .18; ctx.fillStyle = color; ctx.fill(); ctx.globalAlpha = 1;
        ctx.strokeStyle = color; ctx.lineWidth = 1.5; ctx.beginPath(); F.forEach((f, i) => { const x = fr.px(f), y = fr.py(M[i]); if (i) ctx.lineTo(x, y); else ctx.moveTo(x, y); }); ctx.stroke(); ctx.restore();
        // baskın tepe
        let pi = Math.min(1, M.length - 1); M.forEach((m, i) => { if (i > 0 && m > M[pi]) pi = i; });
        const x = fr.px(F[pi]), y = fr.py(M[pi]);
        ctx.fillStyle = color; ctx.beginPath(); ctx.moveTo(x, y - 4); ctx.lineTo(x - 4, y - 11); ctx.lineTo(x + 4, y - 11); ctx.closePath(); ctx.fill();
        ctx.font = "11px " + th.mono; ctx.textAlign = x > box.x + box.w - 70 ? "right" : "left"; ctx.textBaseline = "bottom"; ctx.fillStyle = th.text; ctx.fillText(lc.fmtTr(F[pi], 4) + " Hz", x > box.x + box.w - 70 ? x + 4 : x - 4, y - 12);
        const hp = this.hoverPos;
        if (hp && hp.x >= box.x && hp.x <= box.x + box.w) {
            const f = (hp.x - box.x) / box.w * fmax; let k = 0; F.forEach((v, i) => { if (Math.abs(v - f) < Math.abs(F[k] - f)) k = i; });
            Instr.vcursor(ctx, box, hp.x); Instr.tip(ctx, box, hp.x, hp.y, "f = " + lc.fmtTr(F[k], 4) + " Hz", [{ text: lc.fmtTr(M[k], 4), color }]);
        }
    }
}
