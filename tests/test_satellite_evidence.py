import json
from pathlib import Path

import numpy as np
from PIL import Image

DATA = Path(__file__).resolve().parents[1] / "web/data"


def test_blind_queue_is_complete_and_separate_from_comparison_key():
    queue = json.loads((DATA / "review-queue.json").read_text())
    key = json.loads((DATA / "review-key.json").read_text())
    ids = {f"{r['ref']}/{r['year']}" for r in queue}
    assert len(ids) == len(queue) == 600
    assert ids == set(key)
    for task in queue:
        assert set(task) == {"ref","year","cell","corners","capture","provider","sensor","zoom","release"}
        assert len(task["corners"]) == 4
        assert task["capture"].startswith(str(task["year"]))


def test_patch_fractions_match_the_central_valid_footprint():
    folder = DATA / "change-patches"
    manifest = json.loads((folder / "manifest.json").read_text())
    assert {r["kind"] for r in manifest["records"]} == {"hit","miss","false alarm"}
    for r in manifest["records"]:
        for y in (2020,2025):
            assert Image.open(folder / f"{r['cell']}-{y}.png").size == (90,90)
        mask = np.asarray(Image.open(folder / f"{r['cell']}-overlay.png"))[:,:,3] != 0
        assert mask.sum() == mask[30:60,30:60].sum()
        if r["valid"] >= 720:
            assert r["fraction"] == mask.sum()/r["valid"]
        else:
            assert r["fraction"] is None


def test_optional_probability_overlay_respects_common_support(tmp_path, monkeypatch):
    import io
    from gee.heatrisk import export_change_patches as exporter

    class Scene:
        def __init__(self, name):
            self.name = name

        def getDownloadURL(self, request):
            assert request["dimensions"] == [30,30]
            assert request["crs_transform"] == [10,0,10,0,-10,20]
            return self.name

    def response(scene, timeout):
        data = np.zeros((30,30),dtype=[("label","u1")])
        data["label"] = 1 if scene == "early" else 6
        data["label"][0] = 255
        buf = io.BytesIO()
        np.save(buf,data)
        from types import SimpleNamespace
        return SimpleNamespace(content=buf.getvalue(),raise_for_status=lambda:None)

    monkeypatch.setattr(exporter.requests,"get",response)
    clear = np.ones((30,30),dtype=bool)
    clear[1] = False
    scenes = [Scene("early"),Scene("late")]
    result = exporter.dynamic_world_patch(scenes,10,20,clear,tmp_path,"cell")
    assert result == {"valid":840,"loss":1,"built_gain":1}
    clear[:10] = False
    assert exporter.dynamic_world_patch(scenes,10,20,clear,tmp_path,"cell")["loss"] is None
