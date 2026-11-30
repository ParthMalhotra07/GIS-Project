import csv
import shutil

from analysis.integration_provenance import check_lineage as cl


def test_repository_records_pass():
    report = cl.check()
    assert report["status"] == "pass", report["failures"]
    assert report["checks"]["no_april_2010_scenes"]["detail"] == {"lulc_v8": 0, "shared_v2": 0}
    assert report["checks"]["support_denominators"]["detail"]["thermal_v2_reconciliation"]["cell_mismatches"] == 0


def test_wrong_commit_is_detected(monkeypatch):
    monkeypatch.setitem(cl.COMMITS, "lulc_v8", "0" * 40)
    assert "producing_commits" in cl.check()["failures"]


def test_missing_scene_is_detected(tmp_path, monkeypatch):
    rows = list(csv.DictReader(cl.SCENES.open(newline="", encoding="utf-8")))
    target = tmp_path / "scenes.csv"
    with target.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows[1:])
    monkeypatch.setattr(cl, "SCENES", target)
    assert "scene_lineage" in cl.check()["failures"]


def test_april_2010_scene_is_detected(tmp_path, monkeypatch):
    rows = list(csv.DictReader(cl.SCENES.open(newline="", encoding="utf-8")))
    row = next(r for r in rows if r["year"] == "2010")
    row = dict(row, acquisition_utc="2010-04-15T05:00:00+00:00")
    target = tmp_path / "scenes.csv"
    shutil.copy(cl.SCENES, target)
    with target.open("a", newline="", encoding="utf-8") as stream:
        csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n").writerow(row)
    monkeypatch.setattr(cl, "SCENES", target)
    assert "no_april_2010_scenes" in cl.check()["failures"]
