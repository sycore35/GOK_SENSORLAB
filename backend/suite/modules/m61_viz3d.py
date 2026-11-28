"""61 — 3D Measurement Visualization (ASCII STL/OBJ ayrıştırıcı, nokta-genlik eşleme, izdüşüm/IDW dilimi)."""
import json

import numpy as np

from backend.suite.contract import P, R
from backend.suite.modules._common3 import data_dir, feats, now, tool

_V = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0), (0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1)]
_F = [(0, 2, 1), (0, 3, 2), (4, 5, 6), (4, 6, 7), (0, 1, 5), (0, 5, 4), (1, 2, 6), (1, 6, 5), (2, 3, 7), (2, 7, 6), (3, 0, 4), (3, 4, 7)]


def cube_stl():
    out = ["solid kup"]
    for a, b, c in _F:
        out += ["facet normal 0 0 0", " outer loop"] + [f"  vertex {_V[i][0]} {_V[i][1]} {_V[i][2]}" for i in (a, b, c)] + [" endloop", "endfacet"]
    return "\n".join(out + ["endsolid kup"])


def cube_obj():
    return "\n".join([f"v {x} {y} {z}" for x, y, z in _V] + [f"f {a + 1} {b + 1} {c + 1}" for a, b, c in _F])


PTS = "S1,0.1,0.1,0.5,0.2,0.1,0.9\nS2,0.9,0.1,0.5,0.4,0.2,0.3\nS3,0.9,0.9,0.5,1.0,0.3,0.2\nS4,0.1,0.9,0.5,0.3,0.6,0.1\nS5,0.5,0.5,1.0,0.8,0.8,0.4"


def parse_mesh(text, fmt):
    tris = []
    if fmt == "stl":
        vs = []
        for l in text.splitlines():
            t = l.split()
            if t and t[0].lower() == "vertex":
                vs.append([float(x) for x in t[1:4]])
        if not vs or len(vs) % 3:
            raise ValueError("ASCII STL'de 'vertex' sayısı 3'ün katı olmalı (ikili STL desteklenmez).")
        a = np.array(vs).reshape(-1, 3, 3); tris = a
        uniq, inv = np.unique(np.round(np.array(vs), 9), axis=0, return_inverse=True); return uniq, tris
    v = []; f = []
    for l in text.splitlines():
        t = l.split()
        if not t:
            continue
        if t[0] == "v":
            v.append([float(x) for x in t[1:4]])
        elif t[0] == "f":
            idx = [int(x.split("/")[0]) for x in t[1:]]; idx = [i - 1 if i > 0 else len(v) + i for i in idx]
            f += [(idx[0], idx[k], idx[k + 1]) for k in range(1, len(idx) - 1)]
    if not v or not f:
        raise ValueError("OBJ'de köşe (v) ve yüz (f) bulunamadı.")
    v = np.array(v)
    if max(max(x) for x in f) >= len(v):
        raise ValueError("OBJ yüz indeksi köşe sayısını aşıyor.")
    return v, v[np.array(f)]


def parse_pts(text):
    rows = []
    for l in text.splitlines():
        f = [x.strip() for x in l.split(",")]
        if len(f) >= 5 and f[0]:
            a = [float(x) for x in f[1:]]; rows.append((f[0], a[:3], a[3:6] if len(a) >= 6 else [a[3], 0, 0]))
    if len(rows) < 2:
        raise ValueError("En az 2 ölçüm noktası girin: ad,x,y,z,ax[,ay,az].")
    return rows


MODULE = {
    "id": 61, "slug": "viz3d", "name": "3D Measurement Visualization", "tr": "3B ölçüm görselleştirme", "category": "data",
    "summary": "ASCII STL/OBJ geometri analizi, ölçüm noktası-genlik eşleme, IDW ısı dilimi, çok eksenli genlik, nokta karşılaştırma ve dışa aktarma.",
    "features": feats(
        "3D Geometry Import; STL Import; OBJ Import; Measurement Point Creation; Sensor Position Mapping; plan:3D Sensor Placement; "
        "3D Vibration Mapping; 3D Heatmap; plan:Modal Shape Animation; plan:Structural Response Animation; Spatial Signal Visualization; "
        "Multi-axis Visualization; Point-to-Point Comparison; Geometry Annotation; 3D Measurement Export"),
    "tools": [
        tool("geometry", "STL/OBJ içe aktar: köşe · yüz · sınır kutusu · alan · hacim",
             [P.sel("format", "Biçim", [("stl", "ASCII STL"), ("obj", "OBJ")], "stl"), P.text("text", "Geometri metni", cube_stl(), True)]),
        tool("points", "Ölçüm noktaları: genlik eşleme · IDW ısı dilimi · çok eksenli",
             [P.text("points", "Noktalar: ad,x,y,z,ax,ay,az", PTS, True), P.sel("plane", "Dilim/izdüşüm", [("xy", "XY"), ("xz", "XZ"), ("yz", "YZ")], "xy"),
              P.num("slice", "Dilim konumu (kalan eksen)", 0.5, -1e6, 1e6), P.num("power", "IDW üssü", 2.0, 0.5, 6), P.text("a", "Karşılaştırma noktası A", "S1"), P.text("b", "Karşılaştırma noktası B", "S3")]),
        tool("annotate", "Geometri notu / ölçüm noktası oluştur",
             [P.sel("action", "İşlem", [("list", "Listele"), ("add", "Ekle")], "list"), P.text("name", "Ad", "P1"), P.num("x", "x", 0.5, -1e6, 1e6), P.num("y", "y", 0.5, -1e6, 1e6),
              P.num("z", "z", 0.5, -1e6, 1e6), P.text("text", "Not", "sensör konumu")], mutates=True),
        tool("export", "3B ölçüm dışa aktar (JSON)", [P.text("points", "Noktalar", PTS, True)], mutates=True),
    ],
}


def run(tool_id, p, ctx):
    if tool_id == "geometry":
        v, tr = parse_mesh(p["text"], p["format"]); lo, hi = v.min(0), v.max(0)
        cr = np.cross(tr[:, 1] - tr[:, 0], tr[:, 2] - tr[:, 0]); area = float(np.sum(np.linalg.norm(cr, axis=1)) / 2)
        vol = float(np.sum(np.einsum("ij,ij->i", tr[:, 0], np.cross(tr[:, 1], tr[:, 2]))) / 6)
        e = {}
        for t in tr:
            for i in range(3):
                k = tuple(sorted((tuple(np.round(t[i], 9)), tuple(np.round(t[(i + 1) % 3], 9))))); e[k] = e.get(k, 0) + 1
        closed = all(c == 2 for c in e.values())
        return R.result(kpis=[R.kpi("Köşe", len(v)), R.kpi("Yüz (üçgen)", len(tr)), R.kpi("Yüzey alanı", area), R.kpi("Hacim", abs(vol) if closed else None), R.kpi("Kapalı ağ", "evet" if closed else "hayır"),
                              R.kpi("Sınır kutusu", f"{lo.round(4).tolist()} → {hi.round(4).tolist()}")],
                        charts=[R.line("XY izdüşümü (köşeler)", v[:, 0], {"y": v[:, 1]}, "x", "y", "scatter")],
                        data={"verts": len(v), "faces": len(tr), "bbox": [lo.tolist(), hi.tolist()], "area": area, "volume": abs(vol), "closed": closed},
                        notes=["3B render yok; XY izdüşümü çizilir. İkili STL desteklenmez."])
    if tool_id == "points":
        rows = parse_pts(p["points"]); xyz = np.array([r[1] for r in rows]); ax = np.array([r[2] for r in rows]); mag = np.linalg.norm(ax, axis=1); i, j = {"xy": (0, 1), "xz": (0, 2), "yz": (1, 2)}[p["plane"]]
        gx = np.linspace(xyz[:, i].min(), xyz[:, i].max(), 40); gy = np.linspace(xyz[:, j].min(), xyz[:, j].max(), 40); G = np.zeros((40, 40)); k3 = ({0, 1, 2} - {i, j}).pop()
        for a, xv in enumerate(gx):
            for b, yv in enumerate(gy):
                d = np.sqrt((xyz[:, i] - xv) ** 2 + (xyz[:, j] - yv) ** 2 + (xyz[:, k3] - p["slice"]) ** 2)
                if d.min() < 1e-12:
                    G[b, a] = mag[np.argmin(d)]
                else:
                    w = 1 / d ** p["power"]; G[b, a] = np.sum(w * mag) / np.sum(w)
        names = [r[0] for r in rows]; pa = next((r for r in rows if r[0] == p["a"]), None); pb = next((r for r in rows if r[0] == p["b"]), None)
        if pa is None or pb is None:
            raise ValueError("Karşılaştırma noktaları listede yok.")
        dist = float(np.linalg.norm(np.array(pa[1]) - np.array(pb[1]))); ra = float(np.linalg.norm(pb[2]) / np.linalg.norm(pa[2]))
        return R.result(kpis=[R.kpi("Nokta", len(rows)), R.kpi("Maks genlik", float(mag.max()), "", None), R.kpi(f"{p['a']}↔{p['b']} mesafe", dist), R.kpi("Genlik oranı B/A", ra)],
                        charts=[R.heatmap("IDW genlik dilimi", gx, gy, G, p["plane"][0], p["plane"][1], "|a|"), R.line("Sensör konumları", xyz[:, i], {"nokta": xyz[:, j]}, p["plane"][0], p["plane"][1], "scatter"),
                                R.bar("Çok eksenli genlik (|a|)", names, mag)],
                        tables=[R.table("Konum–genlik eşleme", ["Nokta", "x", "y", "z", "ax", "ay", "az", "|a|"], [[r[0], *r[1], *r[2], float(m)] for r, m in zip(rows, mag)])],
                        data={"dist": dist, "ratio": ra, "max": float(mag.max()), "idw_max": float(G.max())}, notes=["Isı haritası 3B hacim değil, seçilen düzleme IDW enterpolasyonudur; 3B döndürme/animasyon yok."])
    if tool_id == "annotate":
        st = ctx.store("viz3d_annotations")
        if p["action"] == "add":
            st.add({"name": p["name"], "x": p["x"], "y": p["y"], "z": p["z"], "text": p["text"]})
        rows = st.all(); return R.result(kpis=[R.kpi("Not/nokta", len(rows))], tables=[R.table("Geometri notları", ["Ad", "x", "y", "z", "Not"], [[r["name"], r["x"], r["y"], r["z"], r["text"]] for r in rows])], data={"n": len(rows)})
    if tool_id == "export":
        rows = parse_pts(p["points"]); an = ctx.store("viz3d_annotations").all(); f = data_dir("exports") / "viz3d_points.json"
        f.write_text(json.dumps({"created": now(), "points": [{"name": r[0], "xyz": r[1], "amp": r[2]} for r in rows], "annotations": an}, ensure_ascii=False, indent=1), "utf-8")
        return R.result(kpis=[R.kpi("Dosya", f.name), R.kpi("Nokta", len(rows))], data={"path": str(f)}, notes=[f"Yazıldı: {f}"])
    raise KeyError(tool_id)
