"""SYNTHETIC synthesis and 600 m fixtures; separate from real Phase 4 results."""
from affine import Affine
import numpy as np
import pytest

from analysis.change.grid import Grid
from analysis.change.phase4 import validate_scale
from analysis.change.scale_grid import scale_cells,pixel_groups
from analysis.change.synthesis import count_group_transitions,group_tables
from analysis.change.transitions import transition_counts


def grid(width=40,height=40):
    return Grid('SYNTHETIC_30M','SYNTHETIC_AOI','EPSG:32643',Affine(30,0,776640,0,-30,1433340),width,height)


def test_known_inside_outside_unknown_and_restricted_reconciliation():
    old=np.array([1,2,3,4,2,1,3,4,3]); new=np.array([2,1,1,4,1,3,3,0,1])
    groups=np.array([1,1,0,0,-3,-2,-4,1,1]); eligible=np.ones(9,dtype=bool)
    matrices,restricted,counts=count_group_transitions(old,new,eligible,groups)
    assert matrices[1][0,1]==1 and matrices[1][1,0]==1 and matrices[1][2,0]==1
    assert matrices[0][2,0]==1 and matrices[0][3,3]==1
    assert counts==dict(eligible=9,missing_endpoint=1,incomplete_thermal_coverage=1,
                       untested_or_undefined_persistence=1,missing_persistence_record=1,persistent=3,nonpersistent=2)
    direct,_,_,n=transition_counts(old,new,eligible&(groups>=0))
    assert n==5 and np.array_equal(restricted,direct) and np.array_equal(matrices[0]+matrices[1],direct)


def test_group_and_transition_denominators_differ():
    old=np.array([1,2,3,4,3]); new=np.array([2,1,1,4,1]); groups=np.array([1,1,0,0,1])
    m,_,_=count_group_transitions(old,new,np.ones(5,dtype=bool),groups)
    rows,built=group_tables(m,600,'SYNTHETIC')
    assert len(rows)==32 and len(built)==2
    value=next(r for r in rows if (r['group'],r['from_id'],r['to_id'])==('persistent',3,1))
    assert value['n_pixels']==1 and value['area_km2']==.0009
    assert value['within_group_fraction']==pytest.approx(1/3)
    assert value['share_of_transition_across_definitive_groups']==.5


def test_empty_persistent_area_and_zero_transition_are_missing_when_denominator_zero():
    m,_,_=count_group_transitions(np.array([1,2]),np.array([1,1]),np.ones(2,dtype=bool),np.zeros(2,dtype=int))
    rows,built=group_tables(m,300,'SYNTHETIC')
    inside=[r for r in rows if r['group']=='persistent']
    assert all(r['group_valid_area_km2']==0 and r['within_group_fraction'] is None for r in inside)
    assert next(r for r in inside if r['from_id']==2 and r['to_id']==1)['share_of_transition_across_definitive_groups']==0
    zero=next(r for r in rows if r['group']=='nonpersistent' and r['from_id']==4 and r['to_id']==3)
    assert zero['n_pixels']==0 and zero['within_group_fraction']==0
    assert zero['share_of_transition_across_definitive_groups'] is None
    assert next(r for r in built if r['group']=='persistent')['annual_net_change_km2'] is None


def test_masks_and_invalid_classes_still_honoured():
    m,_,e=count_group_transitions(np.array([1,2]),np.array([1,1]),np.ones(2,dtype=bool),np.array([1,0]),old_mask=np.array([0,255]))
    assert m[1].sum()==0 and m[0].sum()==1 and e['missing_endpoint']==1
    with pytest.raises(ValueError): count_group_transitions(np.array([5]),np.array([1]),np.ones(1,dtype=bool),np.array([1]))


def test_exact_20_by_20_cells_aligned_and_resolution_ids():
    g=grid(); eligible=np.ones(g.shape,dtype=bool); features=scale_cells(g,eligible)
    assert len(features)==4 and all(f['properties']['eligible_pixel_count']==400 for f in features)
    assert features[0]['properties']['cell_id']=='S600_r000_c000'
    assert features[3]['properties']['cell_id']=='S600_r001_c001'
    from shapely.geometry import shape
    assert shape(features[0]['geometry']).bounds==(776640,1432740,777240,1433340)
    assert all(shape(f['geometry']).area==360000 for f in features)
    assert validate_scale(g,features,eligible)['exact_source_partition']
    assert features==scale_cells(g,eligible)
    assert {f['properties']['cell_id'] for f in features}=={f['properties']['cell_id'] for f in reversed(features)}
    assert scale_cells(g,eligible,10)[0]['properties']['cell_id'].startswith('S300_')


def test_partial_edge_blocks_and_zero_eligible_cells():
    g=grid(43,41); mask=np.ones(g.shape,dtype=bool); mask[:20,:20]=False
    features=scale_cells(g,mask)
    assert len(features)==8 and sum(f['properties']['eligible_pixel_count'] for f in features)==1363
    last=features[-1]['properties']
    assert (last['source_row_start'],last['source_row_stop'],last['source_col_start'],last['source_col_stop'])==(40,41,40,43)
    assert last['eligible_pixel_count']==3
    assert validate_scale(g,features,mask)['passed']


def test_pixel_groups_global_mapping_and_unknown_not_outside():
    g=grid(); eligible=np.ones(g.shape,dtype=bool); features=scale_cells(g,eligible)
    p=[dict(cell_id=f['properties']['cell_id'],eligible_years=5,tested_years=5,persistent=i==0) for i,f in enumerate(features)]
    p[1].update(tested_years=4,persistent=None); p[2].update(eligible_years=4,tested_years=4,persistent=None)
    mapped=pixel_groups(g,features,p,eligible)
    assert mapped[0,0]==1 and mapped[19,19]==1 and mapped[0,20]==-3 and mapped[20,0]==-2 and mapped[39,39]==0
    assert np.array_equal(mapped,pixel_groups(g,list(reversed(features)),list(reversed(p)),eligible))
    p[1]['persistent']=False
    with pytest.raises(ValueError,match='five eligible/tested'): pixel_groups(g,features,p,eligible)


def test_scale_validator_rejects_shifted_display_geometry():
    from shapely.affinity import translate
    from shapely.geometry import shape,mapping
    g=grid(); eligible=np.ones(g.shape,dtype=bool); features=scale_cells(g,eligible)
    features[0]['geometry']=mapping(translate(shape(features[0]['geometry']),xoff=15))
    with pytest.raises(ValueError,match='geometry/alignment'): validate_scale(g,features,eligible)


def test_code_provenance_distinguishes_committed_source_from_edits(tmp_path):
    import subprocess
    from analysis.change.transitions import code_provenance
    for name in ('analysis/change/example.py','gee/prep/final.py','gee/prep/pilot.py'):
        path=tmp_path/name; path.parent.mkdir(parents=True,exist_ok=True); path.write_text('# SYNTHETIC source fixture\n')
    subprocess.run(['git','init','-q'],cwd=tmp_path,check=True)
    subprocess.run(['git','add','.'],cwd=tmp_path,check=True)
    subprocess.run(['git','-c','user.name=Synthetic Fixture','-c','user.email=fixture@example.invalid','commit','-qm','Synthetic provenance fixture'],cwd=tmp_path,check=True)
    first=code_provenance(tmp_path)
    assert first['producing_code_commit']==first['git_head_commit']
    (tmp_path/'analysis/change/example.py').write_text('# SYNTHETIC changed source\n')
    assert code_provenance(tmp_path)['producing_code_commit'] is None
