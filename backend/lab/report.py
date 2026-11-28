"""
GÖK SENSORLAB - Kalibrasyon Raporu (akademik biçim, HTML; tarayıcıdan PDF olarak yazdırılabilir)
Grafikler satır içi SVG'dir (dış bağımlılık yok). Bu rapor bir akreditasyon belgesi DEĞİLDİR.
"""

import html
from typing import Dict, Any, List

import numpy as np

from backend.lab.sensorcal import evaluate


def _fmt(x, nd=6):
    if x is None:
        return "—"
    return f"{x:.{nd}g}"


def _scatter_svg(xs, ys, fx, fy, xlabel, ylabel, title, w=560, h=300, zero_line=False) -> str:
    pad_l, pad_r, pad_t, pad_b = 62, 14, 26, 44
    xs = np.asarray(xs, float); ys = np.asarray(ys, float)
    allx = np.concatenate([xs, fx]) if len(fx) else xs
    ally = np.concatenate([ys, fy]) if len(fy) else ys
    if zero_line:
        ally = np.concatenate([ally, [0.0]])
    x0, x1 = float(allx.min()), float(allx.max())
    y0, y1 = float(ally.min()), float(ally.max())
    if x1 == x0: x1 = x0 + 1
    if y1 == y0: y1 = y0 + 1
    dy = (y1 - y0) * 0.08
    y0 -= dy; y1 += dy
    sx = lambda x: pad_l + (x - x0) / (x1 - x0) * (w - pad_l - pad_r)
    sy = lambda y: h - pad_b - (y - y0) / (y1 - y0) * (h - pad_t - pad_b)
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" role="img" aria-label="{html.escape(title)}" class="fig">',
           f'<rect width="{w}" height="{h}" fill="#fff"/>',
           f'<text x="{w/2}" y="16" text-anchor="middle" font-size="12" font-weight="600">{html.escape(title)}</text>']
    for i in range(5):
        gx = x0 + (x1 - x0) * i / 4; gy = y0 + (y1 - y0) * i / 4
        out.append(f'<line x1="{sx(gx):.1f}" y1="{pad_t}" x2="{sx(gx):.1f}" y2="{h-pad_b}" stroke="#e5e7eb"/>')
        out.append(f'<line x1="{pad_l}" y1="{sy(gy):.1f}" x2="{w-pad_r}" y2="{sy(gy):.1f}" stroke="#e5e7eb"/>')
        out.append(f'<text x="{sx(gx):.1f}" y="{h-pad_b+14}" text-anchor="middle" font-size="10" fill="#374151">{gx:.4g}</text>')
        out.append(f'<text x="{pad_l-6}" y="{sy(gy)+3:.1f}" text-anchor="end" font-size="10" fill="#374151">{gy:.4g}</text>')
    if zero_line:
        out.append(f'<line x1="{pad_l}" y1="{sy(0):.1f}" x2="{w-pad_r}" y2="{sy(0):.1f}" stroke="#6b7280" stroke-dasharray="4 3"/>')
    if len(fx):
        order = np.argsort(fx)
        pts = " ".join(f"{sx(fx[i]):.1f},{sy(fy[i]):.1f}" for i in order)
        out.append(f'<polyline points="{pts}" fill="none" stroke="#b91c1c" stroke-width="1.6"/>')
    for x, y in zip(xs, ys):
        out.append(f'<circle cx="{sx(x):.1f}" cy="{sy(y):.1f}" r="3.4" fill="#1d4ed8"/>')
    out.append(f'<text x="{w/2}" y="{h-6}" text-anchor="middle" font-size="11">{html.escape(xlabel)}</text>')
    out.append(f'<text transform="translate(14 {h/2}) rotate(-90)" text-anchor="middle" font-size="11">{html.escape(ylabel)}</text>')
    out.append("</svg>")
    return "".join(out)


def calibration_report_html(rec: Dict[str, Any]) -> str:
    fit = rec["fit"]
    pts: List[Dict[str, float]] = rec["points"]
    xs = np.array([p["x"] for p in pts]); ys = np.array([p["y"] for p in pts])
    gx = np.linspace(xs.min(), xs.max(), 120)
    gy = evaluate(rec["coefficients"], gx)
    fig1 = _scatter_svg(xs, ys, gx, gy, f"Ham ölçüm x [{rec['unit_in']}]", f"Referans y [{rec['unit_out']}]",
                        "Şekil 1 — Kalibrasyon eğrisi ve ölçüm noktaları")
    fig2 = _scatter_svg(xs, np.array(fit["residuals"]), [], [], f"Ham ölçüm x [{rec['unit_in']}]",
                        f"Artık [{rec['unit_out']}]", "Şekil 2 — Artıklar (referans − model)", zero_line=True)
    se = fit.get("coefficient_std_errors")
    rows = ""
    for k, c in enumerate(rec["coefficients"]):
        role = {0: "ofset", 1: "kazanç"}.get(k, f"{k}. derece")
        rows += (f"<tr><td>c<sub>{k}</sub></td><td>{role}</td><td class=num>{_fmt(c, 8)}</td>"
                 f"<td class=num>{_fmt(se[k], 4) if se else '—'}</td>"
                 f"<td>{html.escape(rec['unit_out'])}{'' if k == 0 else '/' + html.escape(rec['unit_in']) + ('' if k == 1 else '^' + str(k))}</td></tr>")
    prow = "".join(f"<tr><td class=num>{i+1}</td><td class=num>{_fmt(p['x'], 7)}</td><td class=num>{_fmt(p['y'], 7)}</td>"
                   f"<td class=num>{_fmt(fit['fitted'][i], 7)}</td><td class=num>{_fmt(fit['residuals'][i], 4)}</td></tr>"
                   for i, p in enumerate(pts))
    poly = " + ".join([f"{_fmt(c,5)}" + (f"·x" if k == 1 else f"·x<sup>{k}</sup>" if k > 1 else "")
                       for k, c in enumerate(rec["coefficients"])])
    eu = fit.get("expanded_uncertainty_95")
    esc = html.escape
    return f"""<!DOCTYPE html>
<html lang="tr"><head><meta charset="utf-8"><title>Kalibrasyon Raporu — {esc(rec['sensor_id'])}</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
 body{{font-family:Georgia,'Times New Roman',serif;color:#111;max-width:820px;margin:24px auto;padding:0 16px;line-height:1.5}}
 h1{{font-size:22px;margin:0 0 4px}} h2{{font-size:16px;margin:22px 0 6px;border-bottom:1px solid #999;padding-bottom:2px}}
 .meta{{color:#444;font-size:13px}} table{{border-collapse:collapse;width:100%;font-size:13px;margin:8px 0}}
 th,td{{border:1px solid #bbb;padding:4px 8px;text-align:left}} th{{background:#f1f5f9}} td.num{{text-align:right;font-family:Menlo,Consolas,monospace}}
 .fig{{width:100%;height:auto;border:1px solid #ddd;margin:6px 0}} .note{{background:#fffbeb;border-left:4px solid #d97706;padding:8px 12px;font-size:13px}}
 .eq{{font-family:Menlo,Consolas,monospace;background:#f8fafc;padding:6px 10px;border:1px solid #e2e8f0;overflow-x:auto}}
 button.print{{float:right}} @media print{{button.print{{display:none}} body{{margin:0}} h2{{break-after:avoid}} .fig{{break-inside:avoid}}}}
</style></head><body>
<button class="print" onclick="window.print()">Yazdır / PDF olarak kaydet</button>
<h1>Sensör Kalibrasyon Raporu</h1>
<div class="meta">Sensör: <b>{esc(rec.get('name') or rec['sensor_id'])}</b> ({esc(rec['sensor_id'])}) · Tarih: {esc(rec.get('created',''))} ·
Üreten yazılım: GÖK SENSORLAB · Veri kaynağı: {esc(rec.get('data_source','kullanıcı girişi / canlı kanal ortalaması'))}</div>

<h2>1. Amaç</h2>
<p>{esc(rec['unit_in'])} cinsinden ham çıkış veren sensörün, {esc(rec['unit_out'])} cinsinden referans değerlere göre
ofset, kazanç ve doğrusallık özelliklerinin belirlenmesi ve kalibrasyon katsayılarının kayıt altına alınması.</p>

<h2>2. Yöntem</h2>
<p>{fit['n_points']} kalibrasyon noktasında referans değer y ile sensör ham çıkışı x eşlenmiştir. Model,
derece {fit['degree']} polinomdur ve en küçük kareler yöntemiyle uydurulmuştur:</p>
<div class="eq">y = {poly}</div>
<p>Uyum iyiliği determinasyon katsayısı R², artık RMS (RMSE) ve en büyük mutlak artığın tam ölçeğe oranı
(doğrusallık hatası) ile değerlendirilmiştir. Katsayı standart hataları artıkların varyansı ve
(XᵀX)⁻¹ matrisinden hesaplanmıştır.{f" Referans standart belirsizliği olarak {_fmt(fit['ref_uncertainty'],4)} {esc(rec['unit_out'])} girilmiştir." if fit.get('ref_uncertainty') else ""}</p>

<h2>3. Katsayılar</h2>
<table><tr><th>Terim</th><th>Anlam</th><th>Değer</th><th>Std. hata</th><th>Birim</th></tr>{rows}</table>

<h2>4. Uyum ve doğrusallık</h2>
<table>
<tr><th>R²</th><td class=num>{_fmt(fit['r_squared'], 8)}</td><th>RMSE</th><td class=num>{_fmt(fit['rmse'], 4)} {esc(rec['unit_out'])}</td></tr>
<tr><th>En büyük |artık|</th><td class=num>{_fmt(fit['max_abs_residual'], 4)} {esc(rec['unit_out'])}</td><th>Doğrusallık hatası</th><td class=num>{_fmt(fit['linearity_error_pct_fs'], 4)} %FS</td></tr>
<tr><th>Serbestlik derecesi</th><td class=num>{fit['dof']}</td><th>Tam ölçek aralığı</th><td class=num>{_fmt(fit['full_scale_span'], 5)} {esc(rec['unit_out'])}</td></tr>
</table>
{fig1}{fig2}

<h2>5. Belirsizlik tahmini</h2>
<p>Aralık ortasında %95 kapsama için genişletilmiş belirsizlik (k = {_fmt(fit.get('coverage_factor_95'),4)}, t-dağılımı):
<b>U ≈ ± {_fmt(eu, 4)} {esc(rec['unit_out'])}</b>.</p>
<div class="note">{esc(fit.get('uncertainty_note',''))} Bu değer bir <b>tahmindir</b>; akredite bir kalibrasyon belirsizlik bütçesi değildir.</div>

<h2>6. Ölçüm noktaları</h2>
<table><tr><th>#</th><th>x ({esc(rec['unit_in'])})</th><th>y ref ({esc(rec['unit_out'])})</th><th>Model</th><th>Artık</th></tr>{prow}</table>

<h2>7. Sınırlamalar</h2>
<ul><li>Sıcaklık, histerezis, zamansal kayma ve tekrarlanabilirlik bu raporda ele alınmamıştır.</li>
<li>Katsayılar yalnızca kalibre edilen aralıkta ({_fmt(xs.min(),5)} … {_fmt(xs.max(),5)} {esc(rec['unit_in'])}) geçerlidir; dışına ekstrapolasyon önerilmez.</li>
<li>{'Veriler SANAL donanımdan üretilmiştir; gerçek bir sensörü temsil etmez.' if rec.get('simulated') else 'Referans cihazın izlenebilirliği kullanıcı sorumluluğundadır.'}</li></ul>
{('<h2>8. Notlar</h2><p>' + esc(rec['notes']) + '</p>') if rec.get('notes') else ''}
</body></html>"""
