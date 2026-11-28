"""43 — Environmental Monitoring."""
import io
import csv

import numpy as np

from backend.suite.contract import P, R
from backend.suite.modules._common3 import G, data_dir, feats, html_table, svg_line, theil, tool, write_html

MA, MB = 17.62, 243.12  # Magnus (WMO), °C

PM25 = [(0.0, 9.0, 0, 50, "İyi"), (9.1, 35.4, 51, 100, "Orta"), (35.5, 55.4, 101, 150, "Hassas gruplar için sağlıksız"),
        (55.5, 125.4, 151, 200, "Sağlıksız"), (125.5, 225.4, 201, 300, "Çok sağlıksız"), (225.5, 500.4, 301, 500, "Tehlikeli")]
PM10 = [(0, 54, 0, 50, "İyi"), (55, 154, 51, 100, "Orta"), (155, 254, 101, 150, "Hassas gruplar için sağlıksız"),
        (255, 354, 151, 200, "Sağlıksız"), (355, 424, 201, 300, "Çok sağlıksız"), (425, 604, 301, 500, "Tehlikeli")]


def dew_point(t, rh):
    g = np.log(np.clip(rh, 0.01, 100) / 100) + MA * t / (MB + t)
    return MB * g / (MA - g)


def abs_humidity(t, rh):  # g/m³
    es = 6.112 * np.exp(MA * t / (MB + t))
    return 216.7 * (rh / 100 * es) / (273.15 + t)


def baro_altitude(p_hpa, p0=1013.25):
    return 44330.0 * (1 - (p_hpa / p0) ** (1 / 5.255))


def aqi(c, table):
    c = np.floor(c * 10) / 10 if table is PM25 else np.floor(c)
    for lo, hi, ilo, ihi, cat in table:
        if c <= hi:
            return (ihi - ilo) / (hi - lo) * (c - lo) + ilo, cat
    return 500.0, table[-1][4]


MODULE = {
    "id": 43, "slug": "environment", "name": "Environmental Monitoring", "tr": "Çevresel izleme",
    "category": "engineering",
    "summary": "Çiğ noktası (Magnus), mutlak nem, barometrik yükseklik, EPA AQI, CO₂/UV/ışık sınıfları, kayıt ve trend.",
    "features": feats(
        "Temperature Monitoring; Humidity Monitoring; Atmospheric Pressure; Air Quality; CO₂; Gas Sensor; "
        "Dust/Particle Sensors; Light Intensity; UV Measurement; Environmental Data Logging; Long-term Trends; "
        "Threshold Monitoring; Multi-location Comparison; Weather Data Import; Environmental Reports"),
    "tools": [
        tool("atmos", "Sıcaklık · nem · basınç türevleri",
             [P.num("temp", "Sıcaklık", 22, -40, 80, "°C"), P.num("rh", "Bağıl nem", 55, 0.1, 100, "%"),
              P.num("pressure", "İstasyon basıncı", 1005, 300, 1100, "hPa"),
              P.num("p0", "Deniz seviyesi referansı", 1013.25, 900, 1100, "hPa")]),
        tool("aqi", "Hava kalitesi · CO₂ · gaz · ışık · UV",
             [P.num("pm25", "PM2.5", 20, 0, 500, "µg/m³"), P.num("pm10", "PM10", 60, 0, 600, "µg/m³"),
              P.num("co2", "CO₂", 900, 300, 10000, "ppm"), P.num("rs_r0", "Gaz sensörü Rs/R0", 0.8, 0.01, 100),
              P.num("gas_a", "Gaz eğrisi a (Rs/R0 = a·ppm^b)", 5.0, 0.001, 1e4), P.num("gas_b", "Gaz eğrisi b", -0.4, -3, -0.01),
              P.num("lux", "Aydınlık", 450, 0, 1e6, "lx"), P.num("uv_wm2", "UV (CIE ağırlıklı)", 0.12, 0, 1, "W/m²")]),
        tool("log", "Ortam kaydı · hava verisi içe aktarma",
             [P.sel("action", "İşlem", [("list", "Listele"), ("add", "Kayıt ekle"), ("import", "CSV içe aktar"), ("clear", "Temizle")], "list"),
              P.text("location", "Konum", "lab-1"), P.num("temp", "Sıcaklık", 22, -40, 80, "°C"),
              P.num("rh", "Bağıl nem", 50, 0, 100, "%"), P.num("pressure", "Basınç", 1013, 300, 1100, "hPa"),
              P.text("csv", "CSV (zaman,sıcaklık,nem,basınç)", "t,temp,rh,pressure\n0,21.0,50,1013\n1,21.4,49,1012\n2,22.1,47,1012", True)],
             mutates=True),
        tool("trend", "Uzun dönem trend · eşik · çok konum karşılaştırma",
             [P.source(default="gen:drift"), *G(amp=3, offset=20, noise=0.4, fs=1, duration=600),
              P.source("source2", "İkinci konum", "gen:drift"), P.num("lo", "Alt eşik", 18, -100, 100),
              P.num("hi", "Üst eşik", 23, -100, 100)]),
        tool("report", "Ortam raporu (HTML)", [P.text("title", "Başlık", "Ortam İzleme Raporu"),
                                              P.num("temp", "Sıcaklık", 22, -40, 80, "°C"), P.num("rh", "Nem", 55, 1, 100, "%"),
                                              P.num("pm25", "PM2.5", 12, 0, 500, "µg/m³")], mutates=True),
    ],
}


def run(tool_id, p, ctx):
    if tool_id == "atmos":
        td = float(dew_point(p["temp"], p["rh"])); ah = float(abs_humidity(p["temp"], p["rh"]))
        alt = float(baro_altitude(p["pressure"], p["p0"]))
        return R.result(kpis=[R.kpi("Çiğ noktası", td, "°C"), R.kpi("Mutlak nem", ah, "g/m³"),
                              R.kpi("Barometrik yükseklik", alt, "m"),
                              R.kpi("Yoğuşma riski", "var" if td > p["temp"] - 2 else "yok", "", "warn" if td > p["temp"] - 2 else "ok")],
                        data={"dew": td, "abs_h": ah, "alt": alt},
                        notes=["Magnus (a=17.62, b=243.12 °C); ISA basınç-yükseklik; -45…60 °C aralığında geçerli."])
    if tool_id == "aqi":
        a25, c25 = aqi(p["pm25"], PM25); a10, c10 = aqi(p["pm10"], PM10)
        co2 = p["co2"]; cc = "iyi" if co2 < 800 else "kabul edilebilir" if co2 < 1000 else "zayıf" if co2 < 1500 else "kötü"
        ppm = float((p["rs_r0"] / p["gas_a"]) ** (1 / p["gas_b"]))
        lux = p["lux"]; lc = "karanlık" if lux < 50 else "iç mekan" if lux < 1000 else "aydınlık" if lux < 10000 else "gün ışığı"
        uvi = 40 * p["uv_wm2"]; uc = "düşük" if uvi < 3 else "orta" if uvi < 6 else "yüksek" if uvi < 8 else "çok yüksek" if uvi < 11 else "aşırı"
        return R.result(kpis=[R.kpi("AQI (PM2.5)", round(a25), "", "ok" if a25 <= 50 else "warn" if a25 <= 100 else "alarm"),
                              R.kpi("AQI (PM10)", round(a10)), R.kpi("Genel AQI", round(max(a25, a10))),
                              R.kpi("CO₂ sınıfı", cc), R.kpi("Gaz derişimi", ppm, "ppm"), R.kpi("UV indeksi", uvi),
                              R.kpi("Işık sınıfı", lc)],
                        tables=[R.table("Kategoriler", ["Parametre", "Değer", "Sınıf"],
                                        [["PM2.5", p["pm25"], c25], ["PM10", p["pm10"], c10], ["CO₂ ppm", co2, cc],
                                         ["UV indeksi", round(uvi, 2), uc], ["Aydınlık lx", lux, lc]])],
                        data={"aqi25": float(a25), "aqi10": float(a10), "ppm": ppm, "uvi": uvi},
                        notes=["EPA AQI (2024 PM2.5 kırılımları); gaz derişimi güç yasası kalibrasyon eğrisinden (sensöre özgü a, b gerekir)."])
    if tool_id == "log":
        st = ctx.store("env_log"); a = p["action"]
        if a == "add":
            st.add({"location": p["location"], "temp": p["temp"], "rh": p["rh"], "pressure": p["pressure"]})
        elif a == "import":
            rd = list(csv.DictReader(io.StringIO(p["csv"])))
            if not rd:
                raise ValueError("CSV boş.")
            for r in rd:
                st.add({"location": p["location"], "temp": float(r["temp"]), "rh": float(r["rh"]), "pressure": float(r["pressure"]),
                        "src_t": r.get("t")})
        elif a == "clear":
            for r in st.all():
                st.delete(r["id"])
        rows = st.all()
        t = [r["temp"] for r in rows]
        return R.result(kpis=[R.kpi("Kayıt sayısı", len(rows)), R.kpi("Ort. sıcaklık", float(np.mean(t)) if t else None, "°C")],
                        tables=[R.table("Kayıtlar", ["Zaman", "Konum", "T °C", "RH %", "P hPa"],
                                        [[r["created"], r["location"], r["temp"], r["rh"], r["pressure"]] for r in rows[-30:]])],
                        data={"n": len(rows)}, notes=["Yerel dosyadan içe aktarma; ağ üzerinden hava servisi çağrısı yapılmaz."])
    if tool_id == "trend":
        s = ctx.signal(p); s2 = ctx.signal(p, "source2")
        t, v = s["t"], s["v"]; tr = theil(t / 3600.0, v)
        out = (v < p["lo"]) | (v > p["hi"])
        n = min(len(v), len(s2["v"])); d = v[:n] - s2["v"][:n]
        return R.result(kpis=[R.kpi("Trend (Theil–Sen)", tr["slope"], "birim/saat"), R.kpi("Mann–Kendall p", tr["p"], "", "ok" if tr["p"] > 0.05 else "warn"),
                              R.kpi("Eşik dışı", float(out.mean() * 100), "%", "warn" if out.any() else "ok"),
                              R.kpi("Konum farkı (ort.)", float(d.mean())), R.kpi("Konum korelasyon", float(np.corrcoef(v[:n], s2["v"][:n])[0, 1]))],
                        charts=[R.line("Trend ve eşikler", t, {"konum1": v, "alt": np.full(len(t), p["lo"]), "üst": np.full(len(t), p["hi"])}, "t (s)")],
                        data={"slope_per_h": tr["slope"], "out_pct": float(out.mean() * 100)}, simulated=True)
    if tool_id == "report":
        td = float(dew_point(p["temp"], p["rh"])); a25, c25 = aqi(p["pm25"], PM25)
        t = np.arange(60); y = p["temp"] + 0.5 * np.sin(t / 8)
        body = html_table(["Parametre", "Değer"], [["Sıcaklık °C", p["temp"]], ["Nem %", p["rh"]], ["Çiğ noktası °C", round(td, 2)],
                                                  ["PM2.5", p["pm25"]], ["AQI", round(a25)], ["Sınıf", c25]]) + svg_line(t, {"T": y}, "Sıcaklık (örnek eğri)")
        path = write_html("reports", "env_report", p["title"], body)
        return R.result(kpis=[R.kpi("AQI", round(a25)), R.kpi("Çiğ noktası", td, "°C")], notes=[f"Rapor yazıldı: {path}"],
                        data={"path": str(path)})
    raise KeyError(tool_id)
