"""
ml_leak.py
----------
Turns leak detection into a supervised ML classification problem and benchmarks
several algorithms — the strengthened ML contribution for the paper.

Pipeline:
  1. Simulate MANY district-metered areas (DMAs) over time, injecting leaks of
     VARYING magnitude (including small, hard-to-detect leaks) so the task is
     non-trivial and metrics are realistic (not a trivial 1.0).
  2. Engineer per-(zone, day) features from the hourly flow signal.
  3. Label each zone-day as leak / no-leak from ground truth.
  4. Train/test split (stratified) + compare classifiers; 5-fold CV on the best.
  5. Report precision, recall, F1, ROC-AUC and save figures.

Data are SIMULATED and clearly disclosed; the resident survey remains real.
"""
import numpy as np
import pandas as pd

RNG = np.random.default_rng(7)

N_ZONES = 90
DAYS = 50
BASELINE_DAYS = 7          # leak-free window to learn each zone's baseline
LEAK_FRACTION = 0.45       # fraction of zones that develop a leak
NIGHT = (2, 3, 4)


def _diurnal(h):
    m = np.exp(-((h - 7) ** 2) / (2 * 2.0 ** 2))
    e = np.exp(-((h - 19) ** 2) / (2 * 2.5 ** 2))
    return 0.12 + 0.9 * m + 0.8 * e


def simulate_panel():
    """Return long DataFrame [zone, day, hour, flow] plus ground-truth leak table."""
    rows = []
    gt = []
    for z in range(N_ZONES):
        pop = RNG.integers(600, 3000)
        base = pop * 0.9
        noise_sd = RNG.uniform(0.10, 0.18)             # higher zone-specific meter noise
        has_leak = RNG.random() < LEAK_FRACTION
        if has_leak:
            start = int(RNG.integers(BASELINE_DAYS + 4, DAYS - 6))
            # leak size skewed SMALL (near the noise floor) -> genuinely hard task
            night_base = base * _diurnal(3)
            leak_frac = float(RNG.beta(1.4, 4.0)) * 0.85 + 0.03   # ~0.03..0.6, mostly small
            leak_lph = night_base * leak_frac
        else:
            start, leak_lph = None, 0.0
        gt.append({"zone": z, "has_leak": has_leak, "start": start,
                   "leak_lph": leak_lph})
        for d in range(DAYS):
            for h in range(24):
                flow = base * _diurnal(h) * RNG.normal(1.0, noise_sd)
                # legitimate night-use jitter (makes MNF noisy, small leaks hard)
                if h in NIGHT:
                    flow += RNG.normal(0, 0.07 * base * _diurnal(3))
                if has_leak and d >= start:
                    flow += leak_lph
                rows.append((z, d, h, max(0.0, flow)))
    panel = pd.DataFrame(rows, columns=["zone", "day", "hour", "flow"])
    return panel, pd.DataFrame(gt)


def build_features(panel, gt):
    """One row per (zone, day>=BASELINE_DAYS) with engineered features + label."""
    feats = []
    gt_idx = gt.set_index("zone")
    for z, zdf in panel.groupby("zone"):
        # baseline MNF from the leak-free window
        base_win = zdf[zdf["day"] < BASELINE_DAYS]
        base_mnf = base_win[base_win["hour"].isin(NIGHT)].groupby("day")["flow"].min().median()
        base_daymean = base_win.groupby("day")["flow"].mean().median()
        recent_mnf = []
        for d in range(BASELINE_DAYS, DAYS):
            day = zdf[zdf["day"] == d]
            night = day[day["hour"].isin(NIGHT)]["flow"]
            mnf = night.min()
            recent_mnf.append(mnf)
            trend = np.polyfit(range(len(recent_mnf[-5:])), recent_mnf[-5:], 1)[0] \
                if len(recent_mnf) >= 2 else 0.0
            leak = gt_idx.loc[z]
            label = int(bool(leak["has_leak"]) and d >= leak["start"])
            feats.append({
                "zone": z, "day": d,
                "mnf": mnf,
                "mnf_ratio": mnf / base_mnf if base_mnf else 1.0,
                "mnf_excess": mnf - base_mnf,
                "night_mean": night.mean(),
                "day_mean": day["flow"].mean(),
                "day_std": day["flow"].std(),
                "night_day_ratio": night.mean() / day["flow"].mean(),
                "peak": day["flow"].max(),
                "cv": day["flow"].std() / day["flow"].mean(),
                "mnf_trend": trend,
                "label": label,
            })
    return pd.DataFrame(feats)


def benchmark(fe):
    from sklearn.model_selection import train_test_split, cross_val_score, StratifiedKFold
    from sklearn.preprocessing import StandardScaler
    from sklearn.pipeline import make_pipeline
    from sklearn.linear_model import LogisticRegression
    from sklearn.tree import DecisionTreeClassifier
    from sklearn.ensemble import RandomForestClassifier, GradientBoostingClassifier, IsolationForest
    from sklearn.svm import SVC
    from sklearn.neighbors import KNeighborsClassifier
    from sklearn.metrics import (precision_score, recall_score, f1_score, roc_auc_score,
                                 confusion_matrix, roc_curve, precision_recall_curve, average_precision_score)

    X_cols = ["mnf", "mnf_ratio", "mnf_excess", "night_mean", "day_mean", "day_std",
              "night_day_ratio", "peak", "cv", "mnf_trend"]
    X = fe[X_cols].fillna(0).values
    y = fe["label"].values
    Xtr, Xte, ytr, yte = train_test_split(X, y, test_size=0.30, random_state=1, stratify=y)

    models = {
        "Logistic Regression": make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000, class_weight="balanced")),
        "Decision Tree": DecisionTreeClassifier(max_depth=6, class_weight="balanced", random_state=1),
        "KNN": make_pipeline(StandardScaler(), KNeighborsClassifier(n_neighbors=7)),
        "SVM (RBF)": make_pipeline(StandardScaler(), SVC(probability=True, class_weight="balanced", random_state=1)),
        "Random Forest": RandomForestClassifier(n_estimators=300, class_weight="balanced", random_state=1),
        "Gradient Boosting": GradientBoostingClassifier(random_state=1),
    }
    results = {}
    roc_data = {}
    for name, m in models.items():
        m.fit(Xtr, ytr)
        pred = m.predict(Xte)
        proba = m.predict_proba(Xte)[:, 1] if hasattr(m, "predict_proba") else pred
        results[name] = {
            "precision": precision_score(yte, pred, zero_division=0),
            "recall": recall_score(yte, pred, zero_division=0),
            "f1": f1_score(yte, pred, zero_division=0),
            "roc_auc": roc_auc_score(yte, proba),
        }
        fpr, tpr, _ = roc_curve(yte, proba)
        roc_data[name] = (fpr, tpr, results[name]["roc_auc"])

    # Baseline 1: single-threshold MNF rule (mnf_ratio > 1.4) — the original detector
    ratio_idx = X_cols.index("mnf_ratio")
    rule_pred = (Xte[:, ratio_idx] > 1.4).astype(int)
    results["MNF rule (threshold)"] = {
        "precision": precision_score(yte, rule_pred, zero_division=0),
        "recall": recall_score(yte, rule_pred, zero_division=0),
        "f1": f1_score(yte, rule_pred, zero_division=0),
        "roc_auc": np.nan,
    }

    # Baseline 2: unsupervised IsolationForest
    iso = IsolationForest(contamination=float(y.mean()), random_state=1).fit(Xtr)
    iso_pred = (iso.predict(Xte) == -1).astype(int)
    results["Isolation Forest (unsup.)"] = {
        "precision": precision_score(yte, iso_pred, zero_division=0),
        "recall": recall_score(yte, iso_pred, zero_division=0),
        "f1": f1_score(yte, iso_pred, zero_division=0),
        "roc_auc": np.nan,
    }

    res_df = pd.DataFrame(results).T.round(3)

    # Best model by F1 (among supervised only)
    best = res_df.drop(index=["MNF rule (threshold)", "Isolation Forest (unsup.)"])["f1"].idxmax()
    best_model = models[best].fit(Xtr, ytr)
    best_pred = best_model.predict(Xte)
    cm = confusion_matrix(yte, best_pred)

    # 5-fold CV F1 for the best model
    skf = StratifiedKFold(n_splits=5, shuffle=True, random_state=1)
    cv_f1 = cross_val_score(best_model, X, y, cv=skf, scoring="f1")

    # feature importance (best if tree-based, else permutation-free skip)
    importances = None
    if hasattr(best_model, "feature_importances_"):
        importances = pd.Series(best_model.feature_importances_, index=X_cols).sort_values(ascending=False)

    return {"results": res_df, "best": best, "cm": cm, "cv_f1": cv_f1,
            "roc": roc_data, "importances": importances, "yte": yte,
            "best_proba": best_model.predict_proba(Xte)[:, 1], "X_cols": X_cols,
            "n_samples": len(fe), "pos_rate": float(y.mean())}


if __name__ == "__main__":
    panel, gt = simulate_panel()
    fe = build_features(panel, gt)
    print(f"Dataset: {len(fe)} zone-day samples, "
          f"{fe['label'].mean()*100:.1f}% leak-days, "
          f"{gt['has_leak'].sum()} / {len(gt)} zones with a leak.")
    out = benchmark(fe)
    print("\n=== Model comparison (30% hold-out test) ===")
    print(out["results"])
    print(f"\nBest supervised model: {out['best']}")
    print(f"5-fold CV F1: {out['cv_f1'].mean():.3f} ± {out['cv_f1'].std():.3f}")
    print(f"Confusion matrix (best):\n{out['cm']}")
    if out["importances"] is not None:
        print(f"\nTop features:\n{out['importances'].round(3)}")
