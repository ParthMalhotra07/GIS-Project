"""Compare whole-year permutation runs without changing their graph or threshold."""
import argparse
import json
from pathlib import Path
import tempfile

from .grid import fingerprint
from .transitions import read_csv,write_csv


def compare(primary,sensitivity,output):
    primary,sensitivity,output=Path(primary),Path(sensitivity),Path(output)
    if output.exists(): raise FileExistsError(output)
    runs=[json.loads((p/'run.json').read_text()) for p in (primary,sensitivity)]
    for path,run in zip((primary,sensitivity),runs):
        for filename,sha in run['output_sha256'].items():
            if fingerprint(path/filename)!=sha: raise ValueError('Analysis output changed')
    for key in ('mode','years','grid_id','aoi_version','input_references','coverage','weights'):
        if runs[0][key]!=runs[1][key]: raise ValueError(f'Analysis domains/inputs changed: {key}')
    if runs[0]['significance']['seed']!=runs[1]['significance']['seed']:
        raise ValueError('Sensitivity must use the predeclared common seed')
    arrays=[{(r['year'],r['cell_id']):r for r in read_csv(p/'annual_cells.csv')} for p in (primary,sensitivity)]
    if arrays[0].keys()!=arrays[1].keys(): raise ValueError('Annual keys changed')
    fixed=('mean_c','mean_k','valid_fraction','eligible_pixel_count','valid_pixel_count','coverage_eligible','test_valid','g_observed','z')
    summaries=[]; differences=[]
    for year in runs[0]['years']:
        p_rows=[r for (y,_),r in arrays[0].items() if int(y)==year]
        s_rows=[arrays[1][str(year),r['cell_id']] for r in p_rows]
        for before,after in zip(p_rows,s_rows):
            if any(before[k]!=after[k] for k in fixed): raise ValueError('Aggregation/analytical result changed between permutation runs')
            if before['hot']!=after['hot']:
                differences.append(dict(year=year,cell_id=before['cell_id'],primary_hot=before['hot'],higher_B_hot=after['hot'],
                                        primary_p=float(before['p_upper']),higher_B_p=float(after['p_upper']),
                                        primary_q=float(before['q_bh']),higher_B_q=float(after['q_bh'])))
        w0=json.loads((primary/'weights'/f'{year}.json').read_text())
        w1=json.loads((sensitivity/'weights'/f'{year}.json').read_text())
        if w0['ordered_ids']!=w1['ordered_ids'] or w0['neighbours']!=w1['neighbours']:
            raise ValueError('Annual weights/population changed')
        a=json.loads((primary/'samples'/f'{year}.json').read_text())
        b=json.loads((sensitivity/'samples'/f'{year}.json').read_text())
        summaries.append(dict(year=year,tested=len(w0['ordered_ids']),primary_B=w0['B'],higher_B=w1['B'],
                              primary_hot=sum(r['hot']=='True' for r in p_rows),higher_B_hot=sum(r['hot']=='True' for r in s_rows),
                              gained=sum(a['hot']=='False' and b['hot']=='True' for a,b in zip(p_rows,s_rows)),
                              lost=sum(a['hot']=='True' and b['hot']=='False' for a,b in zip(p_rows,s_rows)),
                              flags_changed=sum(a['hot']!=b['hot'] for a,b in zip(p_rows,s_rows)),
                              primary_p_floor=w0['minimum_attainable_p'],higher_B_p_floor=w1['minimum_attainable_p'],
                              primary_floor_min_BH_rank=w0['min_rank_at_p_floor_to_pass_bh'],higher_floor_min_BH_rank=w1['min_rank_at_p_floor_to_pass_bh'],
                              saved_sample_initial_permutations_identical=a['simulation_values']==b['simulation_values'][:len(a['simulation_values'])]))
    p0={r['cell_id']:r for r in read_csv(primary/'persistence.csv')}
    p1={r['cell_id']:r for r in read_csv(sensitivity/'persistence.csv')}
    if p0.keys()!=p1.keys(): raise ValueError('Persistence cells changed')
    persistence_changes=[dict(cell_id=i,primary_persistent=p0[i]['persistent'],higher_B_persistent=p1[i]['persistent'],
                              primary_hot_years=int(p0[i]['hot_years']),higher_B_hot_years=int(p1[i]['hot_years']))
                         for i in p0 if p0[i]['persistent']!=p1[i]['persistent']]
    output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.permutation-comparison-',dir=output.parent) as temporary:
        stage=Path(temporary)/'comparison'; stage.mkdir()
        write_csv(stage/'annual_comparison.csv',summaries)
        if differences: write_csv(stage/'changed_annual_flags.csv',differences)
        if persistence_changes: write_csv(stage/'changed_persistence.csv',persistence_changes)
        result=dict(primary=str(primary.resolve()),sensitivity=str(sensitivity.resolve()),
                    primary_run_sha256=fingerprint(primary/'run.json'),higher_B_run_sha256=fingerprint(sensitivity/'run.json'),
                    weights_population_input_analytical_scores_unchanged=True,annual=summaries,
                    primary_persistence=runs[0]['persistence_counts'],higher_B_persistence=runs[1]['persistence_counts'],
                    persistence_flags_changed=len(persistence_changes),
                    interpretation='Resolution and Monte Carlo variability materially affect some annual labels/persistence; retain both runs, do not describe primary labels as permutation-stable or replace them selectively')
        (stage/'summary.json').write_text(json.dumps(result,indent=2)+'\n'); stage.rename(output)
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--primary',type=Path,required=True); p.add_argument('--sensitivity',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True); args=p.parse_args()
    print(json.dumps(compare(args.primary,args.sensitivity,args.output),indent=2))


if __name__=='__main__': main()
