"""57 — Data Format & Interoperability Studio (CSV/JSON/XML/WAV/BIN/MAT/UNV58 + XLSX/HDF5 kütüphane varsa)."""
import gzip
import importlib.util
import io
import json
import struct
import time
import wave
import xml.etree.ElementTree as ET

import numpy as np

from backend.suite.contract import P, R
from backend.suite.modules._common3 import G, data_dir, feats, safe_name, sha256, tool

HAS = {m: importlib.util.find_spec(m) is not None for m in ("openpyxl", "h5py", "scipy")}
EXT = {"csv": "csv", "json": "json", "xml": "xml", "wav": "wav", "bin": "gokbin", "mat": "mat", "unv": "unv", "xlsx": "xlsx", "hdf5": "h5"}
AVAIL = [k for k in EXT if (k != "xlsx" or HAS["openpyxl"]) and (k != "hdf5" or HAS["h5py"])]
UF = {("V", "mV"): 1e3, ("mV", "V"): 1e-3, ("g", "m/s2"): 9.80665, ("m/s2", "g"): 1 / 9.80665, ("bar", "kPa"): 100.0, ("kPa", "Pa"): 1e3, ("kPa", "bar"): 0.01}


def build(ctx, p):
    s1 = ctx.signal(p); s2 = ctx.signal({**p, "freq": p["freq"] * 2.5, "amp": p["amp"] * 0.5}, "source2" if p.get("source2") else "source")
    n = min(len(s1["v"]), len(s2["v"]))
    return {"fs": float(s1["fs"]), "t0": 1.7e9 + 0.123456, "meta": {"operator": "demo", "note": "GOK_SENSORLAB"}, "sim": s1["simulated"],
            "channels": [{"name": "ch1", "unit": "V", "v": np.asarray(s1["v"][:n], float)}, {"name": "ch2", "unit": "V", "v": np.asarray(s2["v"][:n], float)}]}


def apply_maps(d, chmap, umap):
    cm = dict(x.split("=", 1) for x in chmap.replace(" ", "").split(",") if "=" in x)
    for c in d["channels"]:
        c["name"] = cm.get(c["name"], c["name"])
    for pair in umap.replace(" ", "").split(","):
        if ">" in pair:
            a, b = pair.split(">", 1)
            f = UF.get((a, b))
            if f is None:
                raise ValueError(f"Desteklenmeyen birim dönüşümü: {a}>{b}")
            for c in d["channels"]:
                if c["unit"] == a:
                    c["v"] = c["v"] * f; c["unit"] = b
    return d


def validate(d):
    iss = []
    for c in d["channels"]:
        if not np.all(np.isfinite(c["v"])):
            iss.append(f"{c['name']}: NaN/Inf var")
    if len({len(c["v"]) for c in d["channels"]}) > 1:
        iss.append("Kanal uzunlukları eşit değil")
    return iss


def write(d, fmt, comp, dtype):
    fs, t0, ch, meta = d["fs"], d["t0"], d["channels"], d["meta"]; dt = np.float32 if dtype == "float32" else np.float64
    if fmt == "csv":
        o = io.StringIO(); o.write(f"# fs={fs!r}\n# t0={t0!r}\n# meta={json.dumps(meta)}\n# units={','.join(c['unit'] for c in ch)}\ntime," + ",".join(c["name"] for c in ch) + "\n")
        t = np.arange(len(ch[0]["v"])) / fs
        for i in range(len(t)):
            o.write(f"{t[i]!r}," + ",".join(repr(float(c["v"][i])) for c in ch) + "\n")
        b = o.getvalue().encode()
    elif fmt == "json":
        b = json.dumps({"fs": fs, "t0": t0, "meta": meta, "channels": [{"name": c["name"], "unit": c["unit"], "v": c["v"].tolist()} for c in ch]}).encode()
    elif fmt == "xml":
        r = ET.Element("measurement", fs=repr(fs), t0=repr(t0)); m = ET.SubElement(r, "meta")
        for k, v in meta.items():
            ET.SubElement(m, "item", key=k).text = str(v)
        for c in ch:
            e = ET.SubElement(r, "channel", name=c["name"], unit=c["unit"]); e.text = " ".join(repr(float(x)) for x in c["v"])
        b = ET.tostring(r)
    elif fmt == "wav":
        sc = max(float(np.max(np.abs(c["v"]))) for c in ch) or 1.0; o = io.BytesIO()
        with wave.open(o, "wb") as w:
            w.setnchannels(len(ch)); w.setsampwidth(2); w.setframerate(int(round(fs)))
            w.writeframes(np.stack([np.round(c["v"] / sc * 32767) for c in ch], 1).astype("<i2").tobytes())
        b = o.getvalue(); d["_sidecar"] = {"scale": sc, "fs": fs, "t0": t0, "names": [c["name"] for c in ch], "units": [c["unit"] for c in ch]}
    elif fmt == "bin":
        hdr = json.dumps({"fs": fs, "t0": t0, "meta": meta, "dtype": dtype, "n": len(ch[0]["v"]), "channels": [{"name": c["name"], "unit": c["unit"]} for c in ch]}).encode()
        b = b"GOKB" + struct.pack("<I", len(hdr)) + hdr + np.stack([c["v"] for c in ch], 1).astype("<" + ("f4" if dt is np.float32 else "f8")).tobytes()
    elif fmt == "mat":
        from scipy.io import savemat
        o = io.BytesIO(); m = {"fs": fs, "t0": t0, "names": np.array([c["name"] for c in ch], dtype=object), "units": np.array([c["unit"] for c in ch], dtype=object),
                               "data": np.stack([c["v"] for c in ch], 1).astype(dt)}
        savemat(o, m, do_compression=bool(comp)); b = o.getvalue()
    elif fmt == "unv":
        L = []
        for k, c in enumerate(ch):
            v = c["v"]; L += ["    -1", "    58", f"{c['name']:<80}"[:80], "GOK_SENSORLAB".ljust(80), time.strftime("%d-%b-%y %H:%M:%S").ljust(80), f"t0={t0!r}".ljust(80), "NONE".ljust(80),
                              "%5d%10d%5d%10d %-10s%10d%4d %-10s%10d%4d" % (1, k + 1, 0, 1, c["name"][:10], 1, 3, "NONE", 0, 0),
                              "%10d%10d%10d%13.5e%13.5e%13.5e" % (4, len(v), 1, 0.0, 1 / fs, 0.0), "%10d%5d%5d%5d %-20s %-20s" % (17, 0, 0, 0, "Time", "s"),
                              "%10d%5d%5d%5d %-20s %-20s" % (1, 0, 0, 0, c["name"][:20], c["unit"]), "%10d%5d%5d%5d %-20s %-20s" % (0, 0, 0, 0, "NONE", "NONE"), "%10d%5d%5d%5d %-20s %-20s" % (0, 0, 0, 0, "NONE", "NONE")]
            L += ["".join("%20.12e" % x for x in v[i:i + 4]) for i in range(0, len(v), 4)] + ["    -1"]
        b = ("\n".join(L) + "\n").encode()
    elif fmt == "xlsx":
        import openpyxl
        wb = openpyxl.Workbook(write_only=True); ws = wb.create_sheet("data"); ws.append(["time"] + [c["name"] for c in ch]); t = np.arange(len(ch[0]["v"])) / fs
        for i in range(len(t)):
            ws.append([float(t[i])] + [float(c["v"][i]) for c in ch])
        w2 = wb.create_sheet("meta"); w2.append(["fs", fs]); w2.append(["t0", t0])
        for c in ch:
            w2.append(["unit:" + c["name"], c["unit"]])
        o = io.BytesIO(); wb.save(o); b = o.getvalue()
    elif fmt == "hdf5":
        import h5py
        o = io.BytesIO()
        with h5py.File(o, "w") as f:
            f.attrs["fs"] = fs; f.attrs["t0"] = t0
            for c in ch:
                ds = f.create_dataset(c["name"], data=c["v"].astype(dt), compression="gzip" if comp else None); ds.attrs["unit"] = c["unit"]
        b = o.getvalue()
    else:
        raise ValueError(f"Biçim desteklenmiyor: {fmt}")
    if comp and fmt in ("csv", "json", "xml", "bin", "unv"):
        b = gzip.compress(b, 3)
    return b


def read(b, fmt, comp, sidecar=None):
    if comp and fmt in ("csv", "json", "xml", "bin", "unv"):
        b = gzip.decompress(b)
    if fmt == "csv":
        lines = b.decode().splitlines(); h = {l[2:].split("=", 1)[0]: l[2:].split("=", 1)[1] for l in lines if l.startswith("# ")}; i = next(k for k, l in enumerate(lines) if l.startswith("time,"))
        names = lines[i].split(",")[1:]; a = np.array([[float(x) for x in l.split(",")[1:]] for l in lines[i + 1:] if l]); units = h["units"].split(",")
        return {"fs": float(h["fs"]), "t0": float(h["t0"]), "meta": json.loads(h["meta"]), "channels": [{"name": n, "unit": u, "v": a[:, k]} for k, (n, u) in enumerate(zip(names, units))]}
    if fmt == "json":
        j = json.loads(b); return {"fs": j["fs"], "t0": j["t0"], "meta": j["meta"], "channels": [{"name": c["name"], "unit": c["unit"], "v": np.array(c["v"])} for c in j["channels"]]}
    if fmt == "xml":
        r = ET.fromstring(b); return {"fs": float(r.get("fs")), "t0": float(r.get("t0")), "meta": {i.get("key"): i.text for i in r.find("meta")},
                                      "channels": [{"name": c.get("name"), "unit": c.get("unit"), "v": np.array([float(x) for x in c.text.split()])} for c in r.findall("channel")]}
    if fmt == "wav":
        with wave.open(io.BytesIO(b)) as w:
            n = w.getnchannels(); a = np.frombuffer(w.readframes(w.getnframes()), "<i2").reshape(-1, n).astype(float)
        s = sidecar; return {"fs": s["fs"], "t0": s["t0"], "meta": {}, "channels": [{"name": s["names"][k], "unit": s["units"][k], "v": a[:, k] / 32767 * s["scale"]} for k in range(n)]}
    if fmt == "bin":
        n = struct.unpack("<I", b[4:8])[0]; h = json.loads(b[8:8 + n]); dt = "<f4" if h["dtype"] == "float32" else "<f8"
        a = np.frombuffer(b[8 + n:], dt).reshape(h["n"], -1).astype(float)
        return {"fs": h["fs"], "t0": h["t0"], "meta": h["meta"], "channels": [{"name": c["name"], "unit": c["unit"], "v": a[:, k]} for k, c in enumerate(h["channels"])]}
    if fmt == "mat":
        from scipy.io import loadmat
        m = loadmat(io.BytesIO(b)); names = [str(x).strip() for x in np.ravel(m["names"])]; units = [str(x).strip() for x in np.ravel(m["units"])]
        return {"fs": float(m["fs"].ravel()[0]), "t0": float(m["t0"].ravel()[0]), "meta": {}, "channels": [{"name": names[k], "unit": units[k], "v": m["data"][:, k].astype(float)} for k in range(len(names))]}
    if fmt == "unv":
        blocks = b.decode().split("    -1\n"); ch = []; fs = t0 = None
        for blk in blocks:
            ln = blk.splitlines()
            if len(ln) < 12 or ln[0].strip() != "58":
                continue
            fs = 1 / float(ln[7].split()[-2]); t0 = float(ln[4].strip().split("=")[1]) if "t0=" in ln[4] else 0.0
            vals = [float(l[i:i + 20]) for l in ln[12:] for i in range(0, len(l), 20) if l[i:i + 20].strip()]
            ch.append({"name": ln[1].strip(), "unit": ln[9].split()[-1], "v": np.array(vals)})
        return {"fs": fs, "t0": t0, "meta": {}, "channels": ch}
    if fmt == "xlsx":
        import openpyxl
        wb = openpyxl.load_workbook(io.BytesIO(b), read_only=True); rows = list(wb["data"].iter_rows(values_only=True)); mt = {r[0]: r[1] for r in wb["meta"].iter_rows(values_only=True)}
        a = np.array(rows[1:], float); names = list(rows[0][1:])
        return {"fs": float(mt["fs"]), "t0": float(mt["t0"]), "meta": {}, "channels": [{"name": n, "unit": mt.get("unit:" + n, ""), "v": a[:, k + 1]} for k, n in enumerate(names)]}
    if fmt == "hdf5":
        import h5py
        with h5py.File(io.BytesIO(b), "r") as f:
            return {"fs": float(f.attrs["fs"]), "t0": float(f.attrs["t0"]), "meta": {}, "channels": [{"name": k, "unit": f[k].attrs["unit"], "v": f[k][:].astype(float)} for k in f]}
    raise ValueError(f"Biçim desteklenmiyor: {fmt}")


def _err(a, b):
    e = max(float(np.max(np.abs(x["v"] - y["v"]))) for x, y in zip(a["channels"], b["channels"]))
    return e, abs(a["t0"] - b["t0"]), abs(a["fs"] - b["fs"])


SRC = [P.source(default="gen:sine"), P.source("source2", "İkinci kanal", "gen:sine"), *G(freq=50, amp=1, noise=0.0, fs=1000, duration=0.5)]
MODULE = {
    "id": 57, "slug": "formats", "name": "Data Format & Interoperability Studio", "tr": "Veri biçimi ve birlikte çalışabilirlik", "category": "data",
    "summary": "CSV/JSON/XML/WAV/Binary/MAT/UNV(58) saf okuyucu-yazıcılar, XLSX/HDF5 (kütüphane varsa), gidiş-dönüş doğrulama, eşleme ve şablonlar.",
    "features": feats(
        "CSV; " + ("XLSX; HDF5; " if HAS["openpyxl"] and HAS["h5py"] else "plan:XLSX; plan:HDF5; ") +
        "plan:ASAM MDF4 / MF4 (asammdf kurulu değil); plan:NI TDMS (nptdms kurulu değil); MAT; JSON; XML; plan:Parquet (pyarrow kurulu değil); WAV; UNV; Binary; "
        "Format Importer; Format Exporter; Batch Conversion; Channel Mapping; Unit Mapping; Metadata Mapping; Timestamp Preservation; "
        "Data Type Conversion; Data Validation; Conversion Error Reporting; Format Preview; Compression Options; Large File Handling; Export Templates"),
    "tools": [
        tool("export", "Dışa aktar (eşleme · tür · sıkıştırma)",
             [*SRC, P.sel("format", "Biçim", [(k, k.upper()) for k in AVAIL], "csv"), P.sel("dtype", "Veri türü", ["float64", "float32"], "float64"), P.bool("compress", "Sıkıştır", False),
              P.text("chmap", "Kanal eşleme (ch1=ad,...)", "ch1=ivme_x"), P.text("umap", "Birim dönüşümü (V>mV,g>m/s2)", ""), P.text("meta", "Metadata (anahtar=değer,...)", "proje=demo")], mutates=True),
        tool("roundtrip", "Toplu dönüştürme + gidiş-dönüş hata raporu", [*SRC, P.bool("compress", "Sıkıştır", False)], mutates=True),
        tool("preview", "Dosya önizleme / içe aktarma (exports klasörü)", [P.text("filename", "Dosya adı (boşsa son)", ""), P.int("rows", "Satır", 8, 1, 100)]),
        tool("large", "Büyük dosya: parçalı CSV yaz/oku", [P.int("rows", "Satır", 100000, 1000, 2000000), P.int("chunk", "Parça", 20000, 1000, 500000)], mutates=True),
        tool("template", "Dışa aktarma şablonları", [P.sel("action", "İşlem", [("list", "Listele"), ("save", "Kaydet")], "list"), P.text("name", "Ad", "sablon1"),
                                                 P.text("options", "Seçenekler (JSON)", '{"format": "csv", "dtype": "float32", "compress": true}')], mutates=True),
    ],
}


def run(tool_id, p, ctx):
    out = data_dir("exports")
    if tool_id == "export":
        d = build(ctx, p); d["meta"].update(dict(x.split("=", 1) for x in p["meta"].split(",") if "=" in x)); d = apply_maps(d, p["chmap"], p["umap"])
        iss = validate(d)
        if iss:
            raise ValueError("Doğrulama: " + "; ".join(iss))
        fmt = p["format"]; b = write(d, fmt, p["compress"], p["dtype"]); name = f"export_{int(time.time())}.{EXT[fmt]}" + (".gz" if p["compress"] and fmt in ("csv", "json", "xml", "bin", "unv") else "")
        f = out / name; f.write_bytes(b)
        if d.get("_sidecar"):
            (out / (name + ".meta.json")).write_text(json.dumps(d["_sidecar"]))
        back = read(b, fmt, p["compress"], d.get("_sidecar")); e, et, ef = _err(d, back)
        return R.result(kpis=[R.kpi("Dosya", name), R.kpi("Boyut", len(b), "B"), R.kpi("SHA-256", sha256(b)[:16] + "…"), R.kpi("Geri okuma hatası", e), R.kpi("t0 farkı", et, "s"), R.kpi("Kanal", ", ".join(c["name"] for c in d["channels"]))],
                        data={"path": str(f), "err": e, "dt0": et}, simulated=d["sim"], notes=[f"Yazıldı: {f}"])
    if tool_id == "roundtrip":
        d = build(ctx, p); rows = []; worst = 0.0
        for fmt in AVAIL:
            try:
                dd = {**d, "channels": [dict(c) for c in d["channels"]]}; b = write(dd, fmt, p["compress"], "float64"); (out / f"rt_{fmt}.{EXT[fmt]}").write_bytes(b)
                e, et, ef = _err(d, read(b, fmt, p["compress"], dd.get("_sidecar"))); worst = max(worst, e if fmt != "wav" else 0)
                rows.append([fmt, len(b), e, et, ef, "tamam" if (e < 1e-9 or fmt == "wav" and e < 1e-3) and et < 1e-6 else "KAYIP"])
            except Exception as ex:
                rows.append([fmt, 0, None, None, None, f"HATA: {str(ex)[:40]}"])
        return R.result(kpis=[R.kpi("Biçim", len(rows)), R.kpi("Kayıpsız en kötü hata", worst, "", "ok" if worst < 1e-9 else "warn")],
                        tables=[R.table("Gidiş-dönüş", ["Biçim", "Bayt", "Maks hata", "t0 farkı", "fs farkı", "Durum"], rows)], data={"rows": {r[0]: r[5] for r in rows}, "worst": worst}, simulated=d["sim"],
                        notes=["WAV 16 bit nicemlemelidir (yaklaşık 3e-5 göreli hata). MDF4/TDMS/Parquet için gerekli kütüphaneler kurulu değil."])
    if tool_id == "preview":
        fs_ = sorted([f for f in out.iterdir() if f.is_file() and f.suffix not in (".json", ".zip") or f.name.startswith("export_")], key=lambda f: f.stat().st_mtime)
        f = (out / p["filename"]) if p["filename"] else (fs_[-1] if fs_ else None)
        if f is None or not f.exists() or f.parent != out:
            return R.result(notes=["Önizlenecek dosya yok; önce 'Dışa aktar' çalıştırın."], data={"n": 0})
        n = f.name; gz = n.endswith(".gz"); ext = n[:-3].rsplit(".", 1)[-1] if gz else n.rsplit(".", 1)[-1]; fmt = next((k for k, v in EXT.items() if v == ext), None)
        if fmt is None:
            raise ValueError("Tanınmayan uzantı.")
        sc = out / (n + ".meta.json"); d = read(f.read_bytes(), fmt, gz, json.loads(sc.read_text()) if sc.exists() else None)
        return R.result(kpis=[R.kpi("Biçim", fmt), R.kpi("Kanal", len(d["channels"])), R.kpi("Örnek", len(d["channels"][0]["v"])), R.kpi("fs", d["fs"], "Hz"), R.kpi("t0", d["t0"])],
                        tables=[R.table("İlk satırlar", ["i"] + [c["name"] + f" [{c['unit']}]" for c in d["channels"]], [[i] + [float(c["v"][i]) for c in d["channels"]] for i in range(min(int(p["rows"]), len(d["channels"][0]["v"])))])],
                        charts=[R.line("Önizleme", np.arange(len(d["channels"][0]["v"])) / d["fs"], {c["name"]: c["v"] for c in d["channels"]}, "t (s)")], data={"fmt": fmt, "n": len(d["channels"][0]["v"])})
    if tool_id == "large":
        f = out / "large_test.csv"; n = int(p["rows"]); ck = int(p["chunk"]); rng = np.random.default_rng(1); s = 0.0; tot = 0
        with open(f, "w") as fh:
            fh.write("i,v\n")
            for a in range(0, n, ck):
                m = min(ck, n - a); v = rng.standard_normal(m); np.savetxt(fh, np.column_stack([np.arange(a, a + m), v]), fmt="%d,%.6f")
        with open(f) as fh:
            next(fh)
            while True:
                blk = fh.readlines(ck * 20)
                if not blk:
                    break
                a = np.array([l.split(",")[1] for l in blk], float); s += a.sum(); tot += len(a)
        return R.result(kpis=[R.kpi("Satır", tot), R.kpi("Boyut", round(f.stat().st_size / 1e6, 2), "MB"), R.kpi("Parçalı ortalama", s / tot)], data={"rows": tot},
                        notes=["Yazma ve okuma parçalıdır; tüm dosya belleğe alınmaz."])
    if tool_id == "template":
        st = ctx.store("export_templates")
        if p["action"] == "save":
            o = json.loads(p["options"]); st.add({"name": p["name"], "options": o})
        rows = st.all()
        return R.result(kpis=[R.kpi("Şablon", len(rows))], tables=[R.table("Şablonlar", ["Ad", "Seçenekler"], [[r["name"], json.dumps(r["options"])] for r in rows])], data={"n": len(rows)})
    raise KeyError(tool_id)
