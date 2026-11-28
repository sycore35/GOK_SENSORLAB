"""Evrensel sürücü çerçevesi (m04): ortak arayüz, kayıt, sürüm/uyumluluk, referans sürücüler, uyumluluk testleri."""
import re
import time

import numpy as np

API_VERSION = (1, 2, 0)


def parse_ver(s):
    m = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)", str(s).strip())
    if not m:
        raise ValueError(f"Geçersiz sürüm (x.y.z bekleniyor): {s!r}")
    return tuple(int(x) for x in m.groups())


def compatible(driver_ver_req, api=API_VERSION):
    """driver 'requires_api' = 'x.y.z': ana sürüm eşit, ikincil sürüm <= API ikincili ise uyumlu (semver)."""
    r = parse_ver(driver_ver_req)
    return r[0] == api[0] and (r[1], r[2]) <= (api[1], api[2])


class DriverError(Exception):
    pass


class BaseDriver:
    """Ortak cihaz arayüzü. Alt sınıflar _discover/_open/_read/_write uygular."""
    name = "base"; version = "1.0.0"; requires_api = "1.0.0"
    config_schema = {"fs": (float, 1.0, 1e6, 1000.0), "channels": (int, 1, 8, 2)}   # tür, min, max, varsayılan

    def __init__(self):
        self.state = "closed"; self.cfg = {k: v[3] for k, v in self.config_schema.items()}
        self.errors = []; self._t = 0.0; self.reconnects = 0

    # -- keşif / yapılandırma
    @classmethod
    def discover(cls):
        return [{"id": f"{cls.name}:0", "driver": cls.name}]

    def configure(self, **cfg):
        for k, v in cfg.items():
            if k not in self.config_schema:
                raise DriverError(f"Bilinmeyen ayar: {k}")
            typ, lo, hi, _ = self.config_schema[k]
            v = typ(v)
            if not lo <= v <= hi:
                raise DriverError(f"{k}={v} aralık dışı [{lo}, {hi}]")
            self.cfg[k] = v

    # -- yaşam döngüsü
    def open(self):
        self._open(); self.state = "open"

    def close(self):
        self.state = "closed"

    def _open(self):
        pass

    # -- arayüzler
    def input_channels(self):
        return [f"ai{i}" for i in range(int(self.cfg["channels"]))]

    def output_channels(self):
        return ["ao0"]

    def read_block(self, n):
        if self.state != "open":
            self._err("read: sürücü açık değil"); raise DriverError("Sürücü açık değil")
        return self._read(int(n))

    def write_output(self, ch, value):
        if ch not in self.output_channels():
            self._err(f"write: bilinmeyen çıkış {ch}"); raise DriverError(f"Bilinmeyen çıkış: {ch}")
        self.last_out = (ch, float(value))

    def status(self):
        return {"state": self.state, "errors": len(self.errors), "version": self.version, "reconnects": self.reconnects}

    def last_error(self):
        return self.errors[-1] if self.errors else None

    def _err(self, msg):
        self.errors.append({"t": time.time(), "msg": msg})

    def _read(self, n):
        raise NotImplementedError

    def diagnostics(self):
        return {"state": self.state, "cfg": dict(self.cfg), "errors": [e["msg"] for e in self.errors[-5:]]}


class SineDriver(BaseDriver):
    name = "ref_sine"; version = "1.3.0"; requires_api = "1.1.0"

    def _read(self, n):
        fs = self.cfg["fs"]
        t = self._t + np.arange(n) / fs; self._t += n / fs
        return {c: np.sin(2 * np.pi * (10 * (i + 1)) * t) for i, c in enumerate(self.input_channels())}


class FlakyDriver(SineDriver):
    """Her `fail_every` okumada hata veren sürücü (yeniden bağlanma/hata arayüzü testi için)."""
    name = "ref_flaky"; version = "0.9.1"; requires_api = "1.0.0"

    def __init__(self, fail_every=3):
        super().__init__(); self.fail_every = fail_every; self._k = 0

    def _read(self, n):
        self._k += 1
        if self._k % self.fail_every == 0:
            self.state = "error"; self._err("zaman aşımı (simüle)"); raise DriverError("zaman aşımı")
        return super()._read(n)

    def open(self):
        super().open()


class FutureDriver(SineDriver):
    name = "ref_future"; version = "2.0.0"; requires_api = "2.0.0"


REGISTRY = {c.name: c for c in (SineDriver, FlakyDriver, FutureDriver)}


def conformance(cls):
    """Sürücü sınıfına uyumluluk testleri -> [(ad, geçti, ayrıntı)]"""
    out = []

    def check(name, fn):
        try:
            r = fn(); out.append((name, True, str(r) if r is not None else ""))
        except Exception as e:
            out.append((name, False, f"{type(e).__name__}: {e}"))
    d = cls()
    check("Device Discovery API", lambda: len(cls.discover()) >= 1 or (_ for _ in ()).throw(AssertionError("boş")))
    check("Driver Configuration (geçerli)", lambda: d.configure(fs=500.0))

    def bad_cfg():
        try:
            d.configure(fs=-1)
        except DriverError:
            return "reddedildi"
        raise AssertionError("aralık dışı kabul edildi")
    check("Driver Configuration (geçersiz reddi)", bad_cfg)
    check("Open/Close", lambda: (d.open(), d.status()["state"] == "open" or (_ for _ in ()).throw(AssertionError("durum")), d.close())[0])
    d = cls(); d.configure(fs=500.0); d.open()

    def rd():
        b = d.read_block(50)
        assert set(b) == set(d.input_channels()) and all(len(v) == 50 for v in b.values()), "kanal/uzunluk"
        return f"{len(b)} kanal"
    check("Input Channel + Data Streaming", rd)
    check("Output Channel Interface", lambda: d.write_output("ao0", 1.5))

    def bad_out():
        try:
            d.write_output("yok", 0)
        except DriverError:
            assert d.last_error() is not None, "hata kaydı yok"; return "hata bildirildi"
        raise AssertionError("bilinmeyen çıkış kabul edildi")
    check("Device Error Interface", bad_out)
    check("Device Status Interface", lambda: sorted(d.status()))
    check("Driver Version Management", lambda: parse_ver(cls.version))
    check("Driver Compatibility Check", lambda: compatible(cls.requires_api) or (_ for _ in ()).throw(AssertionError(f"API {cls.requires_api} gerekir, çerçeve {API_VERSION}")))
    return out
