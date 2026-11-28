"""04 — Universal Driver Framework (çerçeve backend/suite/modules/_drivers.py)."""
import inspect
import re
import time

import numpy as np

from backend.suite.contract import P, R
from backend.suite.modules import _drivers as D

TEMPLATE = '''from backend.suite.modules._drivers import BaseDriver, DriverError


class {cls}(BaseDriver):
    name = "{name}"
    version = "0.1.0"
    requires_api = "1.0.0"
    config_schema = {{"fs": (float, 1.0, {fsmax}, {fs}), "channels": (int, 1, {nch}, {nch})}}

    @classmethod
    def discover(cls):
        return [{{"id": "{name}:0", "driver": "{name}"}}]

    def _open(self):
        pass  # donanım bağlantısını burada aç (üretici SDK çağrıları)

    def _read(self, n):
        raise DriverError("henüz uygulanmadı")  # {{kanal: numpy dizisi}} döndür
'''

MODULE = {
    "id": 4, "slug": "drivers", "name": "Universal Driver Framework", "tr": "Evrensel sürücü çerçevesi", "category": "hardware",
    "summary": "Ortak cihaz arayüzü, sürücü kaydı, sürüm/uyumluluk, uyumluluk testleri, yeniden bağlanma ve sürücü iskeleti üretimi.",
    "features": ["Ortak cihaz arayüzü", "Device Discovery API", "Driver Registration", "Driver Configuration",
                 "Input Channel Interface", "Output Channel Interface", "Data Streaming Interface",
                 "Device Status Interface", "Device Error Interface", "Driver Version Management",
                 "Driver Compatibility Check", "hw:Hot-plug Device Support", "Device Reconnection",
                 "hw:Vendor SDK Integration", "Custom Driver Development", "Driver Diagnostics",
                 "Sürücü test araçları", "Sürücü dokümantasyonu"],
    "tools": [
        {"id": "registry", "title": "Sürücü kaydı, sürüm ve uyumluluk",
         "params": [P.text("api_version", "Çerçeve API sürümü", ".".join(map(str, D.API_VERSION)))]},
        {"id": "conformance", "title": "Uyumluluk testleri ve tanılama",
         "params": [P.sel("driver", "Sürücü", [(k, k) for k in D.REGISTRY], "ref_sine"),
                    P.int("block", "Blok boyutu", 100, 1, 10000)]},
        {"id": "reconnect", "title": "Hata ve yeniden bağlanma (hot-plug simülasyonu)",
         "params": [P.int("fail_every", "Her N okumada hata", 3, 2, 50), P.int("reads", "Okuma sayısı", 12, 3, 200),
                    P.num("backoff_s", "İlk bekleme", 0.1, 0.001, 10, "s"), P.int("max_retry", "Azami deneme", 5, 1, 20)]},
        {"id": "template", "title": "Özel sürücü iskeleti ve dokümantasyon",
         "params": [P.text("name", "Sürücü adı", "my_driver"), P.num("fs", "Varsayılan fs", 1000, 1, 1e6, "Hz"),
                    P.int("channels", "Kanal", 4, 1, 64)]},
    ],
}


def run(tool, p, ctx):
    if tool == "registry":
        api = D.parse_ver(p["api_version"])
        rows = [[n, c.version, c.requires_api, "UYUMLU" if D.compatible(c.requires_api, api) else "UYUMSUZ"] for n, c in D.REGISTRY.items()]
        return R.result(kpis=[R.kpi("Kayıtlı sürücü", len(rows)), R.kpi("Uyumlu", sum(r[3] == "UYUMLU" for r in rows)),
                              R.kpi("Çerçeve API", p["api_version"])],
                        tables=[R.table("Sürücüler", ["Ad", "Sürüm", "Gereken API", "Uyumluluk"], rows),
                                R.table("Keşif (Device Discovery API)", ["Kimlik", "Sürücü"],
                                        [[d["id"], d["driver"]] for c in D.REGISTRY.values() for d in c.discover()])],
                        notes=["Uyumluluk: ana sürüm eşit ve gereken ikincil ≤ API ikincili (semver)."], simulated=True)
    if tool == "conformance":
        cls = D.REGISTRY[p["driver"]]
        res = D.conformance(cls)
        d = cls(); d.configure(fs=1000.0); d.open()
        t0 = time.perf_counter()
        try:
            blk = d.read_block(int(p["block"])); dt = time.perf_counter() - t0
            diag = [["okuma süresi (ms)", dt * 1e3], ["kanal", len(blk)]]
        except D.DriverError as e:
            diag = [["okuma hatası", str(e)]]
        ok = sum(r[1] for r in res)
        return R.result(kpis=[R.kpi("Geçen test", ok, f"/ {len(res)}", "ok" if ok == len(res) else "alarm")],
                        tables=[R.table("Uyumluluk testleri", ["Test", "Sonuç", "Ayrıntı"], [[n, "GEÇTİ" if o else "KALDI", d_] for n, o, d_ in res]),
                                R.table("Tanılama", ["Alan", "Değer"], diag + [[k, str(v)] for k, v in d.diagnostics().items()])],
                        simulated=True)
    if tool == "reconnect":
        d = D.FlakyDriver(int(p["fail_every"])); d.open(); ev, ok_n, wait = [], 0, float(p["backoff_s"]); retry = 0; t = 0.0
        for i in range(int(p["reads"])):
            try:
                d.read_block(10); ok_n += 1; retry = 0; wait = float(p["backoff_s"]); ev.append([i, round(t, 3), "okundu", d.state])
            except D.DriverError as e:
                ev.append([i, round(t, 3), f"HATA: {e}", d.state])
                while retry < int(p["max_retry"]):
                    retry += 1; t += wait; wait *= 2
                    d.reconnects += 1; d.open()          # simüle yeniden bağlanma (üstel geri çekilme)
                    ev.append([i, round(t, 3), f"yeniden bağlanma #{retry}", d.state]); break
            t += 0.01
        return R.result(kpis=[R.kpi("Başarılı okuma", ok_n, f"/ {p['reads']}"), R.kpi("Yeniden bağlanma", d.reconnects),
                              R.kpi("Hata kaydı", len(d.errors))],
                        tables=[R.table("Olay günlüğü", ["#", "t (s)", "Olay", "Durum"], ev)],
                        notes=["Simülasyon: USB takılıp çıkma (hot-plug) olayı fiziksel donanımla doğrulanamaz."], simulated=True)
    if tool == "template":
        name = str(p["name"]).strip()
        if not re.fullmatch(r"[a-z][a-z0-9_]*", name):
            raise ValueError("Ad küçük harf/rakam/alt çizgi olmalı ve harfle başlamalı.")
        cls = "".join(w.capitalize() for w in name.split("_")) + "Driver"
        src = TEMPLATE.format(cls=cls, name=name, fs=float(p["fs"]), fsmax=max(float(p["fs"]), 1e6), nch=int(p["channels"]))
        compile(src, name, "exec")
        docs = [[m, str(inspect.signature(getattr(D.BaseDriver, m))), (inspect.getdoc(getattr(D.BaseDriver, m)) or "").split("\n")[0]]
                for m in ("discover", "configure", "open", "close", "input_channels", "output_channels", "read_block",
                          "write_output", "status", "last_error", "diagnostics")]
        return R.result(kpis=[R.kpi("İskelet satırı", src.count("\n")), R.kpi("Derleme", "geçti", "", "ok")],
                        tables=[R.table("Sürücü arayüzü (dokümantasyon)", ["Yöntem", "İmza", "Açıklama"], docs)],
                        data={"source": src}, notes=["İskelet sözdizimi derlenir; kaynak 'data.source' alanındadır.",
                                                     "Üretici SDK'ları (NI-DAQmx, PicoSDK) donanım gerektirir; iskelet _open/_read içinde çağırır."])
    raise KeyError(tool)
