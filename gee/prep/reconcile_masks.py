"""Read-only reconciliation of historical pixel counts against the unchanged AOI."""
import argparse
import json
from pathlib import Path
import sqlite3

import numpy as np
from pyproj import Transformer
import shapely
from shapely.geometry import Polygon
import tifffile

from gee.prep import shared_contract as c
from gee.prep.release import save, table
from gee.prep.navya_reconciliation import audit as audit_navya


def reconcile(evidence, data_dir):
    evidence = Path(evidence)
    grid, geometry = c.load()
    eligible = c.eligible_pixels(grid, geometry)
    counts = c.cell_counts(eligible)
    with sqlite3.connect(f'file:{c.ROOT / "analysis/change/cells.gpkg"}?mode=ro', uri=True) as db:
        historical = dict(db.execute('SELECT cell_id, eligible_pixel_count FROM cells'))
    current = {f'r{r:03d}_c{col:03d}': int(counts[r, col]) for r, col in zip(*np.where(counts > 0))}
    differences = [dict(cell_id=cell, historical=historical.get(cell), current=current.get(cell))
                   for cell in sorted(historical.keys() | current.keys()) if historical.get(cell) != current.get(cell)]
    # A straight UTM polygon through four WGS84 corners approximates curved edges.
    # Record the effect without changing the geographic AOI or any historical data.
    projector = Transformer.from_crs(4326, grid['crs'], always_xy=True)
    ring = [projector.transform(*xy) for xy in geometry['coordinates'][0]]
    cols, rows = np.meshgrid(np.arange(grid['width']) + .5, np.arange(grid['height']) + .5)
    xx, yy = grid['transform'][2] + cols * 30, grid['transform'][5] - rows * 30
    projected_approximation = shapely.intersects_xy(Polygon(ring), xx, yy)
    changed = np.argwhere(eligible != projected_approximation)
    if changed.size:
        table(evidence / 'projected_edge_differences.csv', [dict(row=int(r), col=int(col),
              accepted_inverse_centre=int(eligible[r, col]), projected_corner_approximation=int(projected_approximation[r, col]))
              for r, col in changed])
    local_records = []
    for year in [2005, 2010, 2015, 2020, 2025]:
        path = data_dir / 'final/v1' / f'stack_{year}.tif'
        with tifffile.TiffFile(path) as t:
            data = t.asarray()
            if data.shape == (*eligible.shape, 7):
                data = np.moveaxis(data, -1, 0)
            if data.shape != (7, *eligible.shape):
                raise ValueError(f'Historical stack dimensions differ: {path}')
            valid = data != -9999
        local_records.append(dict(year=year, evidence='real_historical_local_tiff_read',
                                  optical_valid_pixels=int((valid[:6].all(axis=0) & eligible).sum()),
                                  thermal_valid_pixels=int((valid[6] & eligible).sum()),
                                  outside_aoi_valid_band_values=int(valid[:, ~eligible].sum()),
                                  sha256=c.sha256(path)))
    result = dict(aoi_sha256=c.sha256(c.ROOT / 'config/aoi.geojson'),
                  eligible_pixels=int(eligible.sum()), eligible_cells=len(current),
                  partial_cells=int(((counts > 0) & (counts < 100)).sum()),
                  min_nonempty_cell_eligible_pixels=int(counts[counts > 0].min()),
                  cell_denominator_histogram={str(int(n)): int(v) for n, v in zip(*np.unique(counts[counts > 0], return_counts=True))},
                  historical_cell_differences=differences,
                  historical_cell_comparison_source='analysis/change/cells.gpkg, layer cells only; not Navya thermal tables',
                  navya_reconciliation_path='reconciliation_v1/navya_denominator_reconciliation.json',
                  navya_denominator_cause_status='unresolved', navya_denominator_requirement_complete=False,
                  projected_corner_approximation_pixels=int(projected_approximation.sum()),
                  projected_corner_vs_inverse_centre_disagreements=len(changed),
                  rule='Use inverse-WGS84 pixel centres; straight projected-corner approximation is diagnostic only',
                  historical_stacks=local_records,
                  class_validity='not inferred from optical/thermal masks; class producer must supply it',
                  independent_reference_validation='not_evaluated')
    current_report = evidence / 'reconciliation_v2/root_cause.json'
    if current_report.exists():
        from gee.prep.denominator_investigation import validate_corrected
        corrected = json.loads((current_report.parent / 'cases/binary_full.json').read_text())['values']
        validate_corrected(corrected, grid, geometry)
        root_cause = json.loads(current_report.read_text())
        if root_cause['status'] != 'demonstrated':
            raise ValueError('Current denominator investigation has not passed')
        result.update(navya_reconciliation_path='reconciliation_v2/root_cause.json',
                      navya_denominator_cause_status='demonstrated', navya_denominator_requirement_complete=True,
                      historical_navya_statistics_rerun=False)
    save(evidence / 'mask_reconciliation.json', result)
    if not current_report.exists():
        audit_navya(evidence, evidence / 'reconciliation_v1')
    if differences:
        raise ValueError('analysis/change/cells.gpkg denominators differ; coordinate before integration')
    print(json.dumps({k: result[k] for k in ('eligible_pixels', 'eligible_cells', 'partial_cells',
          'projected_corner_vs_inverse_centre_disagreements')}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--results-dir', type=Path, default=c.ROOT / 'results/prep/shared_contract_v2')
    parser.add_argument('--data-dir', type=Path, default=c.ROOT / 'GIS_DATA_DIR')
    args = parser.parse_args()
    reconcile(args.results_dir, args.data_dir)


if __name__ == '__main__':
    main()
