"""Rebuild the historical 2020 hotspot challenge from the published thermal cell table."""
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import GradientBoostingClassifier
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from analysis.upgrade.prediction import check_spatial_split, holdout_blocks, separated
from .data import ROOT

SOURCE = ROOT / "results/heatrisk/v1/cells_heatrisk.csv"
OUTPUT = ROOT / "web/data/hotspot_forecast.json"
FIELDS = ("rel_lst", "ndvi", "ndbi", "ndwi")
FEATURES = [*FIELDS, *("change_" + name for name in FIELDS)]


def examples(frame, year):
    now = frame[[f"{f}_{year}" for f in FIELDS]].set_axis(FIELDS, axis=1)
    past = frame[[f"{f}_{year-5}" for f in FIELDS]].set_axis(FIELDS, axis=1)
    data = pd.concat([now, (now - past).add_prefix("change_")], axis=1)
    # Only tested Gi* rows receive a finite z in infer_year.
    eligible = np.isfinite(data).all(axis=1)
    for t in (year - 5, year):
        eligible &= frame[f"gi_z_{t}"].notna() & frame[f"hot_{t}"].eq(0)
    data["label"] = frame[f"hot_{year+5}"].where(frame[f"gi_z_{year+5}"].notna())
    return data.loc[eligible]


def evaluate(ids, scores, labels):
    order = np.lexsort((ids, -scores))
    k = min(100, len(order))
    top = labels[order[:k]]
    valid = np.isfinite(labels)
    positives = int(np.nansum(labels))
    hits = int(np.nansum(top))
    known = int(np.isfinite(top).sum())
    both = len(np.unique(labels[valid])) == 2
    return dict(scored=len(ids), evaluated=int(valid.sum()), positives=positives, k=k,
                hits=hits, unknown_top=k-known, precision=hits/known if known else None,
                recall=hits/positives if positives else None,
                ap=float(average_precision_score(labels[valid], scores[valid])) if positives else None,
                auc=float(roc_auc_score(labels[valid], scores[valid])) if both else None)


def build(frame):
    early, forward, final = [examples(frame, year) for year in (2010, 2015, 2020)]
    blocks = (frame.row // 10).astype(str) + "_" + (frame.col // 10).astype(str)
    hold = holdout_blocks(blocks, seed=42, every=4)
    points = frame[["row", "col"]].to_numpy() * 300
    training = early.index[~blocks.loc[early.index].isin(hold) & early.label.notna()]
    validation = forward.index[blocks.loc[forward.index].isin(hold) & forward.label.notna()]
    training = separated(points, training.to_numpy(), validation.to_numpy(), 600)
    check_spatial_split(training, validation.to_numpy(), blocks.to_numpy(), points, 600)
    models = {"logistic": make_pipeline(StandardScaler(), LogisticRegression(max_iter=500)),
              "boosted_tree": GradientBoostingClassifier(n_estimators=60, max_depth=2, random_state=42)}
    development = {}
    explanations = {}
    selected = "relative_lst"
    if all(len(np.unique(part)) == 2 for part in (early.loc[training,"label"],forward.loc[validation,"label"])):
        actual = forward.loc[validation,"label"]
        development[selected] = float(average_precision_score(actual, forward.loc[validation,"rel_lst"]))
        for name, model in models.items():
            model.fit(early.loc[training, FEATURES], early.loc[training,"label"])
            score = model.predict_proba(forward.loc[validation, FEATURES])[:,1]
            development[name] = float(average_precision_score(actual, score))
            if name == "boosted_tree":
                importance = permutation_importance(model, forward.loc[validation, FEATURES], actual,
                                                    scoring="average_precision", n_repeats=5, random_state=42)
                explanations[name] = dict(zip(FEATURES, importance.importances_mean.tolist()))
        selected = max(development, key=development.get)

    scores = {"relative_lst": final.rel_lst.to_numpy()}
    if development:
        training_data = pd.concat([early, forward]).dropna(subset=["label"])
        for name, model in models.items():
            model.fit(training_data[FEATURES], training_data.label)
            scores[name] = model.predict_proba(final[FEATURES])[:,1]
            if name == "logistic":
                scaler, classifier = model.steps[0][1], model.steps[1][1]
                explanations[name] = {"mean": scaler.mean_.tolist(), "scale": scaler.scale_.tolist(),
                                      "coef": classifier.coef_[0].tolist()}
    ids = frame.loc[final.index,"cell_id"].to_numpy()
    labels = final.label.to_numpy()
    results = {}
    for name, values in scores.items():
        ranks = np.empty(len(ids), dtype=int)
        ranks[np.lexsort((ids,-values))] = np.arange(1,len(ids)+1)
        results[name] = {"ranks":ranks.tolist(), "metrics":evaluate(ids,values,labels)}
    return {"cutoff":2020,"outcome":2025,"selected":selected,"development_ap":development,
            "development_counts":{"train":len(training),"validation":len(validation)},
            "explanations":explanations,"features":FEATURES,"ids":ids.tolist(),"labels":[int(v) if np.isfinite(v) else None for v in labels],
            "models":results}


if __name__ == "__main__":
    result = build(pd.read_csv(SOURCE))
    result["source_sha256"] = hashlib.sha256(SOURCE.read_bytes()).hexdigest()
    OUTPUT.write_text(json.dumps(result, separators=(",",":"), allow_nan=False)+"\n")
