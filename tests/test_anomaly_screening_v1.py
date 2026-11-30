import csv
import shutil

import pytest

from gee.lulc import validate_anomaly_screening as v

EXPECTED = {
    "builtup_to_vegetation": {"supported": 0, "contradicted": 12, "uncertain": 0},
    "water_to_nonwater": {"supported": 1, "contradicted": 6, "uncertain": 1},
}


def test_committed_screening_record_passes_and_counts_match():
    report = v.validate()
    assert report["status"] == "pass", report["errors"]
    by = report["counts"]["by_stratum"]
    for stratum, expected in EXPECTED.items():
        assert by[stratum] == expected
    assert report["counts"]["stable_controls_n10"] == {"supported": 5, "contradicted": 3, "uncertain": 2}
    assert report["counts"]["overall_n30"] == {"supported": 6, "contradicted": 21, "uncertain": 3}
    assert [f["sample_id"] for f in report["temporal_flags"]] == ["stable_builtup_control_02"]


@pytest.fixture
def copy_record(tmp_path, monkeypatch):
    for name in ("RESULTS", "DRAW"):
        target = tmp_path / getattr(v, name).name
        shutil.copy(getattr(v, name), target)
        monkeypatch.setattr(v, name, target)
    return tmp_path / v.RESULTS.name


def rewrite(path, row_index, **changes):
    with path.open(newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    rows[row_index].update(changes)
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


@pytest.mark.parametrize("changes, message", [
    ({"latitude": "12.9"}, "latitude differs from generated sample"),
    ({"cell_col": "716"}, "pyproj"),
    ({"screening_result": ""}, "screening_result is empty"),
    ({"ai_class_2025": "forest"}, "not in legend"),
    ({"imagery_2020_date": "2020-12-16"}, "release dates are not capture dates"),
    ({"source_2025": "Google Earth"}, "attribution not in the expected"),
])
def test_broken_record_is_rejected(copy_record, changes, message):
    rewrite(copy_record, 0, **changes)
    report = v.validate()
    assert report["status"] == "fail"
    assert any(message in error for error in report["errors"]), report["errors"]


def test_report_builder_flags_and_report_are_consistent():
    import ast
    import json
    from pathlib import Path
    root = Path(v.ROOT)
    tree = ast.parse((root / "gee/lulc/audit_release.py").read_text(encoding="utf-8"))
    review = next(ast.literal_eval(node.value) for node in tree.body
                  if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "REVIEW_STATUS")
    with (v.REL / "new_release_anomaly_flags.csv").open(newline="", encoding="utf-8") as stream:
        flags = {r["rule"]: (r["status"], r["reference_status"]) for r in csv.DictReader(stream)}
    assert flags == review
    screened = {"built_up_area_change_2020_2025", "water_class_disappearance_2025",
                "built_up_vegetation_reversal_2020_2025"}
    assert {k for k, (s, _) in flags.items() if s == "ai_visual_screening_complete_unresolved"} == screened
    report = (v.REL / "report.md").read_text(encoding="utf-8")
    builder = (root / "gee/lulc/audit_release.py").read_text(encoding="utf-8")
    for sentence in ("AI-assisted visual screening complete; anomalies remain unresolved.",
                     "Overall: 6 supported, 21 contradicted, 3 uncertain.",
                     "targeted, non-probability sample", "2024-05-01", "`blocked_not_evaluated`"):
        assert sentence in report and json.dumps(sentence, ensure_ascii=False)[1:-1] in builder


def test_water_rows_keep_actual_transition_codes(copy_record):
    report = v.validate()
    assert report["transition_codes_by_stratum"]["water_to_nonwater"] == {"42": 2, "43": 6}
    # A water row relabelled to a non-water code (with matching classes) is rejected.
    rewrite(copy_record, 12, map_transition_code="33", map_class_2020="3")
    report = v.validate()
    assert any("not allowed for water_to_nonwater" in e for e in report["errors"])
