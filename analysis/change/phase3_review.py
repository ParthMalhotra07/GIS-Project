"""Prepare a local Navya review package from validated Phase 3 outputs."""
import argparse
import json
from pathlib import Path
import tempfile

import numpy as np

from .grid import fingerprint
from .hotspot_validation import annual_rows
from .transitions import read_csv,write_csv


def prepare(run_directory,output):
    run_directory,output=Path(run_directory),Path(output)
    if output.exists(): raise FileExistsError(output)
    run=json.loads((run_directory/'run.json').read_text())
    validation=json.loads((run_directory/'validation_summary.json').read_text())
    if not validation['passed']: raise ValueError('Run was not validated')
    for name,sha in run['output_sha256'].items():
        if fingerprint(run_directory/name)!=sha: raise ValueError('Run changed since validation')
    annual=annual_rows(run_directory/'annual_cells.csv')
    summaries=[]
    for year in run['years']:
        rows=[r for r in annual if r['year']==year]
        eligible=sum(r['eligible_pixel_count'] for r in rows); valid=sum(r['valid_pixel_count'] for r in rows)
        summaries.append(dict(year=year,eligible_pixels=eligible,valid_lst_pixels=valid,
                              excluded_lst_pixels=eligible-valid,eligible_area_km2=eligible*.0009,
                              valid_lst_area_km2=valid*.0009,pixel_valid_fraction=valid/eligible,
                              total_cells=len(rows),coverage_eligible_cells=sum(r['coverage_eligible'] for r in rows),
                              tested_cells=sum(r['test_valid'] for r in rows),hot_cells=sum(r['hot'] is True for r in rows)))
    sample=json.loads((run_directory/'samples/2020.json').read_text())
    row=next(r for r in annual if r['year']==2020 and r['cell_id']==sample['cell_id'])
    counts=int(np.count_nonzero(np.array(sample['simulation_values'])>=sample['g_observed']))
    if (1+counts)/(sample['B']+1)!=row['p_upper']: raise ValueError('Review sample p-value changed')
    selected=next((r for r in read_csv(run_directory/'persistence.csv') if r['persistent']=='True'),
                  read_csv(run_directory/'persistence.csv')[0])
    five=[r for r in annual if r['cell_id']==selected['cell_id']]
    if int(selected['hot_years'])!=sum(r['hot'] is True for r in five): raise ValueError('Persistence review does not reconcile')
    evidence=dict(source_run=str(run_directory.resolve()),run_sha256=fingerprint(run_directory/'run.json'),
                  validation_sha256=fingerprint(run_directory/'validation_summary.json'),
                  exact_inputs=run['input_references'],outputs={name:str((run_directory/name).resolve()) for name in ('hotspot_cells.gpkg','persistence.gpkg','annual_cells.csv','annual_summary.csv','excluded_cells.csv')},
                  temperature_example=row,neighbour_and_p_example=sample,
                  independent_actual_simulation_exceedances=counts,
                  independent_raw_pixel_checks=[r for r in validation['independent_raw_temperature_checks'] if r['year']==2020],
                  persistence_example=dict(persistence=selected,annual_rows=five),
                  rules=dict(B=run['significance']['B'],seed=42,transform='B',star=True,
                             z='analytical G_Local.Zs',p='inclusive upper tail from actual conditional simulations',
                             bh='separate annual valid-tested family, q<=.05 and z>0',
                             persistence='eligible and tested in all five, hot in >=3; otherwise null'),
                  review_status='prepared locally, not sent; independent Navya review/access pending')
    output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.review-',dir=output.parent) as temporary:
        stage=Path(temporary)/'review'; stage.mkdir()
        write_csv(stage/'coverage_summary.csv',summaries)
        (stage/'review.json').write_text(json.dumps(evidence,indent=2)+'\n')
        stage.rename(output)
    print(json.dumps(dict(output=str(output.resolve()),sample_cell=sample['cell_id'],persistence_cell=selected['cell_id'])))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run',type=Path,required=True); p.add_argument('--output',type=Path,required=True)
    args=p.parse_args(); prepare(args.run,args.output)


if __name__=='__main__': main()
