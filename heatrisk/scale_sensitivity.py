"""Recompute Gi* and greening priority on origin-aligned groups of thermal v2 cells."""
import hashlib
import json
from dataclasses import dataclass

import geopandas as gpd
import numpy as np
import pandas as pd
from scipy.stats import spearmanr

from . import YEARS, hotspots, priority
from .data import CELLS_GPKG, ROOT, THERMAL
from .metrics import relative

SOURCE = ROOT / "results/heatrisk/v1/cells_heatrisk.csv"
OUTPUT = ROOT / "web/data/scale_sensitivity.json"
BANDS = ("lst_c", "ndvi", "ndbi", "ndwi")


@dataclass
class ParentGrid:
    cell_id: list[str]

    def __len__(self):
        return len(self.cell_id)

    def index(self):
        return {cid: i for i, cid in enumerate(self.cell_id)}


def pool(frame, parents):
    joint = frame.joint_valid_pixels
    eligible = frame.eligible_pixels.groupby(parents).sum()
    support = joint.groupby(parents).sum()
    out = {}
    for band in BANDS:
        mean = frame[band + "_mean"]
        missing = ((joint > 0) & (~frame.retained | mean.isna())).groupby(parents).any()
        sums = (mean.fillna(0) * joint).groupby(parents).sum()
        out[band] = (sums / support.where(support > 0)).where(~missing & (2*support >= eligible))
    return pd.DataFrame(out), eligible


def overlap(a, b, weight):
    union = weight[a | b].sum()
    return float(weight[a & b].sum()/union) if union else None


def shortlist(rank, area, target_area):
    valid = np.flatnonzero(rank > 0)
    order = valid[np.argsort(rank[valid])]
    cumulative = np.r_[0., np.cumsum(area[order])]
    n = int(np.argmin(np.abs(cumulative-target_area)))
    selected = np.zeros(len(rank), bool)
    selected[order[:n]] = True
    return selected


def build():
    base = pd.read_csv(SOURCE).set_index("cell_id").sort_index()
    geom = gpd.read_file(CELLS_GPKG).set_index("cell_id").reindex(base.index)
    if geom.geometry.isna().any() or not base.index.is_unique:
        raise ValueError("Release grid mismatch")
    frames = {y: pd.read_csv(THERMAL/f"cell_stats_{y}.csv").set_index("cell_id").loc[base.index] for y in YEARS}
    base_area = base.area_km2.to_numpy()
    base_rank = base.priority_rank.to_numpy()
    base_top = (base_rank>0) & (base_rank<=100)
    target = float(base_area[base_top].sum())
    payload = {"reference_area_km2":target, "seed":42,"permutations":999,"cell_ids":list(base.index),"scales":{}}
    for factor in (1,2,3):
        parents = pd.Series([f"r{r:03}_c{c:03}" for r,c in zip(base.row//factor, base.col//factor)],index=base.index)
        ids = sorted(parents.unique())
        cross = pd.Index(ids).get_indexer(parents)
        areas = base.area_km2.groupby(parents).sum().loc[ids].to_numpy()
        assert np.isclose(areas.sum(),base_area.sum())
        polygons = geom[["geometry"]].dissolve(by=parents).loc[ids]
        feats = [{"type":"Feature","geometry":g.__geo_interface__,"properties":{"cell_id":cid}}
                 for cid,g in polygons.geometry.items()]
        thermal = {}
        for year, frame in frames.items():
            agg, eligible = pool(frame,parents)
            np.testing.assert_allclose(eligible.loc[ids].to_numpy()*.0009, areas, atol=1e-7)
            for band in BANDS:
                thermal[f"{band}_{year}"] = agg.loc[ids,band].to_numpy()
        rel = relative(thermal)
        hs = hotspots.run(ParentGrid(ids), rel, feats=feats)
        if factor == 1:
            # The release ranks use full-precision population. The CSV rounds it to one decimal.
            rank = base.priority_rank.loc[ids].to_numpy()
        else:
            counts = {
                group: base[f"n_{group}"].groupby(parents).sum().loc[ids].to_numpy()
                for group in ("school", "health", "bus_stop")
            }
            pop = base.population_2020.groupby(parents).sum(min_count=1).loc[ids].to_numpy()
            rank = priority.run(rel, hs, counts, pop if np.isfinite(pop).any() else None)["rank"]
        top = shortlist(rank,areas,target)
        ranks_on_base = rank[cross]
        common_ranks = (ranks_on_base>0)&(base_rank>0)
        years = {}
        for y in YEARS:
            valid = np.isfinite(hs["annual"][y]["z"])
            hot = hs["annual"][y]["hot"]
            if factor==1:
                assert np.array_equal(hot,base[f"hot_{y}"].astype(bool))
                assert np.array_equal(valid,base[f"gi_z_{y}"].notna())
            common = valid[cross] & base[f"gi_z_{y}"].notna().to_numpy()
            annual_base = base[f"hot_{y}"].astype(bool).to_numpy()
            years[y] = dict(flags=np.where(valid,hot.astype(int),-1).tolist(),
                            hot_area=float(areas[hot].sum()),excluded_area=float(base_area[~common].sum()),
                            overlap=overlap(common & hot[cross], common & annual_base, base_area))
        if factor==1:
            np.testing.assert_array_equal(rank,base_rank)
        payload["scales"][factor*300] = dict(parent_ids=ids,crosswalk=cross.tolist(),years=years,
            shortlist=np.flatnonzero(top).tolist(),selected_area=float(areas[top].sum()),priority_rank=rank.tolist(),
            shortlist_overlap=overlap(base_top,top[cross],base_area),
            rank_correlation=float(spearmanr(base_rank[common_ranks],ranks_on_base[common_ranks]).statistic))
    payload["base_sha256"]=hashlib.sha256(SOURCE.read_bytes()).hexdigest()
    return payload


if __name__=="__main__":
    OUTPUT.write_text(json.dumps(build(),separators=(",",":"),allow_nan=False)+"\n")
