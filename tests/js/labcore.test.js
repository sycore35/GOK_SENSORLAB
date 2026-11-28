const test = require("node:test");
const assert = require("node:assert/strict");
const L = require("../../frontend/js/labcore.js");

test("niceTicks produces 1-2-5 steps covering the range", () => {
    assert.deepEqual(L.niceTicks(0, 10, 5), [0, 2, 4, 6, 8, 10]);
    assert.deepEqual(L.niceTicks(-1, 1, 4), [-1, -0.5, 0, 0.5, 1]);
    const t = L.niceTicks(0.013, 0.087, 5);
    assert.ok(t[0] >= 0.013 && t[t.length - 1] <= 0.087 + 1e-12);
    assert.equal(L.niceTicks(3, 3, 4).length > 1, true);
});

test("fmt handles zero, tiny, huge and invalid values", () => {
    assert.equal(L.fmt(0), "0");
    assert.equal(L.fmt(1.23456), "1.235");
    assert.equal(L.fmt(123456), "1.235e+5");
    assert.equal(L.fmt(0.0001234), "1.234e-4");
    assert.equal(L.fmt(NaN), "—");
    assert.equal(L.fmt(null), "—");
});

test("autoRange pads and never collapses", () => {
    const [lo, hi] = L.autoRange([[0, 10]], 0.1);
    assert.equal(lo, -1); assert.equal(hi, 11);
    const [a, b] = L.autoRange([[5, 5, 5]]);
    assert.ok(b > a);
    assert.deepEqual(L.autoRange([[NaN, null]]), [-1, 1]);
});

test("colormap endpoints, clamping and monotonic brightness start", () => {
    assert.deepEqual(L.colormap(0), [0, 0, 4]);
    assert.deepEqual(L.colormap(1), [252, 255, 164]);
    assert.deepEqual(L.colormap(-5), L.colormap(0));
    assert.deepEqual(L.colormap(NaN), L.colormap(0));
    assert.equal(L.colormap(0.5).length, 3);
});

test("normalizeDb maps dynamic range window", () => {
    assert.equal(L.normalizeDb(-20, -20, 80), 1);
    assert.equal(L.normalizeDb(-100, -20, 80), 0);
    assert.equal(L.normalizeDb(-60, -20, 80), 0.5);
    assert.equal(L.normalizeDb(-200, -20, 80), 0);
});

test("polyString formats coefficients and signs", () => {
    assert.equal(L.polyString([1, 2]), "1 + 2·x");
    assert.equal(L.polyString([1, -2, 0.5]), "1 − 2·x + 0.5·x^2");
});

test("sensor id validation mirrors backend rule", () => {
    assert.ok(L.validSensorId("hall-01_A"));
    for (const bad of ["", "../x", "a b", "x".repeat(41), null]) assert.ok(!L.validSensorId(bad));
});

test("buildFilterSpec validates cutoffs against Nyquist", () => {
    assert.deepEqual(L.buildFilterSpec({ type: "none" }, 1000).spec, { type: "none" });
    assert.match(L.buildFilterSpec({ type: "iir", kind: "lowpass", cutoff1: 600 }, 1000).error, /Nyquist/);
    assert.match(L.buildFilterSpec({ type: "fir", kind: "bandpass", cutoff1: 200, cutoff2: 100 }, 1000).error, /Üst kesim/);
    assert.match(L.buildFilterSpec({ type: "fir", kind: "lowpass", cutoff1: -1 }, 1000).error, /pozitif/);
    const ok = L.buildFilterSpec({ type: "iir", kind: "bandpass", cutoff1: 50, cutoff2: 150, order: "6" }, 1000);
    assert.deepEqual(ok.spec.cutoff, [50, 150]); assert.equal(ok.spec.order, 6);
});

test("scale maps linearly and handles degenerate domain", () => {
    assert.equal(L.scale(5, 0, 10, 0, 100), 50);
    assert.equal(L.scale(1, 1, 1, 0, 100), 50);
    assert.equal(L.log10Safe(0), -30);
});

test("viridis endpoints and Turkish number format", () => {
    assert.deepEqual(L.colormap(0, "viridis"), [68, 1, 84]);
    assert.deepEqual(L.colormap(1, "viridis"), [253, 231, 37]);
    assert.equal(L.fmtTr(-1.5), "−1,5");
    assert.equal(L.fmtTr(null), "—");
});
