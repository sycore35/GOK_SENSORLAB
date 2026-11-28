"""67 — Python entegrasyonu ve betik stüdyosu (betikler ayrı alt süreçte, zaman aşımlı)."""
import importlib.util
import json
import subprocess
import sys
import tempfile
import time

import numpy as np

from backend.suite.contract import P, R

_LIBS = [("NumPy", "numpy"), ("SciPy", "scipy"), ("Pandas", "pandas"), ("Matplotlib", "matplotlib"),
         ("PyWavelets", "pywt"), ("scikit-learn", "sklearn"), ("PyTorch", "torch"), ("Jupyter", "jupyter_core")]


def _has(mod):
    try:
        return importlib.util.find_spec(mod) is not None
    except Exception:
        return False


def _lib_features():
    return [name if _has(mod) else f"hw:{name}" for name, mod in _LIBS]


DEFAULT_SCRIPT = ('v = data["v"]\n'
                  'result = {"rms": float(np.sqrt(np.mean(v ** 2))), "mean": float(np.mean(v)),\n'
                  '          "peak": float(np.max(np.abs(v)))}\n')

TEMPLATES = {
    "custom": DEFAULT_SCRIPT,
    "rms": DEFAULT_SCRIPT,
    "lowpass": ('from scipy import signal\n'
                'b, a = signal.butter(4, 0.1)\n'
                'y = signal.filtfilt(b, a, data["v"])\n'
                'result = {"rms_in": float(np.std(data["v"])), "rms_out": float(np.std(y)), "y": y[::4]}\n'),
    "normalize": ('v = data["v"]\n'
                  'z = (v - v.mean()) / (v.std() or 1.0)\n'
                  'result = {"min": float(z.min()), "max": float(z.max()), "z": z[::4]}\n'),
}

# Alt süreç gövdesi: JSON girdi stdin'den, sonuç işaretli satırla stdout'a. eval/exec yalnız alt süreçte.
_RUNNER = r'''
import sys, json
job = json.loads(sys.stdin.read())
try:
    import resource
    resource.setrlimit(resource.RLIMIT_CPU, (int(job["cpu"]), int(job["cpu"])))
except Exception:
    pass
data = dict(job["data"])
ns = {"__name__": "__script__", "result": None}
try:
    import numpy as np
    ns["np"] = np
    for k in ("t", "v"):
        if k in data:
            data[k] = np.asarray(data[k], dtype=float)
except Exception:
    pass
ns["data"] = data
exec(compile(job["script"], "<script>", "exec"), ns)
def _d(o):
    return o.tolist() if hasattr(o, "tolist") else str(o)
sys.stdout.write("\n\x00RESULT\x00" + json.dumps(ns.get("result"), default=_d))
'''


def execute(script, data, timeout=5.0):
    """Betiği ayrı alt süreçte (python -I) çalıştırır. -> dict(ok, timeout, result, stdout, stderr, ms)."""
    job = json.dumps({"script": script, "data": data, "cpu": max(1, int(timeout) + 1)})
    t0 = time.perf_counter()
    with tempfile.TemporaryDirectory() as cwd:
        try:
            cp = subprocess.run([sys.executable, "-I", "-c", _RUNNER], input=job, capture_output=True, text=True,
                                timeout=timeout, cwd=cwd, env={"PATH": "/usr/bin:/bin"})
        except subprocess.TimeoutExpired:
            return {"ok": False, "timeout": True, "result": None, "stdout": "", "stderr": "Zaman aşımı",
                    "ms": (time.perf_counter() - t0) * 1000}
    out, _, res = cp.stdout.partition("\n\x00RESULT\x00")
    result = None
    if cp.returncode == 0 and res:
        try:
            result = json.loads(res)
        except ValueError:
            result = None
    return {"ok": cp.returncode == 0, "timeout": False, "result": result, "stdout": out[-4000:],
            "stderr": cp.stderr[-2000:], "ms": (time.perf_counter() - t0) * 1000}


MODULE = {
    "id": 67, "slug": "python", "name": "Python Scientific Integration & Scripting Studio",
    "tr": "Python entegrasyonu", "category": "integrations",
    "summary": "Kütüphane tespiti, sinyal üzerinde yalıtılmış alt süreçte Python betiği çalıştırma, şablonlar ve sürümleme.",
    "features": [*_lib_features(), "Python Script Editor", "Script Execution", "Custom Analysis Scripts",
                 "Custom Filter Scripts", "Custom Signal Processing", "Dataset Access API",
                 "plan:Live Signal Subscription", "plan:Measurement Export", "plan:Analysis Result Import",
                 "Script Templates", "Script Versioning", "Execution Logs", "Script Sandbox",
                 "plan:Python SDK"],
    "tools": [
        {"id": "libraries", "title": "Kütüphane tespiti", "params": []},
        {"id": "run_script", "title": "Betik çalıştır (alt süreç)",
         "params": [P.source(), *P.gen(), P.sel("template", "Şablon", list(TEMPLATES), "custom"),
                    P.text("script", "Python betiği (data['t'], data['v'], data['fs']; sonuç: result)",
                           DEFAULT_SCRIPT, True),
                    P.num("timeout", "Zaman aşımı", 5, 0.2, 30, "s")]},
        {"id": "versions", "title": "Betik sürümleri", "mutates": True,
         "params": [P.sel("action", "İşlem", [("list", "Listele"), ("save", "Yeni sürüm kaydet")], "list"),
                    P.text("name", "Betik adı", "analiz"), P.text("script", "Betik", DEFAULT_SCRIPT, True)]},
    ],
}


def run(tool, p, ctx):
    if tool == "libraries":
        rows = [[n, m, "kurulu" if _has(m) else "yok"] for n, m in _LIBS]
        return R.result(kpis=[R.kpi("Kurulu kütüphane", sum(r[2] == "kurulu" for r in rows), f"/ {len(rows)}"),
                              R.kpi("Python", sys.version.split()[0])],
                        tables=[R.table("Kütüphaneler (importlib.util.find_spec)", ["Ad", "Modül", "Durum"], rows)],
                        notes=["Betikler yalnız bu makinede, ayrı süreçte çalışır; ağ erişimi için kullanmayın (127.0.0.1)."])
    if tool == "run_script":
        s = ctx.signal(p)
        script = p["script"] if p["template"] == "custom" else TEMPLATES[p["template"]]
        data = {"t": s["t"].tolist(), "v": s["v"].tolist(), "fs": float(s["fs"]), "unit": s["unit"]}
        r = execute(script, data, float(p["timeout"]))
        kpis = [R.kpi("Durum", "zaman aşımı" if r["timeout"] else ("tamam" if r["ok"] else "hata"), "",
                      "ok" if r["ok"] else "alarm"), R.kpi("Süre", round(r["ms"], 1), "ms")]
        charts = []
        if isinstance(r["result"], dict):
            for k, val in r["result"].items():
                if isinstance(val, (int, float)) and not isinstance(val, bool):
                    kpis.append(R.kpi(k, val))
                elif isinstance(val, list) and val and all(isinstance(x, (int, float)) for x in val):
                    charts.append(R.line(k, np.arange(len(val)), {k: val}, "indeks"))
        log = [["stdout", r["stdout"] or "-"], ["stderr", r["stderr"] or "-"]]
        return R.result(kpis=kpis, charts=charts, tables=[R.table("Çalıştırma günlüğü", ["Akış", "Çıktı"], log)],
                        notes=["Alt süreç: python -I, geçici dizin, CPU sınırı; tam işletim sistemi yalıtımı değildir."],
                        simulated=s["simulated"])
    if tool == "versions":
        st = ctx.store("py_scripts")
        if p["action"] == "save":
            n = sum(1 for r in st.all() if r.get("name") == p["name"]) + 1
            st.add({"name": p["name"], "version": n, "script": p["script"]})
        rows = [[r["name"], r["version"], r.get("created"), len(r["script"])] for r in st.all()]
        return R.result(kpis=[R.kpi("Kayıtlı sürüm", len(rows))],
                        tables=[R.table("Betik sürümleri", ["Ad", "Sürüm", "Tarih", "Uzunluk"], rows)])
    raise KeyError(tool)
