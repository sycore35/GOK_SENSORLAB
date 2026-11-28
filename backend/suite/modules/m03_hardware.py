"""03 — Hardware Manager (HardwareManager + kapasite kataloğu + manuel kayıt + profiller)."""
import importlib.util
import json
import time

import numpy as np

from backend.suite.contract import P, R

# Katalog değerleri üretici veri sayfalarındaki tipik/azami değerlerdir (ürün/sürüme göre değişir).
CAT = {
    "esp32": {"ad": "ESP32 (WROOM-32)", "baglanti": "USB-seri (UART)", "ai": 18, "ao": 2, "di": 34, "adc_bit": 12, "vmin": 0.0, "vmax": 3.3,
              "rates": "tipik ≤ 100 kS/s (analogRead ~ 10-20 µs)", "not": "ADC1: GPIO32-39 (8 kanal), ADC2 Wi-Fi ile çakışır; DAC 8-bit x2"},
    "arduino": {"ad": "Arduino Uno (ATmega328P)", "baglanti": "USB-seri", "ai": 6, "ao": 0, "di": 14, "adc_bit": 10, "vmin": 0.0, "vmax": 5.0,
                "rates": "≈ 9.6 kS/s (ön bölücü 128)", "not": "6 PWM çıkışı (analog çıkış değil)"},
    "stm32": {"ad": "STM32F407 (ör. Discovery)", "baglanti": "USB-seri / ST-Link", "ai": 16, "ao": 2, "di": 82, "adc_bit": 12, "vmin": 0.0, "vmax": 3.3,
              "rates": "≤ 2.4 MS/s (ADC başına, DMA ile)", "not": "3 ADC, 2 DAC 12-bit"},
    "rpi": {"ad": "Raspberry Pi (GPIO)", "baglanti": "Yerel / ağ", "ai": 0, "ao": 0, "di": 26, "adc_bit": None, "vmin": None, "vmax": None,
            "rates": "ADC yok; harici ADC (ADS1115 vb.) gerekir", "not": "GPIO 3.3 V mantık"},
    "ads1115": {"ad": "ADS1115 (TI)", "baglanti": "I²C", "ai": 4, "ao": 0, "di": 0, "adc_bit": 16, "vmin": -6.144, "vmax": 6.144,
                "rates": "8 … 860 SPS", "not": "PGA ±0.256 … ±6.144 V; 4 tek-uçlu veya 2 diferansiyel"},
    "nidaq": {"ad": "NI USB-6009", "baglanti": "USB (NI-DAQmx)", "ai": 8, "ao": 2, "di": 12, "adc_bit": 14, "vmin": -10.0, "vmax": 10.0,
              "rates": "≤ 48 kS/s (toplam)", "not": "diferansiyel 14-bit, tek-uçlu 13-bit; AO 12-bit, 150 S/s"},
    "usbdaq": {"ad": "USB DAQ (genel)", "baglanti": "USB", "ai": None, "ao": None, "di": None, "adc_bit": None, "vmin": None, "vmax": None,
               "rates": "ürüne bağlı", "not": "Üretici sürücüsü/SDK gerekir"},
    "picoscope": {"ad": "PicoScope 2204A", "baglanti": "USB", "ai": 2, "ao": 0, "di": 0, "adc_bit": 8, "vmin": -20.0, "vmax": 20.0,
                  "rates": "≤ 100 MS/s gerçek zamanlı", "not": "10 MHz bant, 8 kS tampon; PicoSDK gerekir"},
    "opendaq": {"ad": "openDAQ uyumlu cihaz", "baglanti": "Ağ / USB (openDAQ)", "ai": None, "ao": None, "di": None, "adc_bit": None, "vmin": None, "vmax": None,
                "rates": "cihaza bağlı", "not": "openDAQ SDK gerekir"},
    "modbus": {"ad": "Modbus sensörü (RTU/TCP)", "baglanti": "RS-485 / Ethernet", "ai": None, "ao": None, "di": None, "adc_bit": None, "vmin": None, "vmax": None,
               "rates": "kayıt sorgulama (≈ 10-100 Hz)", "not": "Holding/Input register okuma"},
    "serial": {"ad": "Seri port cihazı", "baglanti": "UART / USB-seri", "ai": None, "ao": None, "di": None, "adc_bit": None, "vmin": None, "vmax": None,
               "rates": "baud'a bağlı (Modül 12)", "not": "Satır/paket protokolü (Modül 16)"},
    "network": {"ad": "Ağ ölçüm cihazı (SCPI/TCP)", "baglanti": "Ethernet", "ai": None, "ao": None, "di": None, "adc_bit": None, "vmin": None, "vmax": None,
                "rates": "cihaza bağlı", "not": "VISA/SCPI"},
}
FAMILY_OPTS = [(k, v["ad"]) for k, v in CAT.items()]
DRIVER_MODS = {"pyserial": "serial", "nidaqmx": "nidaqmx", "pyvisa": "pyvisa", "pymodbus": "pymodbus", "picosdk": "picosdk"}
FAM_DRV = {"esp32": "pyserial", "arduino": "pyserial", "stm32": "pyserial", "ads1115": "pyserial", "serial": "pyserial", "nidaq": "nidaqmx",
           "picoscope": "picosdk", "modbus": "pymodbus", "network": "pyvisa"}

MODULE = {
    "id": 3, "slug": "hardware", "name": "Hardware Manager", "tr": "Donanım yöneticisi", "category": "hardware",
    "summary": "Cihaz keşfi, kapasite kataloğu, manuel kayıt, sağlık/bağlantı testi, yeniden bağlanma ve yapılandırma profilleri.",
    "view": "donanim",
    "features": ["hw:ESP32", "hw:Arduino", "hw:STM32", "hw:Raspberry Pi", "hw:ADS1115", "hw:USB DAQ cihazları",
                 "hw:NI-DAQ cihazları", "hw:PicoScope cihazları", "hw:openDAQ uyumlu cihazlar", "hw:Modbus sensörleri",
                 "hw:Seri port üzerinden bağlanan cihazlar", "hw:Ağ üzerinden bağlanan ölçüm cihazları",
                 "Otomatik cihaz keşfi", "Manuel cihaz ekleme", "Cihaz kimliği", "Cihaz modeli ve seri numarası",
                 "Bağlantı türü", "Bağlantı durumu", "Sürücü durumu", "hw:Firmware bilgisi", "Kanal sayısı",
                 "Analog giriş/çıkış bilgisi", "Dijital giriş/çıkış bilgisi", "Desteklenen örnekleme hızları",
                 "ADC çözünürlüğü", "Giriş gerilim aralığı", "Cihaz kapasite bilgileri", "Donanım sağlık kontrolü",
                 "Bağlantı testi", "Bağlantı yeniden kurma", "Cihaz yapılandırma profilleri"],
    "tools": [
        {"id": "discover", "title": "Cihaz keşfi ve durum",
         "params": [P.bool("serial_scan", "Seri portları tara", True)]},
        {"id": "capabilities", "title": "Cihaz kapasite kataloğu",
         "params": [P.sel("family", "Cihaz ailesi", [("all", "Tümü")] + FAMILY_OPTS, "all")]},
        {"id": "health", "title": "Sağlık kontrolü ve bağlantı testi",
         "params": [P.sel("device", "Cihaz", [("all", "Tüm kayıtlı")] + [(k, k) for k in ("virtual", "esp32", "ads1115", "nidaq")], "all"),
                    P.num("window_s", "Veri akışı penceresi", 2, 0.5, 30, "s")]},
        {"id": "manage", "title": "Manuel cihaz, profil ve yeniden bağlanma", "mutates": True,
         "params": [P.sel("action", "İşlem", [("list", "Listele"), ("add", "Cihaz ekle"), ("profile", "Profil kaydet"),
                                              ("reconnect", "Yeniden bağlan")], "list"),
                    P.sel("family", "Ailesi", FAMILY_OPTS, "esp32"), P.text("name", "Ad / profil adı", "Cihazım"),
                    P.text("serial_no", "Seri numarası", ""), P.text("port", "Port / adres", ""),
                    P.int("baud", "Baud", 460800, 300, 4000000), P.num("fs", "Örnekleme", 1000, 1, 1e7, "Hz"),
                    P.sel("device", "Yeniden bağlanacak cihaz", [(k, k) for k in ("virtual", "esp32", "ads1115", "nidaq")], "virtual")]},
    ],
}


def _driver_state():
    out = {}
    for name, mod in DRIVER_MODS.items():
        try:
            out[name] = importlib.util.find_spec(mod) is not None
        except Exception:
            out[name] = False
    return out


def _ports():
    try:
        import serial.tools.list_ports as lp
        return [{"device": x.device, "description": x.description or "", "serial": x.serial_number or "", "vid": x.vid, "pid": x.pid}
                for x in lp.comports()]
    except Exception:
        return []


def _guess(port):
    d = (port["description"] or "").lower()
    if "cp210" in d or "ch340" in d or "esp32" in d:
        return "esp32 (tahmin)"
    if "arduino" in d:
        return "arduino"
    if "stm" in d:
        return "stm32"
    return "seri cihaz"


def run(tool, p, ctx):
    if tool == "discover":
        hw = ctx.engine.hardware.status()
        drv = _driver_state()
        ports = _ports() if p["serial_scan"] else []
        manual = ctx.store("hw_devices").all()
        return R.result(
            kpis=[R.kpi("Kayıtlı sürücü", len(hw)), R.kpi("Bağlı", sum(d["status"] == "connected" for d in hw)),
                  R.kpi("Seri port", len(ports)), R.kpi("Manuel kayıt", len(manual))],
            tables=[R.table("Kayıtlı sürücüler", ["Kimlik", "Tür", "Bağlantı durumu", "Mesaj", "Kanallar"],
                            [[d["id"], d["kind"], d["status"], d["message"], ", ".join(d["channels"])] for d in hw]),
                    R.table("Seri portlar", ["Port", "Açıklama", "Seri no", "VID:PID", "Tahmin"],
                            [[x["device"], x["description"], x["serial"], f"{x['vid']}:{x['pid']}" if x["vid"] else "", _guess(x)] for x in ports]),
                    R.table("Sürücü paketleri", ["Paket", "Kurulu"], [[k, "evet" if v else "hayır"] for k, v in drv.items()]),
                    R.table("Manuel cihazlar", ["ID", "Ad", "Aile", "Seri no", "Port"],
                            [[m["id"], m["name"], m["family"], m.get("serial_no"), m.get("port")] for m in manual])],
            notes=["Seri port yoksa tablo boştur (donanım bağlı değil). Fiziksel cihaz doğrulaması donanım gerektirir."],
            simulated=any(d["kind"] == "virtual" and d["status"] == "connected" for d in hw))
    if tool == "capabilities":
        keys = list(CAT) if p["family"] == "all" else [p["family"]]
        rows = []
        for k in keys:
            c = CAT[k]
            rng = f"{c['vmin']} … {c['vmax']} V" if c["vmin"] is not None else "—"
            rows.append([k, c["ad"], c["baglanti"], c["ai"], c["ao"], c["di"], c["adc_bit"], rng, c["rates"], c["not"]])
        return R.result(kpis=[R.kpi("Aile", len(rows))],
                        tables=[R.table("Kapasite", ["Kod", "Cihaz", "Bağlantı", "AI", "AO", "DIO", "ADC bit", "Giriş aralığı", "Örnekleme", "Not"], rows)],
                        notes=["Değerler veri sayfası tipik/azami değerleridir; gerçek cihazdan okunmadı. DIO = dijital G/Ç sayısı."])
    if tool == "health":
        hw = ctx.engine.hardware.status()
        sel = [d for d in hw if p["device"] in ("all", d["id"])]
        drv = _driver_state(); ports = {x["device"] for x in _ports()}
        chans = ctx.live_channels(); rows = []
        for d in sel:
            ch = [c for c in chans if c["device"] == d["id"]]
            flow = 0
            for c in ch:
                t, _ = ctx.engine.channel_data(c["id"], last_s=float(p["window_s"])); flow += len(t)
            fam = d["id"] if d["id"] in FAM_DRV else None
            dr = drv.get(FAM_DRV.get(fam), True) if fam else True
            port = (d.get("config") or {}).get("port")
            port_ok = (port in ports) if port else None
            verdict = "SAĞLIKLI" if d["status"] == "connected" and flow > 0 else ("HATA" if d["status"] == "error" else "BAĞLI DEĞİL")
            rows.append([d["id"], d["status"], "var" if dr else "EKSİK", "—" if port_ok is None else ("var" if port_ok else "yok"), flow, verdict])
        return R.result(kpis=[R.kpi("Sağlıklı", sum(r[5] == "SAĞLIKLI" for r in rows), f"/ {len(rows)}", "ok")],
                        tables=[R.table("Sağlık / bağlantı testi", ["Cihaz", "Durum", "Sürücü", "Port", f"Örnek/{p['window_s']} s", "Sonuç"], rows)],
                        notes=["Test: sürücü paketi, port varlığı ve son pencerede veri akışı. Bağlı olmayan cihaz hata değildir."],
                        simulated=any(d["id"] == "virtual" and d["status"] == "connected" for d in hw))
    if tool == "manage":
        a = p["action"]; st = ctx.store("hw_devices"); pr = ctx.store("hw_profiles"); msg = None
        c = CAT[p["family"]]
        if a == "add":
            if not str(p["name"]).strip():
                raise ValueError("Cihaz adı boş olamaz.")
            r = st.add({"name": p["name"], "family": p["family"], "model": c["ad"], "serial_no": p["serial_no"], "port": p["port"],
                        "connection": c["baglanti"], "adc_bit": c["adc_bit"]}); msg = f"Cihaz eklendi: {r['id']}"
        elif a == "profile":
            if c["rates"] and p["fs"] <= 0:
                raise ValueError("Örnekleme pozitif olmalı.")
            r = pr.add({"name": p["name"], "family": p["family"], "baud": int(p["baud"]), "fs": float(p["fs"]), "port": p["port"]})
            msg = f"Profil kaydedildi: {r['id']}"
        elif a == "reconnect":
            r = ctx.engine.connect_device(p["device"])
            msg = f"{p['device']}: {r['message']}"
        return R.result(tables=[R.table("Manuel cihazlar", ["ID", "Ad", "Aile", "Model", "Seri no", "Port"],
                                        [[m["id"], m["name"], m["family"], m["model"], m.get("serial_no"), m.get("port")] for m in st.all()]),
                                R.table("Profiller", ["ID", "Ad", "Aile", "Baud", "fs (Hz)", "Port"],
                                        [[m["id"], m["name"], m["family"], m["baud"], m["fs"], m.get("port")] for m in pr.all()])],
                        notes=[msg] if msg else [])
    raise KeyError(tool)
