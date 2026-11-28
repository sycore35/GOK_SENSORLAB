# Gelişmiş analiz modülleri — geliştirici notları

Gelişmiş analiz menüsündeki 70 modülün her biri `backend/suite/modules/mNN_<slug>.py` (NN iki haneli, ör. `m07_conditioning.py`).
Sözleşme: `backend/suite/contract.py` (P = parametreler, R = sonuçlar, Ctx = bağlam, Store = JSON depo).
İyi bir başlangıç örneği: `backend/suite/modules/m22_fft.py`.

## Kurallar
1. `MODULE` sözlüğü: `id, slug, name (İngilizce katalog adı), tr (Türkçe ad), category, summary (Türkçe, 1 cümle), features, tools`, opsiyonel `view`.
   Kategori anahtarları: overview, hardware, daq, live, signal, engineering, metrology, automation, data, ai, integrations, labmgmt.
2. `features`: modülün özellik listesi. Her özellik durumuna göre etiketlenir:
   - düz metin = uygulandı ve modülün bir aracıyla çalıştırılabilir;
   - `"hw:..."` = fiziksel donanım / üretici SDK / dış servis gerektirir (NI-DAQ, PicoScope, PTP, GPS, kamera, OPC UA sunucusu, PyTorch vb. kurulu değilse). Arayüz/sürücü iskeleti vardır ama donanımsız doğrulanamaz;
   - `"plan:..."` = henüz uygulanmadı.
3. `tools`: 2–5 araç. Her aracın `params` listesi `P.*` ile tanımlanır; her parametrenin bir varsayılanı vardır ve araç varsayılanlarla hatasız çalışır (testler bunu her araç için denetler). Veri değiştiren araçlar `"mutates": True`, menü alt grubu olanlar `"group": "<ad>"` taşır (2: project/experiment, 70: remote/users/equipment/security).
4. Sinyal kullanan araçlar `P.source()` + `*P.gen()` parametrelerini alır, veriyi `ctx.signal(p)` ile okur (canlı kanal veya sentetik). Sentetik türler: `backend/suite/signals.py` KINDS. İki kanal: `P.source("source2", ..., "gen:...")` + `ctx.signal(p, "source2")`.
5. Canlı motor: `ctx.engine` (backend/lab/engine.py LabEngine: channel_list, channel_data, channel_fs, hardware, trigger_status, snapshot...). Ortak kod: `backend/lab/dsp.py`, `sensorcal.py`, `trigger.py`, `fusion.py`, `experiments.py`, `exportx.py`, `report.py`, `hardware.py`, `virtual.py`.
6. Başka bir modülü çağırmak: `ctx.call("fft", "spectrum", {...})`. Kalıcı kayıt: `ctx.store("<ad>")` (add/all/get/update/delete).
7. `run(tool, p, ctx)` → `R.result(kpis=[R.kpi(...)], charts=[R.line|R.bar|R.heatmap], tables=[R.table], notes=[str], simulated=bool)`. Bilinmeyen araçta `raise KeyError(tool)`. Kullanıcı hatasında `ValueError("Türkçe mesaj")`.
8. Hesaplar numpy/scipy ile yapılır; sentetik sinyalden üretilen sonuçlar `simulated=True` ile işaretlenir.
9. Ortak altyapı dosyaları (contract, registry, categories, api, signals) modüllerden bağımsız tutulur; modüle özel yardımcı kod `backend/suite/modules/_<ad>.py` dosyasına konur (alt çizgiyle başlayan dosyalar modül sayılmaz).
10. Her modülün en az bir sayısal doğruluk testi vardır (`tests/test_modules_*.py`); ortak `env` fixture'ı `tests/test_suite.py` içindedir.
11. `python -m pytest -q` geçmelidir; her araç varsayılan parametrelerle 1 s'nin altında çalışır.
12. Arayüz metinleri Türkçe yazılır (İngilizce sözlük: `frontend/js/i18n_en.json`); özellik adları İngilizce katalog adlarıdır.
