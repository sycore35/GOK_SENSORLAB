"""65 — Anomaly Detection & Machine Learning Lab (yalnız numpy/scipy; scikit-learn kurulu değil)."""
import math

import numpy as np
from scipy.stats import rankdata

from backend.suite.contract import P, R
from backend.suite.modules import _feat

MODULE = {
    "id": 65, "slug": "ml", "name": "Anomaly Detection & Machine Learning Lab", "tr": "Makine öğrenmesi laboratuvarı",
    "category": "ai",
    "summary": "Sinyal özellikleriyle anomali tespiti, kümeleme, PCA, sınıflandırma, değerlendirme ve model sürümleme (numpy).",
    "features": ["Isolation Forest", "plan:One-Class SVM", "Local Outlier Factor", "DBSCAN", "K-Means", "PCA",
                 "plan:Autoencoder", "plan:Random Forest", "plan:Gradient Boosting", "plan:Support Vector Machine",
                 "plan:Neural Networks", "plan:LSTM", "plan:CNN", "Dataset Preparation", "Feature Extraction",
                 "Feature Selection", "Training/Test Split", "Model Training", "Model Evaluation", "Confusion Matrix",
                 "Precision", "Recall", "F1 Score", "ROC-AUC", "Model Comparison", "Training History",
                 "Model Versioning", "Model Export", "Inference Testing"],
    "tools": [
        {"id": "dataset", "title": "Veri seti, özellik çıkarımı ve seçimi",
         "params": [P.text("classes", "Sınıflar", "sine,square,triangle,white,pulse,impact"),
                    P.int("n_per_class", "Sınıf başına örnek", 20, 4, 100), P.num("test_frac", "Test oranı", 0.3, 0.1, 0.5),
                    P.int("seed", "Tohum", 0, 0, 10 ** 6)]},
        {"id": "anomaly", "title": "Anomali tespiti",
         "params": [P.sel("method", "Yöntem", [("iforest", "Isolation Forest"), ("lof", "Local Outlier Factor"),
                                                ("dbscan", "DBSCAN"), ("pca", "PCA geri çatım hatası")], "iforest"),
                    P.int("n_normal", "Normal pencere", 90, 20, 300), P.int("n_anom", "Anormal pencere", 10, 2, 60),
                    P.int("seed", "Tohum", 0, 0, 10 ** 6)]},
        {"id": "cluster", "title": "Kümeleme ve PCA",
         "params": [P.sel("algo", "Algoritma", [("kmeans", "K-Means"), ("dbscan", "DBSCAN")], "kmeans"),
                    P.int("k", "Küme sayısı", 2, 2, 8), P.text("classes", "Sınıflar", "sine,white"),
                    P.int("n_per_class", "Sınıf başına örnek", 30, 4, 100), P.int("seed", "Tohum", 0, 0, 10 ** 6)]},
        {"id": "train", "title": "Model eğitimi, değerlendirme ve sürümleme", "mutates": True,
         "params": [P.sel("model", "Model", [("all", "Karşılaştır (hepsi)"), ("knn", "k-NN"),
                                              ("centroid", "En yakın merkez"), ("logreg", "Lojistik regresyon")], "all"),
                    P.text("classes", "Sınıflar", "sine,square,triangle,white,pulse,impact"),
                    P.int("n_per_class", "Sınıf başına örnek", 25, 4, 100), P.num("test_frac", "Test oranı", 0.3, 0.1, 0.5),
                    P.int("k", "k (k-NN)", 5, 1, 25), P.int("epochs", "Epoch", 150, 10, 1000),
                    P.int("seed", "Tohum", 0, 0, 10 ** 6)]},
        {"id": "infer", "title": "Çıkarım testi (kayıtlı model)",
         "params": [P.source(default="gen:square"), *P.gen(), P.text("version", "Model sürümü (boş = son)", "")]},
    ],
}


# ------------------------------------------------------------------ algoritmalar
def standardize(X, mu=None, sd=None):
    mu = X.mean(0) if mu is None else mu
    sd = (X.std(0) if sd is None else sd); sd = np.where(sd < 1e-12, 1.0, sd)
    return (X - mu) / sd, mu, sd


def pca(X, n=2):
    Xc = X - X.mean(0); U, S, Vt = np.linalg.svd(Xc, full_matrices=False)
    var = S ** 2 / max(len(X) - 1, 1)
    return Xc @ Vt[:n].T, Vt[:n], var / var.sum()


def kmeans(X, k, seed=0, iters=100):
    rng = np.random.default_rng(seed)
    C = [X[rng.integers(len(X))]]
    for _ in range(k - 1):                      # k-means++
        d2 = np.min([((X - c) ** 2).sum(1) for c in C], axis=0)
        C.append(X[rng.choice(len(X), p=d2 / d2.sum())] if d2.sum() > 0 else X[rng.integers(len(X))])
    C = np.array(C); lab = np.zeros(len(X), int)
    for _ in range(iters):
        lab = np.argmin(((X[:, None] - C[None]) ** 2).sum(2), 1)
        newC = np.array([X[lab == j].mean(0) if np.any(lab == j) else C[j] for j in range(k)])
        if np.allclose(newC, C):
            break
        C = newC
    return lab, C, float(((X - C[lab]) ** 2).sum())


def dbscan(X, eps, min_pts=4):
    D = np.sqrt(((X[:, None] - X[None]) ** 2).sum(2)); nb = [np.where(D[i] <= eps)[0] for i in range(len(X))]
    lab = -np.ones(len(X), int); c = 0
    for i in range(len(X)):
        if lab[i] != -1 or len(nb[i]) < min_pts:
            continue
        lab[i] = c; stack = list(nb[i])
        while stack:
            j = stack.pop()
            if lab[j] == -1:
                lab[j] = c
                if len(nb[j]) >= min_pts:
                    stack.extend(nb[j])
        c += 1
    return lab


def _c(n):
    return 0.0 if n <= 1 else 2 * (math.log(n - 1) + 0.5772156649) - 2 * (n - 1) / n


def iforest_scores(X, n_trees=50, psi=128, seed=0):
    rng = np.random.default_rng(seed); psi = min(psi, len(X)); lim = int(math.ceil(math.log2(psi)))

    def build(S, d):
        if d >= lim or len(S) <= 1:
            return len(S)
        q = int(rng.integers(S.shape[1])); lo, hi = S[:, q].min(), S[:, q].max()
        if hi <= lo:
            return len(S)
        sp = rng.uniform(lo, hi)
        return (q, sp, build(S[S[:, q] < sp], d + 1), build(S[S[:, q] >= sp], d + 1))

    def path(x, t, d=0):
        while isinstance(t, tuple):
            t = t[2] if x[t[0]] < t[1] else t[3]; d += 1
        return d + _c(t)
    trees = [build(X[rng.choice(len(X), psi, replace=False)], 0) for _ in range(n_trees)]
    h = np.array([np.mean([path(x, t) for t in trees]) for x in X])
    return 2 ** (-h / _c(psi))


def lof_scores(X, k=10):
    D = np.sqrt(((X[:, None] - X[None]) ** 2).sum(2)); np.fill_diagonal(D, np.inf)
    k = min(k, len(X) - 1); nn = np.argsort(D, 1)[:, :k]; kd = np.take_along_axis(D, nn[:, -1:], 1)[:, 0]
    reach = np.maximum(np.take_along_axis(D, nn, 1), kd[nn]); lrd = 1 / (reach.mean(1) + 1e-12)
    return lrd[nn].mean(1) / lrd


def auc(score, y):
    """İkili ROC-AUC (y=1 pozitif); Mann-Whitney."""
    y = np.asarray(y).astype(bool); n1, n0 = y.sum(), (~y).sum()
    if n1 == 0 or n0 == 0:
        return float("nan")
    r = rankdata(score)
    return float((r[y].sum() - n1 * (n1 + 1) / 2) / (n1 * n0))


def softmax(Z):
    Z = Z - Z.max(1, keepdims=True); E = np.exp(Z)
    return E / E.sum(1, keepdims=True)


def fit(model, X, y, nc, k=5, epochs=150, seed=0):
    Xs, mu, sd = standardize(X); m = {"model": model, "mu": mu.tolist(), "sd": sd.tolist(), "nc": nc, "history": []}
    if model == "knn":
        m.update(X=Xs.tolist(), y=y.tolist(), k=int(k))
    elif model == "centroid":
        m["C"] = np.array([Xs[y == c].mean(0) for c in range(nc)]).tolist()
    else:
        W = np.zeros((Xs.shape[1] + 1, nc)); A = np.c_[Xs, np.ones(len(Xs))]; Y = np.eye(nc)[y]
        for e in range(int(epochs)):
            Pm = softmax(A @ W); loss = -np.mean(np.log(Pm[np.arange(len(y)), y] + 1e-12))
            m["history"].append([e + 1, float(loss), float(np.mean(Pm.argmax(1) == y))])
            W -= 0.5 * (A.T @ (Pm - Y) / len(y) + 1e-3 * W)
        m["W"] = W.tolist()
    return m


def predict_proba(m, X):
    Xs = (np.asarray(X, float) - np.array(m["mu"])) / np.array(m["sd"]); nc = m["nc"]
    if m["model"] == "knn":
        Xt, yt = np.array(m["X"]), np.array(m["y"]); out = np.full((len(Xs), nc), 1e-3)
        for i, x in enumerate(Xs):
            for j in np.argsort(((Xt - x) ** 2).sum(1))[:m["k"]]:
                out[i, yt[j]] += 1
        return out / out.sum(1, keepdims=True)
    if m["model"] == "centroid":
        return softmax(-((Xs[:, None] - np.array(m["C"])[None]) ** 2).sum(2))
    return softmax(np.c_[Xs, np.ones(len(Xs))] @ np.array(m["W"]))


def evaluate(proba, y, nc):
    pred = proba.argmax(1); cm = np.zeros((nc, nc), int)
    for t, p_ in zip(y, pred):
        cm[t, p_] += 1
    tp = np.diag(cm).astype(float); prec = tp / np.maximum(cm.sum(0), 1); rec = tp / np.maximum(cm.sum(1), 1)
    f1 = 2 * prec * rec / np.maximum(prec + rec, 1e-12)
    aucs = [auc(proba[:, c], y == c) for c in range(nc) if (y == c).any() and (y != c).any()]
    return {"cm": cm, "prec": prec, "rec": rec, "f1": f1, "acc": float(tp.sum() / len(y)),
            "auc": float(np.mean(aucs)) if aucs else float("nan")}


def split(X, y, frac, seed):
    idx = np.random.default_rng(seed).permutation(len(X)); nt = int(len(X) * frac)
    return X[idx[nt:]], y[idx[nt:]], X[idx[:nt]], y[idx[:nt]]


def anova_f(X, y):
    out = []
    for j in range(X.shape[1]):
        g = [X[y == c, j] for c in np.unique(y)]
        out.append(float(__import__("scipy.stats", fromlist=["f_oneway"]).f_oneway(*g)[0]) if len(g) > 1 else 0.0)
    return np.nan_to_num(np.array(out), nan=0.0, posinf=1e9)


def _classes(txt):
    cl = [c.strip() for c in str(txt).split(",") if c.strip()]
    bad = [c for c in cl if c not in _feat.CLASSES]
    if bad or len(cl) < 2:
        raise ValueError(f"Geçerli en az 2 sınıf girin ({', '.join(_feat.CLASSES)}). Hatalı: {bad}")
    return cl


# ------------------------------------------------------------------ araçlar
def run(tool, p, ctx):
    if tool == "dataset":
        cl = _classes(p["classes"]); X, y = _feat.make_dataset(cl, p["n_per_class"], p["seed"])
        F = anova_f(X, y); Xtr, ytr, Xte, yte = split(X, y, p["test_frac"], p["seed"])
        order = np.argsort(F)[::-1]
        return R.result(
            kpis=[R.kpi("Örnek", len(X)), R.kpi("Özellik", X.shape[1]), R.kpi("Eğitim / Test", f"{len(Xtr)} / {len(Xte)}"),
                  R.kpi("En iyi özellik", _feat.ML_FEATURES[order[0]])],
            charts=[R.bar("Özellik seçimi (ANOVA F)", [_feat.ML_FEATURES[i] for i in order], np.log10(F[order] + 1), "", "log10(F+1)")],
            tables=[R.table("Özellik sıralaması", ["Özellik", "F"], [[_feat.ML_FEATURES[i], float(F[i])] for i in order]),
                    R.table("Örnek satırlar", ["Sınıf", *_feat.ML_FEATURES], [[cl[y[i]], *X[i].round(4).tolist()] for i in range(0, len(X), max(len(X) // 8, 1))])],
            notes=["Sentetik, tohumlu etiketli veri (simüle)."], data={"F": F.tolist()}, simulated=True)
    if tool == "anomaly":
        rng = np.random.default_rng(p["seed"]); nn, na = int(p["n_normal"]), int(p["n_anom"])
        Xn, _ = _feat.make_dataset(["rotating"], nn, p["seed"]); Xa, _ = _feat.make_dataset(["impact"], na, p["seed"] + 1)
        X = np.r_[Xn, Xa]; y = np.r_[np.zeros(nn), np.ones(na)]; Z, _, _ = standardize(X); m = p["method"]
        if m == "iforest":
            sc = iforest_scores(Z, seed=p["seed"])
        elif m == "lof":
            sc = lof_scores(Z)
        elif m == "pca":
            _, V, _ = pca(Z, 3); sc = np.linalg.norm((Z - Z.mean(0)) - (Z - Z.mean(0)) @ V.T @ V, axis=1)
        else:
            D = np.sqrt(((Z[:, None] - Z[None]) ** 2).sum(2)); np.fill_diagonal(D, np.inf)
            eps = float(np.percentile(np.sort(D, 1)[:, 3], 90)); sc = (dbscan(Z, eps) == -1).astype(float) + 1e-6 * np.sort(D, 1)[:, 3]
        thr = np.sort(sc)[::-1][na - 1]; flag = sc >= thr
        return R.result(
            kpis=[R.kpi("ROC-AUC", auc(sc, y)), R.kpi("Yakalanan anomali", f"{int((flag & (y == 1)).sum())}/{na}"),
                  R.kpi("Yanlış alarm", int((flag & (y == 0)).sum()))],
            charts=[R.line("Anomali skoru", np.arange(len(sc)), {"skor": sc}, "Pencere (son kısım anormal)", "skor", kind="bar")],
            notes=["Normal: 'rotating' pencereleri; anormal: 'impact' pencereleri (sentetik). Eşik = anormal sayısı kadar en yüksek skor."],
            data={"auc": auc(sc, y)}, simulated=True)
    if tool == "cluster":
        cl = _classes(p["classes"]); X, y = _feat.make_dataset(cl, p["n_per_class"], p["seed"]); Z, _, _ = standardize(X)
        if p["algo"] == "kmeans":
            lab, _, inertia = kmeans(Z, int(p["k"]), p["seed"]); extra = R.kpi("Atalet", inertia)
        else:
            D = np.sqrt(((Z[:, None] - Z[None]) ** 2).sum(2)); np.fill_diagonal(D, np.inf)
            lab = dbscan(Z, float(np.percentile(np.sort(D, 1)[:, 3], 80)), 4); extra = R.kpi("Gürültü noktası", int((lab == -1).sum()))
        pur = sum(np.bincount(y[lab == c]).max() for c in np.unique(lab) if c >= 0 and (lab == c).any()) / len(y)
        T, _, ratio = pca(Z, 2)
        ser = {f"küme {c}": np.where(lab == c, T[:, 1], np.nan) for c in np.unique(lab)}
        return R.result(
            kpis=[R.kpi("Küme", int(len(set(lab[lab >= 0].tolist())))), R.kpi("Saflık", float(pur)), extra,
                  R.kpi("PCA açıklanan varyans (2 bileşen)", float(ratio[:2].sum() * 100), "%")],
            charts=[R.line("PCA (PC1-PC2)", T[:, 0], ser, "PC1", "PC2", kind="scatter")],
            notes=["Sentetik veri (simüle)."], data={"labels": lab.tolist()}, simulated=True)
    if tool == "train":
        cl = _classes(p["classes"]); nc = len(cl); X, y = _feat.make_dataset(cl, p["n_per_class"], p["seed"])
        Xtr, ytr, Xte, yte = split(X, y, p["test_frac"], p["seed"])
        names = ["knn", "centroid", "logreg"] if p["model"] == "all" else [p["model"]]
        res = {}
        for n in names:
            m = fit(n, Xtr, ytr, nc, p["k"], p["epochs"], p["seed"]); res[n] = (m, evaluate(predict_proba(m, Xte), yte, nc))
        best = max(res, key=lambda n: (res[n][1]["f1"].mean(), res[n][1]["acc"]))
        m, ev = res[best]; m["classes"] = cl
        rec = ctx.store("ml_models").add({"name": best, "version": len(ctx.store("ml_models").all()) + 1,
                                          "accuracy": ev["acc"], "model": m})
        charts = []
        if m["history"]:
            h = np.array(m["history"]); charts.append(R.line("Eğitim geçmişi (kayıp)", h[:, 0], {"kayıp": h[:, 1], "doğruluk": h[:, 2]}, "Epoch", ""))
        return R.result(
            kpis=[R.kpi("En iyi model", best), R.kpi("Doğruluk", ev["acc"] * 100, "%"), R.kpi("Makro F1", float(ev["f1"].mean())),
                  R.kpi("ROC-AUC (OvR)", ev["auc"]), R.kpi("Sürüm", rec["version"])],
            charts=charts,
            tables=[R.table("Model karşılaştırma", ["Model", "Doğruluk", "Makro F1", "ROC-AUC"],
                            [[n, r[1]["acc"], float(r[1]["f1"].mean()), r[1]["auc"]] for n, r in res.items()]),
                    R.table("Karışıklık matrisi (satır=gerçek)", ["", *cl], [[cl[i], *ev["cm"][i].tolist()] for i in range(nc)]),
                    R.table("Sınıf metrikleri", ["Sınıf", "Precision", "Recall", "F1"],
                            [[cl[i], float(ev["prec"][i]), float(ev["rec"][i]), float(ev["f1"][i])] for i in range(nc)])],
            notes=[f"Model '{best}' sürüm {rec['version']} olarak kaydedildi (id {rec['id']}). Dışa aktarım: data.model (JSON)."],
            data={"model": m, "id": rec["id"], "accuracy": ev["acc"]}, simulated=True)
    if tool == "infer":
        s = ctx.signal(p); rows = ctx.store("ml_models").all(); ver = str(p["version"]).strip()
        rec = next((r for r in rows if str(r.get("version")) == ver or r.get("id") == ver), None) if ver else (rows[-1] if rows else None)
        notes = []
        if rec is None:
            if ver:
                raise ValueError(f"Model sürümü bulunamadı: {ver}")
            cl = list(_feat.CLASSES)[:6]; X, y = _feat.make_dataset(cl, 20, 0); m = fit("centroid", X, y, len(cl)); m["classes"] = cl
            notes.append("Kayıtlı model yok: geçici En yakın merkez modeli eğitildi.")
        else:
            m = rec["model"]
        pr = predict_proba(m, _feat.vector(_feat.features(s["v"], s["fs"]))[None])[0]; cl = m["classes"]; j = int(pr.argmax())
        return R.result(kpis=[R.kpi("Tahmin", cl[j]), R.kpi("Olasılık", float(pr[j] * 100), "%")],
                        charts=[R.bar("Sınıf olasılıkları", cl, pr)], notes=notes, simulated=s["simulated"])
    raise KeyError(tool)
