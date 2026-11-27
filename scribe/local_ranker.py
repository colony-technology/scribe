"""Portable local stylometric + optional scikit-learn TF-IDF candidate pre-ranker."""
import glob
import os
import pickle
import re
import statistics

from . import factdiff, lint


def stylometry(text: str) -> dict:
    sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text.strip()) if len(s.split()) >= 2]
    lens = [len(s.split()) for s in sents] or [15]
    mean_l = statistics.mean(lens)
    sd_l = statistics.stdev(lens) if len(lens) > 1 else 0.0
    cv = sd_l / max(mean_l, 1.0)
    short_r = sum(1 for x in lens if x <= 12) / len(lens)
    long_r = sum(1 for x in lens if x >= 26) / len(lens)
    words = re.findall(r"[a-z']+", text.lower().replace("\u2019", "'"))
    nw = max(len(words), 1)
    participle_rate = len(re.findall(r",\s+[a-z]+ing\b", text.lower())) / max(len(sents), 1)
    contraction_rate = len(re.findall(r"\b[a-z]+'(?:t|s|re|ve|ll|d|m)\b", text.lower().replace("\u2019", "'"))) / nw
    first_person_rate = sum(1 for w in words if w in ("i", "we", "our", "my", "us")) / nw
    spoken_join = sum(1 for s in sents if re.search(r",\s+(and|but|so|because)\b", s, re.I)) / max(len(sents), 1)
    monotone_runs = sum(1 for i in range(max(0, len(lens) - 2)) if max(lens[i : i + 3]) - min(lens[i : i + 3]) <= 3)
    return {
        "words": len(words),
        "sentences": len(sents),
        "mean_sent_words": round(mean_l, 1),
        "burstiness_cv": round(cv, 3),
        "short_sent_pct": round(100 * short_r, 1),
        "long_sent_pct": round(100 * long_r, 1),
        "spoken_join_pct": round(100 * spoken_join, 1),
        "participle_rate": round(participle_rate, 3),
        "contraction_rate": round(contraction_rate, 4),
        "first_person_rate": round(first_person_rate, 4),
        "monotone_3runs": monotone_runs,
    }


def _sty_vector(st: dict):
    return [
        st["mean_sent_words"] / 30.0,
        st["burstiness_cv"],
        st["short_sent_pct"] / 100.0,
        st["long_sent_pct"] / 100.0,
        st["participle_rate"],
        st["contraction_rate"] * 20.0,
        st["first_person_rate"] * 10.0,
        st["spoken_join_pct"] / 100.0,
    ]


def heuristic_score(text: str, source_text=None, fixed_lines=None) -> dict:
    lres = lint.lint_text(text)
    st = stylometry(text)
    fok = True
    fdetail = "skipped"
    if source_text is not None:
        fd = factdiff.diff_texts(source_text, text)
        fok = fd["ok"]
        fdetail = factdiff.format_diff(fd)
    missing_fixed = []
    if fixed_lines:
        missing_fixed = [ln for ln in fixed_lines if ln.strip() and ln.strip() not in text]

    score = 100.0
    score -= min(40.0, lres["flagged"] * 6.0)
    if st["burstiness_cv"] < 0.42:
        score -= 12.0
    if st["participle_rate"] > 0.25:
        score -= 8.0
    if st["monotone_3runs"] > max(3, st["sentences"] // 10):
        score -= 6.0
    if not fok:
        score -= 35.0
    if missing_fixed:
        score -= 25.0
    return {
        "rank_score": round(max(0.0, score), 2),
        "hard_pass": lres["flagged"] == 0 and fok and not missing_fixed,
        "lint_flagged": lres["flagged"],
        "fact_ok": fok,
        "fact_detail": fdetail,
        "missing_fixed": missing_fixed,
        "stylometry": st,
    }


def load_model(model_path: str):
    if model_path and os.path.exists(model_path):
        with open(model_path, "rb") as fh:
            return pickle.load(fh)
    return None


def score_candidate(text: str, model_bundle=None, source_text=None, fixed_lines=None) -> dict:
    base = heuristic_score(text, source_text=source_text, fixed_lines=fixed_lines)
    if model_bundle is None:
        return base
    try:
        import numpy as np
        from scipy.sparse import csr_matrix, hstack
        X = hstack([
            model_bundle["vec"].transform([text]),
            csr_matrix(np.array([_sty_vector(base["stylometry"])], dtype=np.float64)),
        ])
        p_hum = float(model_bundle["clf"].predict_proba(X)[0, 1])
        base["p_human_local"] = round(p_hum, 4)
        base["rank_score"] = round(0.65 * (p_hum * 100.0) + 0.35 * base["rank_score"], 2)
    except Exception:
        pass
    return base


def train_from_dirs(human_dir: str, model_dir: str, out_path: str) -> dict:
    import numpy as np
    from scipy.sparse import csr_matrix, hstack
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import roc_auc_score
    from sklearn.model_selection import StratifiedKFold, cross_val_predict
    from sklearn.pipeline import FeatureUnion

    texts, labels = [], []
    for folder, lbl in ((human_dir, 1), (model_dir, 0)):
        for fp in sorted(glob.glob(os.path.join(folder, "*.txt")) + glob.glob(os.path.join(folder, "*.md"))):
            t = open(fp, encoding="utf-8", errors="replace").read().strip()
            if len(t.split()) >= 40:
                texts.append(t)
                labels.append(lbl)
    y = np.array(labels)
    if int((y == 1).sum()) < 5 or int((y == 0).sum()) < 5:
        raise RuntimeError("Need at least 5 human files and 5 model files to train")

    vec = FeatureUnion([
        ("word", TfidfVectorizer(ngram_range=(1, 3), min_df=2, max_features=6000, sublinear_tf=True)),
        ("char", TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), min_df=3, max_features=8000, sublinear_tf=True)),
    ])
    X_txt = vec.fit_transform(texts)
    X_sty = np.vstack([_sty_vector(stylometry(t)) for t in texts])
    X = hstack([X_txt, csr_matrix(X_sty)])

    clf = LogisticRegression(C=1.5, max_iter=1000, class_weight="balanced")
    splits = min(5, int((y == 1).sum()), int((y == 0).sum()))
    oof = cross_val_predict(clf, X, y, cv=StratifiedKFold(n_splits=splits, shuffle=True, random_state=42), method="predict_proba")[:, 1]
    auc = float(roc_auc_score(y, oof))
    clf.fit(X, y)
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with open(out_path, "wb") as fh:
        pickle.dump({"vec": vec, "clf": clf, "auc": auc, "n_pos": int((y == 1).sum()), "n_neg": int((y == 0).sum())}, fh)
    return {"auc": round(auc, 4), "n_pos": int((y == 1).sum()), "n_neg": int((y == 0).sum()), "model_path": out_path}
