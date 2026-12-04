import numpy as np
import pandas as pd
from heatrisk.scale_sensitivity import BANDS, pool, shortlist


def test_joint_weights_and_missing_child_support():
    frame=pd.DataFrame({"eligible_pixels":[10,90,100], "joint_valid_pixels":[10,90,4],
                        "retained":[True,True,False]})
    for band in BANDS:
        frame[band+"_mean"]=[10,20,np.nan]
    values, eligible=pool(frame,pd.Series(["a","a","b"]))
    assert values.loc["a","lst_c"]==19
    assert eligible.sum()==200
    assert np.isnan(values.loc["b","lst_c"])
    pooled,_=pool(frame,pd.Series(["a","a","a"]))
    assert np.isnan(pooled.loc["a","lst_c"])


def test_fixed_area_respects_rank_and_partial_boundary_cells():
    out=shortlist(np.array([2,1,-1]),np.array([.2,.3,1]),.29)
    assert list(out)==[False,True,False]


def test_published_scale_crosswalks_and_baseline_match_the_cell_release():
    import hashlib
    import json
    from heatrisk.scale_sensitivity import OUTPUT, SOURCE, YEARS
    payload = json.loads(OUTPUT.read_text())
    assert payload["base_sha256"] == hashlib.sha256(SOURCE.read_bytes()).hexdigest()
    base = pd.read_csv(SOURCE).set_index("cell_id").loc[payload["cell_ids"]]
    for width in (300, 600, 900):
        scale = payload["scales"][str(width)]
        parents = np.array(scale["parent_ids"])[scale["crosswalk"]]
        factor = width // 300
        assert list(parents) == [f"r{r:03}_c{c:03}" for r,c in zip(base.row//factor,base.col//factor)]
        assert abs(scale["selected_area"] - payload["reference_area_km2"]) <= (width/1000)**2
        if width == 300:
            np.testing.assert_array_equal(np.array(scale["priority_rank"])[scale["crosswalk"]], base.priority_rank)
        for year in YEARS:
            annual = scale["years"][str(year)]
            assert len(annual["flags"]) == len(scale["parent_ids"])
            if width == 300:
                expected = np.where(base[f"gi_z_{year}"].notna(),base[f"hot_{year}"],-1)
                np.testing.assert_array_equal(annual["flags"],expected)
