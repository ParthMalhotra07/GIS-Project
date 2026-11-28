"""Build an exact review-package inventory without bundling raster inputs or secrets."""
import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
import subprocess

from .grid import ROOT, fingerprint


def build(root, output):
    root, output = Path(root), Path(output)
    if output.exists():
        raise FileExistsError(output)
    commit = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=root, text=True).strip()
    phase4 = json.loads((root/'results/change/phase4/final/v1/run.json').read_text())
    repro = json.loads((root/'results/change/phase4/reproduction/v1/reproduction.json').read_text())
    figures = json.loads((root/'maps/phase4/v1/figure_manifest.json').read_text())
    report = json.loads((root/'report/integrated/v1/report_manifest.json').read_text())
    folders = ['results/change', 'maps/phase4/v1', 'maps/layouts', 'report/integrated/v1',
               'report/sections', 'config', 'manifests', 'analysis/change', 'tests/change']
    files = set()
    for folder in folders:
        files.update(p for p in (root/folder).rglob('*') if p.is_file()
                     and '__pycache__' not in p.parts and p.suffix != '.pyc')
    files.add(root/'README.md')
    files.discard(output)
    dependencies = (root/'analysis/change/requirements-release.txt').read_text().splitlines()
    inventory = dict(
        created_at_utc=datetime.now(timezone.utc).isoformat(),
        status='Implementation complete for verified inputs; technical review draft; independent approval pending',
        ownership='Pulkit Pandey assigned workstream implemented by Dayal Gupta; original producer authorship preserved',
        code_commits=dict(
            phase1_to_3_archive='8248c10b29ca7b0d58bb04ffbb6efbdf9b1313a5',
            archive_note='Original runs made before archive commit; frozen source hashes/snapshots remain authoritative',
            phase4_inference_and_synthesis=phase4['producing_code_commit'],
            maps_and_portability=figures['producing_code_commit'],
            isolated_reproduction=repro['isolated_commit'],
            integrated_report_builder=report['producing_builder_commit'],
            inventory_builder=commit),
        versions=dict(AOI='dayal-bbox-v1', source_grid='DAYAL_32643_30M_BBOX_V1',
            primary_grid='DAYAL_32643_30M_BBOX_V1_300M_V1',
            scale_grid='DAYAL_32643_30M_BBOX_V1_600M_V1',
            LULC='Parth manifest final/aligned_v4', thermal='Navya manifest final; EE thermal/final/v1',
            phase4_output='results/change/phase4/final/v1', figures='maps/phase4/v1', report='report/integrated/v1'),
        input_manifests=['manifests/parth.csv', 'manifests/navya.csv', 'manifests/dayal.csv'],
        input_locations_and_sha256=repro['input_transfers'],
        input_storage='Large source rasters remain in shared Earth Engine storage and ignored GIS_DATA_DIR; no raster/credential bundle',
        configuration=json.loads((root/'analysis/change/phase4_config.json').read_text()),
        mask_rules=dict(area='eligible in-AOI source centres, 900 m2 each',
            thermal='finite valid lst_c, exclude masks and -9999; eligibility valid/eligible >= 0.5',
            inference='positive Kelvin means, binary Queen, self once; analytical Z > 0 and explicit inclusive upper-tail p with annual BH q <= 0.05',
            persistence='five eligible AND five tested years; hot >= 3; otherwise undefined',
            synthesis='endpoint valid classes 1..4 AND definitive persistence; unknown never outside',
            denominators='transition/group endpoint-valid pixels; group transition/all definitive-group pixels of that transition'),
        dependencies=dependencies,
        checks=dict(python='130 passed, 5 expected synthetic warnings', javascript='passed',
            reopened=json.loads((root/'results/change/phase4/validation_reopened.json').read_text()),
            isolated=dict(commit=repro['isolated_commit'], tests=128, checks=repro['checks'],
                grid=repro['grid'], full_annual_Gi_statistics_recomputed=False,
                scope='Real transition/hotspot pilots recomputed; frozen verified annual statistics reused for persistence/synthesis'),
            visual_qa='results/change/phase4/visual_qa.json'),
        review_instructions='results/change/phase4/validation.md',
        remaining_gaps=['Formal grid/mask acceptance by team', 'Producer execution, season and unit provenance confirmation',
            'Parth review of large apparent built-up losses and weak/circular class support',
            'Navya legacy boundary-mask differences and independent hotspot/temperature review',
            'Independent teammate reproduction/report review', 'Pulkit original plan/source-links ZIP unavailable',
            'Final submission approval and release tag'],
        publication=dict(main_merge='Authorised by user; separate from final submission approval',
            final_tag_created=False, steps='Proposed exact commands in results/change/phase4/validation.md'),
        files=[dict(path=str(p.relative_to(root)), bytes=p.stat().st_size, sha256=fingerprint(p))
               for p in sorted(files)],
        inventory_self_hash='Excluded to avoid circular self-hash; use the containing Git commit')
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(inventory, indent=2)+'\n')
    return len(files)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=ROOT)
    parser.add_argument('--output', type=Path, default=ROOT/'results/change/phase4/release_inventory.json')
    args = parser.parse_args()
    print(json.dumps(dict(files=build(args.root, args.output), output=str(args.output))))
