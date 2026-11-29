"""Score an independently interpreted classification and transition sample."""

from datetime import date
import json

import numpy as np

from analysis.change.grid import fingerprint

from .release import load_release, read_csv, staged_output, write_csv, write_json


def table(samples, labels):
    positions = {label: i for i, label in enumerate(labels)}
    counts = np.zeros((len(labels), len(labels)), dtype=int)
    for reference, mapped in samples:
        counts[positions[reference], positions[mapped]] += 1
    support = counts.sum(axis=1)
    mapped_support = counts.sum(axis=0)
    return {"labels": list(labels), "counts_reference_by_mapped": counts.tolist(), "support": int(counts.sum()),
            "agreement": float(np.trace(counts) / counts.sum()) if counts.sum() else None,
            "per_class": {label: {
                "reference_support": int(support[i]), "mapped_support": int(mapped_support[i]),
                "producer_accuracy": float(counts[i, i] / support[i]) if support[i] else None,
                "user_accuracy": float(counts[i, i] / mapped_support[i]) if mapped_support[i] else None,
            } for i, label in enumerate(labels)}}


def run_reference_review(release, audit, criteria_path, output):
    manifest, features, _, _ = load_release(release)
    sha = fingerprint(release / "release_manifest.json")
    identity = {key: manifest[key] for key in ("release_id", "grid_id", "is_fixture")}
    cells = {f["properties"]["cell_id"] for f in features}
    criteria = json.loads(criteria_path.read_text())
    if (criteria.get("input_manifest_sha256") != sha or not criteria.get("approver")
            or not criteria.get("preapproved_criteria") or not criteria.get("sampling_design")
            or not criteria.get("independent_reference_protocol")):
        raise ValueError("Bind the preapproved design and reference protocol to the exact release")
    periods = [tuple(p) for p in criteria["periods"]]
    if not periods or len(set(periods)) != len(periods) or any(
        len(p) != 2 or p[0] >= p[1] or not set(p) <= set(manifest["years"]) for p in periods
    ):
        raise ValueError("Invalid review periods")
    for key in ("min_reference_per_class", "min_transition_samples", "min_changed_and_stable_samples"):
        if type(criteria[key]) is not int or criteria[key] < 1:
            raise ValueError("Independent support thresholds must be positive integers")
    for key in ("min_producer_accuracy", "min_user_accuracy", "min_transition_agreement"):
        if not 0 < criteria[key] <= 1:
            raise ValueError("Accuracy criteria must be fractions greater than zero")
    rows = read_csv(audit)
    if not rows:
        raise ValueError("Independent audit input has no records")
    seen, decisions = set(), []
    samples = {period: [] for period in periods}
    exclusions = {period: set() for period in periods}
    labels = ("1", "2", "3", "4")
    for row in rows:
        period = int(row["period_start"]), int(row["period_end"])
        cid, sample = row["cell_id"], row["sample_id"]
        if (period not in samples or cid not in cells or not sample or (period, sample) in seen
                or any(row[key] != str(value) for key, value in identity.items())):
            raise ValueError("Unknown or duplicate audit sample or mixed release identity")
        seen.add((period, sample))
        if row["review_status"] in ("ambiguous", "insufficient_reference"):
            exclusions[period].add(cid)
            continue
        if row["review_status"] not in ("supported", "suspected_error") or row["independent"] != "True":
            raise ValueError("Each scored row needs a resolved, independent reference decision")
        if (not all(row[key] for key in ("source_id", "reviewer", "stratum")) or
            any(date.fromisoformat(row[f"{name}_observation_date"]).year != year
                for name, year in zip(("start", "end"), period))):
            raise ValueError("Dated source, reviewer and stratum are required for every scored sample")
        reference = tuple(row[f"reference_{name}_class"] for name in ("start", "end"))
        mapped = tuple(row[f"mapped_{name}_class"] for name in ("start", "end"))
        if any(value not in labels for value in reference + mapped):
            raise ValueError("Unknown audited land-cover class")
        if row["review_status"] == "suspected_error" or reference != mapped:
            exclusions[period].add(cid)
        samples[period].append((reference, mapped))
    for start, end in periods:
        pair = (start, end)
        records = samples[pair]
        epochs = [table([(ref[i], mapped[i]) for ref, mapped in records], labels) for i in (0, 1)]
        transitions = table([("→".join(ref), "→".join(mapped)) for ref, mapped in records],
                            tuple(f"{a}→{b}" for a in labels for b in labels))
        changed = sum(ref[0] != ref[1] for ref, _ in records)
        stable = len(records) - changed
        good = (len(records) >= criteria["min_transition_samples"]
                and min(changed, stable) >= criteria["min_changed_and_stable_samples"]
                and transitions["agreement"] is not None and transitions["agreement"] >= criteria["min_transition_agreement"]
                and all(p["reference_support"] >= criteria["min_reference_per_class"]
                        and p["producer_accuracy"] is not None and p["producer_accuracy"] >= criteria["min_producer_accuracy"]
                        and p["user_accuracy"] is not None and p["user_accuracy"] >= criteria["min_user_accuracy"]
                        for epoch in epochs for p in epoch["per_class"].values()))
        decisions.append({"period_start": start, "period_end": end, "status": "validated" if good else "blocked",
                          "reviewer": criteria["approver"], "evidence": "independent_reference_metrics.json",
                          "preapproved_criteria": criteria["preapproved_criteria"],
                          "independent_class_support": sum(epoch["support"] for epoch in epochs),
                          "independent_transition_support": len(records), "changed_reference_pairs": changed,
                          "stable_reference_pairs": stable, "excluded_cell_ids": sorted(exclusions[pair]),
                          "class_metrics_by_epoch": dict(zip((str(start), str(end)), epochs)), "transition_metrics": transitions})
    status = "experimental" if identity["is_fixture"] else "validated" if all(
        gate["status"] == "validated" for gate in decisions) else "blocked"
    with staged_output(output) as stage:
        write_csv(stage / "independent_reference_audit.csv", rows, list(rows[0]))
        metrics = {"sampling_design": criteria["sampling_design"], "metric_scope": "unweighted audit sample",
                   "limitations": "Sample metrics are not area-adjusted or study-wide estimates. Spatial uncertainty is not estimated.",
                   "periods": decisions}
        write_json(stage / "independent_reference_metrics.json", metrics)
        write_json(stage / "f01_review_manifest.json", {**identity, "feature": "F01", "validation_status": status,
                   "input_manifest_sha256": sha, "criteria_sha256": fingerprint(criteria_path),
                   "audit_sha256": fingerprint(audit), "period_gates": decisions,
                   "files": {p.name: fingerprint(p) for p in sorted(stage.iterdir())}})
