"""m41–m70 ortak yardımcıları (modül değildir)."""
import ast
import hashlib
import html
import json
import math
import re
import time
from pathlib import Path
from typing import Any, Callable, Dict, List

import numpy as np
from scipy import stats as sst

from backend.suite import contract
from backend.suite.contract import P, R


def feats(s: str) -> List[str]:
    """'a; b; hw:c; plan:d' -> özellik listesi."""
    return [x.strip() for x in s.split(";") if x.strip()]


def tool(tid, title, params, **kw):
    return {"id": tid, "title": title, "params": params, **kw}


def G(**over):
    """P.gen() varsayılanlarını değiştirerek."""
    ps = P.gen()
    for q in ps:
        if q["name"] in over:
            q["default"] = over[q["name"]]
    return ps


def data_dir(*sub) -> Path:
    d = contract.STORE_DIR.joinpath(*sub)
    d.mkdir(parents=True, exist_ok=True)
    return d


def now():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def sha256(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def rms(v):
    v = np.asarray(v, float)
    return float(np.sqrt(np.mean(v ** 2))) if v.size else 0.0


def nums(s, sep=r"[,\s;]+") -> List[float]:
    out = []
    for x in re.split(sep, str(s).strip()):
        if x:
            try:
                out.append(float(x))
            except ValueError:
                raise ValueError(f"Sayı bekleniyordu: '{x}'")
    return out


def rows_of(s, ncol=None, minrows=1) -> List[List[float]]:
    """Satır başına 'a,b,c' sayı satırları."""
    rows = [nums(l) for l in str(s).strip().splitlines() if l.strip() and not l.strip().startswith("#")]
    if ncol:
        rows = [r for r in rows if len(r) >= ncol]
    if len(rows) < minrows:
        raise ValueError("Yeterli veri satırı yok.")
    return rows


def peak_freq(v, fs):
    v = np.asarray(v, float) - np.mean(v)
    X = np.abs(np.fft.rfft(v * np.hanning(len(v))))
    k = int(np.argmax(X[1:]) + 1)
    if 1 < k < len(X) - 1:  # parabolik ara değerleme
        a, b, c = np.log(X[k - 1] + 1e-30), np.log(X[k] + 1e-30), np.log(X[k + 1] + 1e-30)
        d = 0.5 * (a - c) / (a - 2 * b + c) if (a - 2 * b + c) != 0 else 0.0
        k = k + d
    return float(k * fs / len(v))


def step_info(t, v, lo=0.1, hi=0.9, band=0.02):
    """Basamak yanıtı: gecikme, yükselme (10-90), aşım %, yerleşme."""
    t = np.asarray(t, float); v = np.asarray(v, float)
    n0 = max(3, len(v) // 20)
    v0 = float(np.median(v[:n0])); vf = float(np.median(v[-n0:]))
    d = vf - v0
    if abs(d) < 1e-12:
        raise ValueError("Basamak bulunamadı (başlangıç = son değer).")
    y = (v - v0) / d
    def first(th):
        i = np.argmax(y >= th)
        if y[i] < th:
            return None
        if i == 0:
            return float(t[0])
        return float(t[i - 1] + (th - y[i - 1]) / (y[i] - y[i - 1]) * (t[i] - t[i - 1]))
    t10, t90, t50 = first(lo), first(hi), first(0.5)
    out = np.where(np.abs(y - 1) > band)[0]
    ts = float(t[min(out[-1] + 1, len(t) - 1)]) if len(out) else float(t[0])
    return {"t10": t10, "t50": t50, "t90": t90, "rise": (t90 - t10) if t10 is not None and t90 is not None else None,
            "overshoot_pct": float(max(0.0, (y.max() - 1) * 100)), "settling": ts, "v0": v0, "vf": vf}


def theil(t, y):
    """Theil–Sen eğimi + Mann–Kendall p."""
    t = np.asarray(t, float); y = np.asarray(y, float)
    sl, ic, lo, hi = sst.theilslopes(y, t)
    tau, p = sst.kendalltau(t, y)
    return {"slope": float(sl), "intercept": float(ic), "lo": float(lo), "hi": float(hi), "tau": float(tau),
            "p": float(p)}


# ----------------------------------------------------------------- güvenli ifade değerlendirici (eval YOK)
_BIN = {ast.Add: lambda a, b: a + b, ast.Sub: lambda a, b: a - b, ast.Mult: lambda a, b: a * b,
        ast.Div: lambda a, b: a / b, ast.Pow: lambda a, b: a ** b, ast.Mod: lambda a, b: a % b}
_FN = {"sqrt": np.sqrt, "sin": np.sin, "cos": np.cos, "tan": np.tan, "exp": np.exp, "log": np.log, "ln": np.log,
       "log10": np.log10, "abs": np.abs, "atan": np.arctan, "min": np.minimum, "max": np.maximum,
       "pow": np.power}
_CONST = {"pi": math.pi, "e": math.e}
_CMP = {ast.Lt: lambda a, b: a < b, ast.LtE: lambda a, b: a <= b, ast.Gt: lambda a, b: a > b,
        ast.GtE: lambda a, b: a >= b, ast.Eq: lambda a, b: a == b, ast.NotEq: lambda a, b: a != b}


def safe_expr(expr: str) -> Callable[..., Any]:
    """İfadeyi AST'ye çevirip yalnız izinli düğümleri değerlendiren fonksiyon döndürür: f(**değişkenler)."""
    try:
        tree = ast.parse(str(expr).strip(), mode="eval")
    except SyntaxError:
        raise ValueError(f"İfade çözümlenemedi: {expr}")

    def ev(n, env):
        if isinstance(n, ast.Expression):
            return ev(n.body, env)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float, bool)):
            return n.value
        if isinstance(n, ast.Name):
            if n.id in env:
                return env[n.id]
            if n.id in _CONST:
                return _CONST[n.id]
            raise ValueError(f"Bilinmeyen değişken: {n.id}")
        if isinstance(n, ast.BinOp) and type(n.op) in _BIN:
            return _BIN[type(n.op)](ev(n.left, env), ev(n.right, env))
        if isinstance(n, ast.UnaryOp):
            if isinstance(n.op, ast.USub):
                return -ev(n.operand, env)
            if isinstance(n.op, ast.UAdd):
                return ev(n.operand, env)
            if isinstance(n.op, ast.Not):
                return not ev(n.operand, env)
        if isinstance(n, ast.BoolOp):
            vals = [ev(x, env) for x in n.values]
            return all(vals) if isinstance(n.op, ast.And) else any(vals)
        if isinstance(n, ast.Compare):
            left = ev(n.left, env)
            for op, c in zip(n.ops, n.comparators):
                right = ev(c, env)
                if type(op) not in _CMP or not _CMP[type(op)](left, right):
                    return False
                left = right
            return True
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in _FN and not n.keywords:
            return _FN[n.func.id](*[ev(a, env) for a in n.args])
        raise ValueError("İfadede izin verilmeyen öğe var.")

    for node in ast.walk(tree):
        if isinstance(node, (ast.Attribute, ast.Subscript, ast.Lambda, ast.Import, ast.comprehension)):
            raise ValueError("İfadede izin verilmeyen öğe var.")
    return lambda **env: ev(tree, env)


# ----------------------------------------------------------------- rapor / SVG
def svg_line(x, ys: Dict[str, Any], title="", w=560, h=240, xl="", yl="") -> str:
    x = np.asarray(x, float)
    if len(x) > 600:
        idx = np.linspace(0, len(x) - 1, 600).astype(int)
    else:
        idx = np.arange(len(x))
    xs = x[idx]
    allv = np.concatenate([np.asarray(v, float)[idx] for v in ys.values()])
    allv = allv[np.isfinite(allv)]
    if not len(allv):
        return ""
    lo, hi = float(allv.min()), float(allv.max())
    if hi == lo:
        hi = lo + 1
    xlo, xhi = float(xs.min()), float(xs.max())
    if xhi == xlo:
        xhi = xlo + 1
    L, T, Rr, B = 48, 22, 10, 30
    sx = lambda a: L + (a - xlo) / (xhi - xlo) * (w - L - Rr)
    sy = lambda a: T + (1 - (a - lo) / (hi - lo)) * (h - T - B)
    cols = ["#1565c0", "#c62828", "#2e7d32", "#ef6c00"]
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" '
           f'style="background:#fff;border:1px solid #ccc">',
           f'<text x="{w / 2}" y="14" text-anchor="middle" font-size="12">{html.escape(title)}</text>',
           f'<rect x="{L}" y="{T}" width="{w - L - Rr}" height="{h - T - B}" fill="none" stroke="#999"/>',
           f'<text x="{L}" y="{h - 8}" font-size="10">{xlo:.4g} {html.escape(xl)}</text>',
           f'<text x="{w - Rr}" y="{h - 8}" text-anchor="end" font-size="10">{xhi:.4g}</text>',
           f'<text x="2" y="{T + 8}" font-size="10">{hi:.4g}</text><text x="2" y="{h - B}" font-size="10">{lo:.4g}</text>']
    for i, (k, v) in enumerate(ys.items()):
        v = np.asarray(v, float)[idx]
        pts = " ".join(f"{sx(a):.1f},{sy(b):.1f}" for a, b in zip(xs, v) if np.isfinite(b))
        out.append(f'<polyline fill="none" stroke="{cols[i % 4]}" stroke-width="1.2" points="{pts}"/>')
    return "".join(out) + "</svg>"


def html_table(cols, rows) -> str:
    th = "".join(f"<th>{html.escape(str(c))}</th>" for c in cols)
    tr = "".join("<tr>" + "".join(f"<td>{html.escape(str(c))}</td>" for c in r) + "</tr>" for r in rows)
    return f"<table><tr>{th}</tr>{tr}</table>"


CSS = ("body{font-family:Arial,sans-serif;max-width:900px;margin:24px auto;color:#222}"
       "table{border-collapse:collapse;margin:8px 0}td,th{border:1px solid #bbb;padding:3px 8px;font-size:13px}"
       "th{background:#eee}h1{font-size:22px}h2{font-size:16px;border-bottom:1px solid #ccc}")


def write_html(sub: str, name: str, title: str, body: str) -> Path:
    """data/suite/<sub>/<ad>.html yazar (yalnızca güvenli dosya adı)."""
    safe = re.sub(r"[^A-Za-z0-9_\-]", "_", name)[:60] or "rapor"
    p = data_dir(sub) / f"{safe}.html"
    p.write_text(f"<!doctype html><meta charset=utf-8><title>{html.escape(title)}</title><style>{CSS}</style>"
                 f"<h1>{html.escape(title)}</h1><p><small>{now()}</small></p>{body}", "utf-8")
    return p


def safe_name(s, default="x") -> str:
    return re.sub(r"[^A-Za-z0-9_\-]", "_", str(s or default))[:60] or default


def dump(o) -> str:
    return json.dumps(contract._clean(o), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
