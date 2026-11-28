"""
GÖK SENSORLAB - Tetikleme Motoru (Trigger Engine)
Kenar (yükselen/düşen/her ikisi) ve seviye tetikleme; ön-tetik (pre) ve son-tetik (post) yakalama.
Akış tabanlıdır: örnek blokları process() ile beslenir, blok sınırları sonucu etkilemez.
"""

from typing import Dict, Any, List, Optional
import numpy as np

EDGES = ("rising", "falling", "either", "level_above", "level_below")
MODES = ("single", "normal", "auto")


class TriggerEngine:
    def __init__(self, fs: float, level: float = 0.0, edge: str = "rising", hysteresis: float = 0.0,
                 pre_s: float = 0.05, post_s: float = 0.2, mode: str = "single", auto_timeout_s: float = 2.0, holdoff_s: float = 0.0):
        if edge not in EDGES:
            raise ValueError(f"Geçersiz kenar türü: {edge}")
        if mode not in MODES:
            raise ValueError(f"Geçersiz tetik modu: {mode}")
        if fs <= 0:
            raise ValueError("Örnekleme hızı pozitif olmalı.")
        self.fs = float(fs)
        self.level = float(level)
        self.edge = edge
        self.hysteresis = abs(float(hysteresis))
        self.pre_n = max(0, int(round(pre_s * fs)))
        self.post_n = max(0, int(round(post_s * fs)))
        self.mode = mode
        self.auto_timeout_s = float(auto_timeout_s)
        self.hold_n = max(0, int(round(holdoff_s * fs)))   # yakalamadan sonra yeni tetik yok sayılan süre
        self.state = "idle"  # idle | armed | capturing | done
        self.captures: List[Dict[str, Any]] = []
        self._t = np.empty(0)
        self._v = np.empty(0)
        self._base = 0                       # _t[0]'ın mutlak indeksi
        self._scan_from = 0                  # mutlak: taranacak ilk indeks
        self._trig_abs: Optional[int] = None
        self._forced = False
        self._rearmed: Optional[bool] = None  # None: ilk örnekten belirlenecek
        self._armed_at_t: Optional[float] = None
        self._counter = 0

    # -- kontrol ------------------------------------------------------------
    def arm(self):
        self.state = "armed"
        self._scan_from = self._base + len(self._v)
        self._armed_at_t = None
        self._trig_abs = None
        self._rearmed = self._rearm_from(self._v[-1]) if len(self._v) else None

    def disarm(self):
        self.state = "idle"
        self._trig_abs = None

    def _rearm_from(self, sample: float) -> bool:
        if self.edge == "rising":
            return bool(sample < self.level)
        if self.edge == "falling":
            return bool(sample > self.level)
        return True

    # -- tarama -------------------------------------------------------------
    def _find_trigger(self) -> Optional[int]:
        v = self._v
        n = len(v)
        s = max(self._scan_from - self._base, 0)
        if s >= n:
            return None
        lv, h = self.level, self.hysteresis
        if self.edge == "level_above":
            hit = np.nonzero(v[s:] >= lv)[0]
            return self._base + s + int(hit[0]) if hit.size else None
        if self.edge == "level_below":
            hit = np.nonzero(v[s:] <= lv)[0]
            return self._base + s + int(hit[0]) if hit.size else None
        j0 = max(s, 1)
        if n <= j0:
            return None
        prev, cur = v[j0 - 1:n - 1], v[j0:n]
        up = (prev < lv) & (cur >= lv)
        dn = (prev > lv) & (cur <= lv)
        cand = up if self.edge == "rising" else dn if self.edge == "falling" else (up | dn)
        cj = np.nonzero(cand)[0] + j0
        if self.edge == "either":
            return self._base + int(cj[0]) if cj.size else None
        if not self._rearmed:
            far = (v[s:] < lv - h) if self.edge == "rising" else (v[s:] > lv + h)
            k = np.nonzero(far)[0]
            if not k.size:
                return None
            self._rearmed = True
            cj = cj[cj > s + int(k[0])]
        return self._base + int(cj[0]) if cj.size else None

    def process(self, t, v) -> List[Dict[str, Any]]:
        """Yeni örnek bloğunu işle; bu çağrıda tamamlanan yakalamaları döndürür."""
        t = np.asarray(t, dtype=float)
        v = np.asarray(v, dtype=float)
        done: List[Dict[str, Any]] = []
        if len(v) == 0 or self.state == "idle":
            if len(v) and self.state == "idle":
                self._append(t, v)
            return done
        self._append(t, v)
        if self._rearmed is None:
            self._rearmed = self._rearm_from(self._v[0])
        while self.state in ("armed", "capturing"):
            if self.state == "armed":
                if self._armed_at_t is None:
                    self._armed_at_t = float(self._t[max(self._scan_from - self._base, 0)]) \
                        if self._scan_from - self._base < len(self._t) else float(t[0])
                hit = self._find_trigger()
                if hit is not None:
                    self._trig_abs, self._forced, self.state = hit, False, "capturing"
                else:
                    self._scan_from = max(self._scan_from, self._base + len(self._v))
                    if self.mode == "auto" and float(self._t[-1]) - self._armed_at_t >= self.auto_timeout_s:
                        self._trig_abs, self._forced, self.state = self._base + len(self._v) - 1, True, "capturing"
                    else:
                        break
            if self._base + len(self._v) - 1 >= self._trig_abs + self.post_n:
                done.append(self._finalize())
            else:
                break
        self._trim()
        return done

    def _append(self, t, v):
        self._t = np.concatenate([self._t, t])
        self._v = np.concatenate([self._v, v])

    def _finalize(self) -> Dict[str, Any]:
        ti = self._trig_abs - self._base
        lo = max(0, ti - self.pre_n)
        hi = ti + self.post_n + 1
        t_seg, v_seg = self._t[lo:hi].copy(), self._v[lo:hi].copy()
        t_trig = float(self._t[ti])
        self._counter += 1
        cap = {
            "id": self._counter,
            "trigger_time": t_trig,
            "pre_samples": int(ti - lo),
            "post_samples": int(len(v_seg) - (ti - lo) - 1),
            "pre_requested": self.pre_n,
            "post_requested": self.post_n,
            "forced": self._forced,
            "fs": self.fs,
            "t_rel": t_seg - t_trig,
            "t": t_seg,
            "v": v_seg,
        }
        self.captures.append(cap)
        self.captures = self.captures[-20:]
        self._scan_from = self._trig_abs + self.post_n + 1 + self.hold_n
        self._trig_abs = None
        if self.mode == "single":
            self.state = "done"
        else:
            self.state = "armed"
            self._armed_at_t = float(self._t[-1])
            self._rearmed = self._rearm_from(self._v[-1]) if self.edge == "either" else False
        return cap

    def _trim(self):
        keep_from = min(self._scan_from, self._base + len(self._v)) - self.pre_n - 2
        if self._trig_abs is not None:
            keep_from = min(keep_from, self._trig_abs - self.pre_n - 2)
        drop = min(max(keep_from - self._base, 0), max(len(self._t) - 1, 0))
        if drop > 0:
            self._t, self._v = self._t[drop:], self._v[drop:]
            self._base += drop

    def status(self) -> Dict[str, Any]:
        return {"state": self.state, "mode": self.mode, "edge": self.edge, "level": self.level,
                "hysteresis": self.hysteresis, "pre_s": self.pre_n / self.fs, "post_s": self.post_n / self.fs, "holdoff_s": self.hold_n / self.fs,
                "captures": len(self.captures)}
