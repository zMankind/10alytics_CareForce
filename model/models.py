"""Predictive engine (Module 2) and explainability.

Targets: ed_next (main), burnout_next (second), elective_next (descriptive
only: its accuracy is reported, it is not used for prediction in the UI).

Validation:
1. Leave-one-country-out (LOCO), 32 folds. Country fixed effects cannot predict
   an unseen country, so LOCO compares the baselines, pooled_linear, gbm and
   gbm_with_lag.
2. Time split: train t = 2018-2021, test t = 2022-2023. Year dummies cannot
   extrapolate, so time-invariant specs are used (no C(t), no t feature).
   The trend baseline uses the mean change of the LAST training year only,
   because the test years' own changes would leak the answer.
3. MAE improvement vs both baselines; the headline uses the stronger one.
No hyperparameter tuning (defaults, seed 2026).

Explainability: the shap package is used if installed. Otherwise permutation
importance (global) and, per region in 2024, the change in prediction when one
feature at a time is set to its country median ("feature contribution
(approximation)"). This is never called SHAP.
"""
from __future__ import annotations

import warnings

import numpy as np
import pandas as pd
import statsmodels.formula.api as smf
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.inspection import permutation_importance
from sklearn.metrics import mean_absolute_error, r2_score

from load_data import FIGURES_DIR, PROCESSED_DIR

warnings.filterwarnings("ignore", category=FutureWarning)
OUT = PROCESSED_DIR
SEED = 2026
BASE_FEATS = ["vacancy", "burnout", "staff", "beds_t", "log_spend_t", "resp_t", "icu_t"]
TARGETS = {  # target -> (current value used by persistence, lag feature for gbm_with_lag)
    "ed_next": "ed_t",
    "burnout_next": "burnout",
    "elective_next": "elective_t",
}
BASELINES = ["baseline_persistence", "baseline_persistence_trend"]


def gbm() -> HistGradientBoostingRegressor:
    return HistGradientBoostingRegressor(random_state=SEED)


def fit_predict(name: str, target: str, train: pd.DataFrame, test: pd.DataFrame, use_time: bool) -> np.ndarray:
    cur = TARGETS[target]
    if name == "baseline_persistence":
        return test[cur].to_numpy()
    if name == "baseline_persistence_trend":
        change = train[target] - train[cur]
        if use_time:  # LOCO: same-year mean change in the other countries
            by_t = change.groupby(train.t).mean()
            return (test[cur] + test.t.map(by_t)).to_numpy()
        last = train.t.max()  # time split: last training year's mean change
        return (test[cur] + change[train.t == last].mean()).to_numpy()
    if name == "pooled_linear":
        f = f"{target} ~ vacancy + burnout + staff + beds_t + log_spend_t + resp_t + C(income_group)"
        if use_time:
            f += " + C(t)"
        return smf.ols(f, data=train).fit().predict(test).to_numpy()
    if name == "fe_regression":  # time split only
        f = f"{target} ~ vacancy + burnout + C(country_id)"
        return smf.ols(f, data=train).fit().predict(test).to_numpy()
    if name in ("gbm", "gbm_with_lag"):
        feats = BASE_FEATS + (["t"] if use_time else [])
        if name == "gbm_with_lag" and TARGETS[target] not in feats:
            feats = feats + [TARGETS[target]]
        m = gbm().fit(train[feats], train[target])
        return m.predict(test[feats])
    raise ValueError(name)


def models_for(target: str, split: str) -> list[str]:
    ms = BASELINES + ["pooled_linear", "gbm"]
    if TARGETS[target] not in BASE_FEATS:  # burnout is already a feature, so the lag variant would be identical
        ms.append("gbm_with_lag")
    if split == "time":
        ms.append("fe_regression")
    return ms


def evaluate(panel: pd.DataFrame, target: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    m = panel[panel.has_target].dropna(subset=[target]).copy()
    fold_rows, pred_rows = [], []
    for c in sorted(m.country_id.unique()):
        tr, te = m[m.country_id != c], m[m.country_id == c]
        for name in models_for(target, "loco"):
            p = fit_predict(name, target, tr, te, use_time=True)
            fold_rows.append({"target": target, "split": "loco", "fold": int(c), "model": name, "n": len(te),
                              "mae": mean_absolute_error(te[target], p), "r2": r2_score(te[target], p)})
            pred_rows.append(pd.DataFrame({"target": target, "split": "loco", "model": name, "y": te[target].to_numpy(), "p": p}))
    tr, te = m[m.t <= 2021], m[m.t.isin([2022, 2023])]
    for name in models_for(target, "time"):
        p = fit_predict(name, target, tr, te, use_time=False)
        fold_rows.append({"target": target, "split": "time", "fold": 0, "model": name, "n": len(te),
                          "mae": mean_absolute_error(te[target], p), "r2": r2_score(te[target], p)})
        pred_rows.append(pd.DataFrame({"target": target, "split": "time", "model": name, "y": te[target].to_numpy(), "p": p}))
    return pd.DataFrame(fold_rows), pd.concat(pred_rows)


def summarise(folds: pd.DataFrame, preds: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for (target, split, model), g in folds.groupby(["target", "split", "model"]):
        pr = preds[(preds.target == target) & (preds.split == split) & (preds.model == model)]
        rows.append({"target": target, "split": split, "model": model, "n": int(len(pr)),
                     "pooled_mae": mean_absolute_error(pr.y, pr.p), "pooled_r2": r2_score(pr.y, pr.p),
                     "median_fold_mae": g.mae.median(), "median_fold_r2": g.r2.median(),
                     "min_fold_r2": g.r2.min(), "max_fold_r2": g.r2.max()})
    s = pd.DataFrame(rows)
    out = []
    for (target, split), g in s.groupby(["target", "split"]):
        base = g[g.model.isin(BASELINES)].set_index("model").pooled_mae
        strongest = base.idxmin()
        g = g.copy()
        for b in BASELINES:
            g[f"mae_improvement_vs_{b}"] = (base[b] - g.pooled_mae) / base[b] * 100
        g["strongest_baseline"] = strongest
        g["mae_improvement_pct"] = (base[strongest] - g.pooled_mae) / base[strongest] * 100
        out.append(g)
    return pd.concat(out).sort_values(["target", "split", "pooled_mae"])


def explain(panel: pd.DataFrame, best: str) -> dict:
    m = panel[panel.has_target]
    feats = BASE_FEATS + ["t"] + (["ed_t"] if best == "gbm_with_lag" else [])
    model = gbm().fit(m[feats], m.ed_next)
    latest = panel[panel.t == 2024].copy()
    try:
        import shap  # noqa: F401
        method = "shap"
    except ImportError:
        method = "approximation"
    if method == "shap":
        import shap
        ex = shap.TreeExplainer(model)
        sv = ex.shap_values(latest[feats])
        glob = [{"feature": f, "mean_abs": float(np.abs(sv[:, i]).mean())} for i, f in enumerate(feats)]
        base = float(np.ravel(ex.expected_value)[0])
        by_region = {str(sid): {"base": base, "prediction": float(base + sv[j].sum()),
                                "contribs": [{"feature": f, "value": float(sv[j, i])} for i, f in enumerate(feats)]}
                     for j, sid in enumerate(latest.system_id)}
        label = "SHAP values"
    else:
        pi = permutation_importance(model, m[feats], m.ed_next, n_repeats=10, random_state=SEED)
        glob = [{"feature": f, "mean_abs": float(v)} for f, v in zip(feats, pi.importances_mean)]
        pred = model.predict(latest[feats])
        med = latest.groupby("country_id")[feats].transform("median")
        by_region = {}
        for j, (idx, row) in enumerate(latest.iterrows()):
            contribs = []
            for f in feats:
                x = latest.loc[[idx], feats].copy()
                x[f] = med.loc[idx, f]
                contribs.append({"feature": f, "value": float(pred[j] - model.predict(x)[0])})
            by_region[str(row.system_id)] = {"prediction": float(pred[j]), "contribs": contribs}
        label = ("Feature contribution (approximation): change in the predicted value when one feature is set "
                 "to its country median. Global chart: permutation importance (rise in error when a feature is shuffled).")
    glob.sort(key=lambda d: -d["mean_abs"])
    return {"method": method, "label": label, "model": best, "features": feats,
            "prediction_label": "Model prediction of 2025 ED 4-hour share. There is no observed value to check it against.",
            "global": glob, "by_region": by_region}


def figure(expl: dict) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    g = expl["global"][::-1]
    fig, ax = plt.subplots(figsize=(7, 4))
    ax.barh([d["feature"] for d in g], [d["mean_abs"] for d in g], color="#167d78")
    ax.set_xlabel("Permutation importance (rise in error)" if expl["method"] != "shap" else "Mean |SHAP value|")
    ax.set_title("What the ED model relies on (next-year ED 4-hour share)")
    fig.text(0.01, 0.01, "Source: 10Alytics synthetic dataset (fictional regions). Not real health-system data.", fontsize=7, color="#555")
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    FIGURES_DIR.mkdir(parents=True, exist_ok=True)
    fig.savefig(FIGURES_DIR / ("shap_summary.png" if expl["method"] == "shap" else "feature_importance.png"), dpi=150)
    plt.close(fig)


def main(panel: pd.DataFrame | None = None):
    if panel is None:
        panel = pd.read_csv(OUT / "panel.csv")
    all_folds, all_preds = [], []
    for target in TARGETS:
        f, p = evaluate(panel, target)
        all_folds.append(f)
        all_preds.append(p)
    folds = pd.concat(all_folds)
    summary = summarise(folds, pd.concat(all_preds))
    folds.to_csv(OUT / "validation_folds.csv", index=False)
    summary.to_csv(OUT / "validation.csv", index=False)

    gate = {}
    for target in TARGETS:
        s = summary[(summary.target == target) & (summary.split == "loco")]
        cand = s[~s.model.isin(BASELINES)].iloc[0]
        gate[target] = {"best_model": cand.model, "beats_strongest_baseline": bool(cand.mae_improvement_pct > 0),
                        "mae_improvement_pct": float(cand.mae_improvement_pct), "strongest_baseline": cand.strongest_baseline}
        print(f"GATE {target}: best model {cand.model} beats the strongest baseline ({cand.strongest_baseline}) on LOCO: "
              f"{'yes' if cand.mae_improvement_pct > 0 else 'no'}, by {cand.mae_improvement_pct:.1f}% MAE")
    best = gate["ed_next"]["best_model"]
    expl = explain(panel, best if best.startswith("gbm") else "gbm_with_lag")
    figure(expl)
    print(f"explain: method = {expl['method']}; top features: {[d['feature'] for d in expl['global'][:4]]}")
    print(summary[["target", "split", "model", "pooled_mae", "pooled_r2", "median_fold_r2", "mae_improvement_pct"]]
          .round(3).to_string(index=False))
    return summary, folds, gate, expl


if __name__ == "__main__":
    main()
